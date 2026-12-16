from __future__ import annotations

import re

from . import config
from .models import Entity

BATCH = 50


def _claim_values(claims: dict, pid: str) -> list:
    out = []
    for st in claims.get(pid, []):
        if st.get("rank") == "deprecated":
            continue
        dv = st.get("mainsnak", {}).get("datavalue", {})
        if dv:
            out.append(dv.get("value"))
    return out


def parse_entity(requested: str, raw: dict) -> Entity:
    qid = raw.get("id", requested)
    if "missing" in raw:
        return Entity(qid=requested, exists=False)
    claims = raw.get("claims", {})
    coords = None
    for v in _claim_values(claims, "P625"):
        if isinstance(v, dict) and "latitude" in v:
            coords = (float(v["latitude"]), float(v["longitude"]))
            break
    first = lambda pid: next((str(v) for v in _claim_values(claims, pid) if isinstance(v, str)), "")
    return Entity(
        qid=qid,
        labels={k: v["value"] for k, v in raw.get("labels", {}).items()},
        aliases=[a["value"] for lst in raw.get("aliases", {}).values() for a in lst],
        descriptions={k: v["value"] for k, v in raw.get("descriptions", {}).items()},
        sitelinks={k: v["title"] for k, v in raw.get("sitelinks", {}).items()},
        p31=[v["id"] for v in _claim_values(claims, "P31") if isinstance(v, dict) and "id" in v],
        p131=[v["id"] for v in _claim_values(claims, "P131") if isinstance(v, dict) and "id" in v],
        census=first("P5578"), lgd=first("P12095"), coords=coords,
        redirected_from=(raw.get("redirects", {}) or {}).get("from", "") if qid != requested or "redirects" in raw else "",
    )


class WikidataClient:
    def __init__(self, http):
        self.http = http

    def get_entities(self, qids, props="labels|aliases|descriptions|sitelinks|claims", languages=None) -> dict[str, Entity]:
        """Returns {qid: Entity}; redirected/merged IDs are returned under both the old and new ID."""
        out: dict[str, Entity] = {}
        ids = sorted({q for q in qids if q})
        for i in range(0, len(ids), BATCH):
            params = {"action": "wbgetentities", "ids": "|".join(ids[i:i + BATCH]), "props": props,
                      "format": "json", "redirects": "yes"}
            if languages:
                params["languages"] = languages
            data = self.http.get_json(config.WIKIDATA_API, params, ttl=config.TTL_ENTITY, timeout=25)
            for key, raw in (data.get("entities") or {}).items():
                ent = parse_entity(key, raw)
                out[key] = ent
                out[ent.qid] = ent
        return out

    def ancestors(self, entities: list[Entity], max_depth: int = 6) -> dict[str, list[tuple[str, set[str]]]]:
        """P131 ancestry per entity -> list of (qid, {labels}) from nearest to farthest.
        Parent items are fetched level by level in batches and shared across entities."""
        parents: dict[str, list[str]] = {e.qid: list(e.p131) for e in entities}
        names: dict[str, set[str]] = {}
        need = {p for ps in parents.values() for p in ps}
        for _ in range(max_depth):
            need = {q for q in need if q not in names}
            if not need:
                break
            fetched = self.get_entities(need, props="labels|aliases|claims", languages="en|hi")
            nxt = set()
            for q in need:
                ent = fetched.get(q)
                if ent is None or not ent.exists:
                    names[q] = set()
                    continue
                names[q] = set(ent.labels.values()) | set(ent.aliases)
                parents[q] = list(ent.p131)
                nxt.update(ent.p131)
            need = nxt
        result = {}
        for e in entities:
            seen, chain, frontier = {e.qid}, [], list(e.p131)
            depth = 0
            while frontier and depth < max_depth:
                nxt = []
                for q in frontier:
                    if q in seen:
                        continue
                    seen.add(q)
                    chain.append((q, names.get(q, set())))
                    nxt.extend(parents.get(q, []))
                frontier, depth = nxt, depth + 1
            result[e.qid] = chain
        return result

    # -- search -------------------------------------------------------------------------------------
    def fulltext(self, query: str, limit: int = 15) -> list[str]:
        """CirrusSearch over Wikidata: matches labels/aliases/descriptions in ALL languages and supports
        haswbstatement:Pxxx=value filters."""
        data = self.http.get_json(config.WIKIDATA_API, {
            "action": "query", "list": "search", "srsearch": query, "srnamespace": 0,
            "srlimit": limit, "format": "json"}, ttl=config.TTL_SEARCH, timeout=20)
        return [h["title"] for h in data.get("query", {}).get("search", []) if re.fullmatch(r"Q\d+", h.get("title", ""))]

    def by_statement(self, prop: str, value: str) -> list[str]:
        value = re.sub(r"[^\w\-]", "", str(value))
        return self.fulltext(f"haswbstatement:{prop}={value}", limit=5) if value else []

    def prefix_search(self, term: str, lang: str = "en", limit: int = 8) -> list[str]:
        data = self.http.get_json(config.WIKIDATA_API, {
            "action": "wbsearchentities", "search": term, "language": lang, "uselang": lang,
            "type": "item", "limit": limit, "format": "json"}, ttl=config.TTL_SEARCH, timeout=20)
        return [h["id"] for h in data.get("search", []) if h.get("id")]
