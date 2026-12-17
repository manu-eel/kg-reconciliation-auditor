"""Audit pipeline. ONE audit_row() is used by the batch tab and the single-entity tab.

Design rules
- Every remote failure ends as Status.FAILED ("retry"), never as "not found".
- Location is verified by P131 ancestry and whole-name comparison, never by substring search.
- A candidate is accepted only with name + location (+ type) evidence, or an exact code match.
- No module-level mutable state: all caches live on an Auditor instance created per run."""
from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

from . import config
from .datacommons import DataCommonsClient, DCInfo
from .httpclient import LookupFailed, get_client
from .models import AuditResult, Entity, Match, RowInput, Status
from .textutil import (contains_phrase, extract_qid, latin_to_script, name_similarity, names_equal,
                       strip_parentheses)
from .wikidata import WikidataClient
from .wikipedia import WikipediaClient

log = logging.getLogger("kgaudit.audit")
LEVEL_WEIGHT = {"code": 1.0, "strong": 1.0, "moderate": 0.7, "weak": 0.4, "none": 0.0}


def _pretty_chain(chain, n=3) -> str:
    labels = []
    for _q, names in chain[:n]:
        if names:
            labels.append(sorted(names, key=lambda s: (not s.isascii(), len(s)))[0])
    return ", ".join(labels) or "unknown"


def evaluate(ent: Entity, chain, row: RowInput, source: str = "") -> Match:
    m = Match(qid=ent.qid, source=source)

    best_score, best_kind = 0.0, "missing"
    for n in ent.all_names():
        s, k = name_similarity(row.village, n)
        if s > best_score:
            best_score, best_kind = s, k
    m.name_kind = best_kind
    m.name_ok = best_kind in ("exact", "phonetic", "fuzzy", "skeleton")
    if m.name_ok:
        m.reasons.append(f"name {best_kind} match")

    types = set(ent.p31)
    if types & config.BAD_TYPES:
        m.bad_type = True
        m.problems.append("item is a school/station/list/disambiguation page, not a settlement")
    type_score = 1.0 if types & config.SETTLEMENT_TYPES else 0.5

    code_ok = False
    for label, mine, theirs in (("Census 2011", row.census, ent.census), ("LGD", row.lgd, ent.lgd)):
        if mine and theirs:
            if mine == theirs:
                code_ok = True
                m.reasons.append(f"{label} code {mine} matches")
            else:
                m.problems.append(f"{label} code differs (sheet {mine} vs Wikidata {theirs})")

    anc_names = [n for _q, names in chain for n in names]
    hit = lambda area: bool(area) and any(names_equal(area, n) for n in anc_names)
    state_hit, dist_hit, sub_hit = hit(row.state), hit(row.district), hit(row.subdistrict)
    has_area = bool(row.district or row.subdistrict)
    where = _pretty_chain(chain)

    if chain:
        if state_hit and (dist_hit or sub_hit):
            m.level = "strong"
            m.reasons.append(f"P131 chain confirms {row.subdistrict if sub_hit else row.district}, {row.state}")
        elif dist_hit and sub_hit:
            m.level = "moderate"
            m.reasons.append(f"P131 chain confirms {row.subdistrict} and {row.district} (state not in chain)")
        elif state_hit and not has_area:
            m.level = "moderate"
            m.reasons.append(f"P131 chain confirms {row.state}")
        elif sub_hit and row.subdistrict:
            m.level = "moderate"
            m.reasons.append(f"P131 chain confirms sub-district {row.subdistrict} "
                             "(district/state differ - possibly renamed since 2011)")
        elif state_hit or dist_hit or sub_hit:
            m.level = "weak"
            m.problems.append(f"LOCATION NOT FULLY CONFIRMED: Wikidata says [{where}], expected "
                              f"{row.subdistrict or '-'}, {row.district or '-'}, {row.state or '-'}")
        else:
            m.level = "none"
            m.problems.append(f"WRONG LOCATION: Wikidata says [{where}], expected "
                              f"{row.subdistrict or '-'}, {row.district or '-'}, {row.state or '-'}")
    else:
        desc = " ".join(ent.descriptions.values())
        if (row.district and contains_phrase(desc, row.district)) and (not row.state or contains_phrase(desc, row.state)):
            m.level = "weak"
            m.problems.append("UNVERIFIED LOCATION: no P131 claim; only the description mentions the area")
        else:
            m.level = "none"
            m.problems.append("UNVERIFIED LOCATION: Wikidata has no P131 location claim")

    if code_ok:
        m.level = "code"   # an exact Census/LGD code match outranks the P131 location checks
        m.problems = [p for p in m.problems if "LOCATION" not in p]

    m.confidence = round(0.55 * best_score + 0.35 * LEVEL_WEIGHT[m.level] + 0.10 * type_score, 3)
    if code_ok and not m.bad_type:
        m.confidence = max(m.confidence, 0.98)
    return m


@dataclass
class Discovery:
    best: Match | None = None
    matches: list[Match] = field(default_factory=list)
    coverage: str = ""
    unreachable: list[str] = field(default_factory=list)


class Auditor:
    def __init__(self, http=None):
        self.http = http or get_client()
        self.wd = WikidataClient(self.http)
        self.wp = WikipediaClient(self.http)
        self.dc = DataCommonsClient(self.http)
        self._ents: dict[str, Entity] = {}
        self._chains: dict[str, list] = {}
        self._dc: dict[str, DCInfo] = {}
        self._lock = threading.Lock()

    # -- cached loaders (raise LookupFailed on failure) ------------------------------------------
    def load(self, qids) -> dict[str, Entity]:
        need = sorted({q for q in qids if q and q not in self._ents})
        if need:
            fetched = self.wd.get_entities(need)
            with self._lock:
                for q in need:
                    self._ents[q] = fetched.get(q) or Entity(qid=q, exists=False)
                self._ents.update({e.qid: e for e in fetched.values()})
        return {q: self._ents[q] for q in qids if q in self._ents}

    def chains(self, ents: list[Entity]) -> dict[str, list]:
        need = [e for e in ents if e.qid not in self._chains]
        if need:
            res = self.wd.ancestors(need)
            with self._lock:
                self._chains.update(res)
        return {e.qid: self._chains.get(e.qid, []) for e in ents}

    def dc_info(self, qids) -> dict[str, DCInfo]:
        need = [q for q in qids if q and q not in self._dc]
        if need:
            res = self.dc.fetch(need)
            with self._lock:
                self._dc.update(res)
        return {q: self._dc[q] for q in qids if q in self._dc}

    def entity(self, qid: str) -> Entity | None:
        return self._ents.get(qid)

    # -- batch helpers -----------------------------------------------------------------------------
    def prefetch(self, rows: list[RowInput]):
        """Best effort bulk loading so per-row work is mostly cache hits. Failures are ignored here;
        each row will retry and report its own error."""
        qids = {extract_qid(r.wd_raw) or extract_qid(r.dc_raw) for r in rows} - {""}
        try:
            ents = [e for e in self.load(qids).values() if e.exists]
            self.chains(list({e.qid: e for e in ents}.values()))
        except LookupFailed as e:
            log.warning("prefetch (Wikidata) failed: %s", e)
        try:
            self.dc_info(qids)
        except LookupFailed as e:
            log.warning("prefetch (Data Commons) failed: %s", e)

    def iter_audit(self, rows: list[RowInput]):
        """Yield AuditResult as rows finish; closing the generator (cancel) stops outstanding work."""
        self.prefetch(rows)
        ex = ThreadPoolExecutor(max_workers=config.WORKERS)
        futs = [ex.submit(self.audit_row, r) for r in rows]
        try:
            for f in as_completed(futs):
                yield f.result()
        finally:
            for f in futs:
                f.cancel()
            ex.shutdown(wait=False, cancel_futures=True)

    # -- discovery ----------------------------------------------------------------------------------
    def _consider(self, row, cands, disc: Discovery, seen: dict) -> bool:
        new = [(q, s) for q, s in cands if q not in seen]
        for q, s in new:
            seen[q] = s
        if not new:
            return False
        ents = self.load([q for q, _ in new][:25])
        uniq = {}
        for q, s in new[:25]:
            e = ents.get(q)
            if e and e.exists and e.qid not in uniq:
                uniq[e.qid] = (e, s)
        if not uniq:
            return False
        chains = self.chains([e for e, _ in uniq.values()])
        ok = False
        for qid, (e, s) in uniq.items():
            m = evaluate(e, chains[qid], row, s)
            disc.matches.append(m)
            ok = ok or m.accept_for_discovery
        return ok

    def _discover_raw(self, row: RowInput) -> Discovery:
        clean = strip_parentheses(row.village.split(",")[0]).strip()
        disc, seen = Discovery(), {}

        # Stage 1: exact codes (Wikidata statement search)
        cands = []
        if row.census:
            cands += [(q, f"Census 2011 code {row.census}") for q in self.wd.by_statement("P5578", row.census)]
        if row.lgd:
            cands += [(q, f"LGD code {row.lgd}") for q in self.wd.by_statement("P12095", row.lgd)]
        found = self._consider(row, cands, disc, seen)

        # Stage 2: Wikidata full-text (labels/aliases/descriptions in every language) + prefix search
        if not found and clean:
            cands = []
            for area in dict.fromkeys([row.district, row.subdistrict, ""]):
                cands += [(q, "Wikidata search (all languages)") for q in self.wd.fulltext(f"{clean} {area}".strip())]
            cands += [(q, "Wikidata prefix search") for q in self.wd.prefix_search(clean, "en")]
            hv = latin_to_script(clean, "hi")
            if hv:
                cands += [(q, "Wikidata prefix search (hi)") for q in self.wd.prefix_search(hv[0], "hi")]
            found = self._consider(row, cands, disc, seen)

        # Stage 3: direct Wikipedia search on a prioritised set of wikis (1 request per wiki and query)
        ok_wikis = 0
        if not found and clean:
            def one(lang):
                variants = latin_to_script(clean, lang) or [clean]
                area = row.district or row.subdistrict
                loc = (latin_to_script(area, lang) or [area])[0] if area else ""
                hits = self.wp.search_qids(lang, f"{variants[0]} {loc}".strip())
                if not hits:
                    hits = self.wp.search_qids(lang, variants[0])
                return [(q, f"{lang}.wikipedia '{t}'") for q, t in hits]

            with ThreadPoolExecutor(max_workers=min(6, config.WORKERS)) as ex:
                futs = {ex.submit(one, lang): lang for lang in config.PRIORITY_LANGS}
                wiki_cands = []
                for f in as_completed(futs):
                    try:
                        wiki_cands += f.result()
                        ok_wikis += 1
                    except LookupFailed:
                        disc.unreachable.append(futs[f])
            found = self._consider(row, wiki_cands, disc, seen)
        n = len(config.PRIORITY_LANGS)
        disc.coverage = ("searched Wikidata (all languages)" +
                         (f" + {ok_wikis}/{n} Wikipedias" if not found and clean and ok_wikis + len(disc.unreachable) else ""))
        accepted = [m for m in disc.matches if m.accept_for_discovery]
        disc.best = max(accepted, key=lambda m: m.confidence) if accepted else None
        return disc

    # -- row audit ------------------------------------------------------------------------------------
    def audit_row(self, row: RowInput) -> AuditResult:
        try:
            if not row.village.strip():
                return AuditResult(row.idx, Status.FAILED, "Row has no Village value - nothing to look up.")
            dc_q, wd_q = extract_qid(row.dc_raw), extract_qid(row.wd_raw)
            return self._verify(row, dc_q, wd_q) if (dc_q or wd_q) else self._discover(row)
        except LookupFailed as e:
            return AuditResult(row.idx, Status.FAILED, f"LOOKUP FAILED (retry): {e}", errors=[str(e)])
        except Exception as e:  # never silent
            log.exception("unexpected error on row %s", row.idx)
            return AuditResult(row.idx, Status.FAILED, f"INTERNAL ERROR (retry or report): {type(e).__name__}: {e}",
                               errors=[str(e)])

    def _discover(self, row: RowInput) -> AuditResult:
        d = self._discover_raw(row)
        cov = d.coverage + (f"; unreachable: {', '.join(sorted(d.unreachable))}" if d.unreachable else "")
        if not d.best:
            possible = sorted((m for m in d.matches if m.name_ok and m.confidence >= 0.5),
                              key=lambda m: -m.confidence)[:2]
            hint = (" | Possible but unconfirmed: " + "; ".join(
                f"{m.qid} ({int(m.confidence * 100)}%: {'; '.join(m.problems[:1]) or 'weak evidence'})" for m in possible)
                    if possible else "")
            sheet_says = "not found" in row.comment.lower()
            no_code = "" if (row.census or row.lgd) else " | No Census/LGD code was read for this row, so exact-code lookup was skipped"
            msg = ("Consistent with sheet - " if sheet_says else "Blank IDs - ") + f"no matching settlement found ({cov}){hint}{no_code}"
            return AuditResult(row.idx, Status.NOT_FOUND, msg, evidence=[cov],
                               errors=[f"unreachable wikis: {', '.join(d.unreachable)}"] if d.unreachable else [])
        m = d.best
        ent = self.entity(m.qid)
        errors, dc_txt = [], "unknown"
        try:
            info = self.dc_info([m.qid]).get(m.qid)
            dc_txt = f"wikidataId/{m.qid}" if info and info.exists else "Not a node in DC"
        except LookupFailed as e:
            errors.append(f"Data Commons: {e}")
            dc_txt = "lookup failed (retry)"
        name = ent.label if ent and ent.has_label else "Wikidata has no name"
        wikis = ent.wikipedias() if ent else []
        comment = (f"FALSE 'NOT FOUND' ({m.source}): {m.qid} ('{name}') | confidence {int(m.confidence * 100)}% | "
                   f"{'; '.join(m.reasons)} | Wikis: [{', '.join(wikis[:6]) or 'Wikidata only'}] | DC: {dc_txt}")
        return AuditResult(row.idx, Status.DISCOVERED, comment, confidence=m.confidence, qid=m.qid, suggested_qid=m.qid,
                           suggested_dc=f"wikidataId/{m.qid}" if dc_txt.startswith("wikidataId") else "",
                           suggested_name=name, wikis=wikis, evidence=m.reasons,
                           coords=ent.coords if ent else None, errors=errors)

    def _verify(self, row: RowInput, dc_q: str, wd_q: str) -> AuditResult:
        issues, notes, errors = [], [], []
        target = wd_q or dc_q
        if dc_q and wd_q and dc_q != wd_q:
            issues.append(f"ID Mismatch: DC={dc_q} vs WD={wd_q}")
        elif dc_q and not wd_q:
            issues.append(f"Missing WD ID (DC has {dc_q})")
        elif wd_q and not dc_q and "not a node" not in row.dc_raw.lower():
            issues.append(f"Missing DC ID (WD has {wd_q})")

        ent = self.load([target]).get(target)
        suggest, entity_bad, conf = "", False, 0.0
        if not ent or not ent.exists:
            issues.append(f"Invalid WD ID: {target} does not exist on Wikidata")
            entity_bad = True
        else:
            if ent.qid != target:
                issues.append(f"Merged/redirected: {target} now redirects to {ent.qid} - update the sheet")
                suggest = ent.qid
            m = evaluate(ent, self.chains([ent])[ent.qid], row, "sheet ID")
            conf = m.confidence
            if m.problems:
                issues.extend(m.problems)
                entity_bad = entity_bad or m.level in ("none", "weak") or m.bad_type
            else:
                notes.extend(r for r in m.reasons if not r.startswith("name"))
            if not ent.has_label:
                if "no name" in row.wd_name.lower() or "no label" in row.wd_name.lower():
                    notes.append("Verified 'Wikidata has no name'")
                else:
                    issues.append("Wikidata name column should be 'Wikidata has no name' (no label on Wikidata)")
            elif m.name_kind == "exact":
                notes.append("name matches")
            elif m.name_ok:
                notes.append(f"cross-language spelling variant ('{row.village}' <-> '{ent.label}')")
            else:
                issues.append(f"WD Name Mismatch: Sheet='{row.village}' vs Live='{ent.label}'")
                entity_bad = True

        try:
            info = self.dc_info([target]).get(target)
            if not info or not info.exists:
                issues.append(f"Not a node in Data Commons (wikidataId/{target})")
            elif name_similarity(row.village, info.name)[1] == "mismatch":
                issues.append(f"DC Name Mismatch: Sheet='{row.village}' vs Live='{info.name}'")
        except LookupFailed as e:
            errors.append(f"Data Commons lookup failed: {e}")

        if entity_bad and not suggest:
            try:
                d = self._discover_raw(row)
                if d.best and d.best.qid != target:
                    suggest = d.best.qid
                    notes.append(f"Suggested replacement: {suggest} ({int(d.best.confidence * 100)}%)")
            except LookupFailed as e:
                errors.append(f"replacement search failed: {e}")

        wikis = ent.wikipedias() if ent and ent.exists else []
        coords = ent.coords if ent and ent.exists else None
        if issues:
            tail = f" | (also: {'; '.join(errors)})" if errors else ""
            return AuditResult(row.idx, Status.REVIEW, "REVIEW: " + " | ".join(issues + notes) + tail, conf, target,
                               suggested_qid=suggest, wikis=wikis, evidence=notes, coords=coords, errors=errors)
        if errors:
            return AuditResult(row.idx, Status.FAILED, "LOOKUP FAILED (retry): " + "; ".join(errors) +
                               (" | Verified so far: " + " | ".join(notes) if notes else ""), conf, target,
                               wikis=wikis, evidence=notes, coords=coords, errors=errors)
        return AuditResult(row.idx, Status.PASS, f"PASS ({target}): " + (" | ".join(notes) or "verified on Wikidata & Data Commons"),
                           conf, target, wikis=wikis, evidence=notes, coords=coords)
