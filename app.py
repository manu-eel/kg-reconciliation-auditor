

# ============================================================# Multilingual Knowledge Graph Reconciliation Command Center

# Configured for Render.com Free Web Service


import os

import pandas as pd
df = pd.DataFrame(columns=["State", "District", "Sub-district", "Village", "LGD village code", "Census 2011 code", "Data Commons ID", "NEW DATA COMMONS ID", "Wikidata ID", "NEW WIKIDATA ID", "Wikidata name", "Comment"])


import re
import time
import requests
from difflib import SequenceMatcher
from unidecode import unidecode

HEADERS = {
    "User-Agent": "MultilingualKGReconciliationAuditor/4.0 (https://github.com)",
    "Accept": "application/sparql-results+json, application/json"
}

WD_API = "https://" + "www.wikidata.org" + "/w/api.php"
SPARQL_URL = "https://" + "query.wikidata.org" + "/sparql"
DC_BROWSER_API = "https://" + "datacommons.org" + "/api/node/propvals/out"

ALL_INDIAN_WIKIS = {
    "enwiki": "https://" + "en.wikipedia.org" + "/w/api.php",
    "hiwiki": "https://" + "hi.wikipedia.org" + "/w/api.php",
    "urwiki": "https://" + "ur.wikipedia.org" + "/w/api.php",
    "newwiki": "https://" + "new.wikipedia.org" + "/w/api.php",
    "newiki": "https://" + "ne.wikipedia.org" + "/w/api.php",
    "pawiki": "https://" + "pa.wikipedia.org" + "/w/api.php",
    "sawiki": "https://" + "sa.wikipedia.org" + "/w/api.php",
    "bhwiki": "https://" + "bh.wikipedia.org" + "/w/api.php",
    "maiwiki": "https://" + "mai.wikipedia.org" + "/w/api.php",
    "bnwiki": "https://" + "bn.wikipedia.org" + "/w/api.php",
    "mrwiki": "https://" + "mr.wikipedia.org" + "/w/api.php",
}
def load_all_world_wikipedias():
    endpoints = dict(ALL_INDIAN_WIKIS)
    try:
                r = requests.get(
                        "https://" + "meta.wikimedia.org" + "/w/api.php",
            params={
                "action": "sitematrix",
                "smtype": "language",
                "smlangprop": "code|site",
                "smsiteprop": "code|dbname|url",
                "format": "json"
            },
            headers=HEADERS,
            timeout=15
        ).json()
        for val in r.get("sitematrix", {}).values():
            if isinstance(val, dict):
                for site in val.get("site", []):
                    if site.get("code") == "wiki" and "closed" not in site and "private" not in site:
                        dbname = site.get("dbname", "")
                        url = site.get("url", "").rstrip("/")
                        if dbname and url:
                            endpoints[dbname] = f"{url}/w/api.php"
    except Exception:
        pass
    return endpoints

ALL_WORLD_WIKIPEDIAS = load_all_world_wikipedias()

def safe_col(row: pd.Series, col_name: str) -> str:
    return str(row[col_name]).strip() if col_name in row.index and pd.notna(row[col_name]) else ""

def escape_sparql(val: str) -> str:
    return str(val).replace("\\", "\\\\").replace('"', '\\"').strip()

def safe_request_json(url, params=None, method="GET", json_body=None, timeout=45):
    for attempt in range(4):
        try:
            if method == "POST":
                r = requests.post(url, json=json_body, headers=HEADERS, timeout=timeout)
            else:
                r = requests.get(url, params=params, headers=HEADERS, timeout=timeout)
            if r.status_code == 200 and r.text.strip().startswith("{"):
                return r.json()
            elif r.status_code == 429:
                wait = int(r.headers.get("Retry-After", 5)) + (attempt * 3)
                time.sleep(wait)
                continue
        except Exception:
            time.sleep(2)
    return {}

def normalize_name(name: str) -> str:
    if not name:
        return ""
    base = str(name).split(",")[0]
    cleaned = re.sub(r"\s*\([^)]*\)", "", base)
    latin = unidecode(cleaned)
    return re.sub(r"\s+", " ", latin).strip().lower()

def phonetic_indian_key(name: str) -> str:
    s = normalize_name(name)
    s = re.sub(r"[^a-z0-9\s]", "", s)
    replacements = [
        (r"ao", "o"), (r"au", "o"), (r"oo", "u"), (r"ee", "i"), (r"aa", "a"),
        (r"kh", "k"), (r"gh", "g"), (r"chh", "ch"), (r"jh", "j"),
        (r"th", "t"), (r"dh", "d"), (r"ph", "f"), (r"bh", "b"),
        (r"sh", "s"), (r"w", "v"), (r"z", "j"), (r"q", "k"),
        (r"([a-z])\1+", r"\1")
    ]
    for pattern, repl in replacements:
        s = re.sub(pattern, repl, s)
    return s.strip()

def check_name_match(name1: str, name2: str) -> str:
    n1, n2 = normalize_name(name1), normalize_name(name2)
    if not n1 or not n2:
        return "missing"
    if n1 == n2:
        return "exact"
    if phonetic_indian_key(n1) == phonetic_indian_key(n2):
        return "variant"
    if SequenceMatcher(None, n1, n2).ratio() >= 0.82:
        return "variant"
    return "mismatch"

def extract_qid(val: str) -> str:
    if not val:
        return ""
    match = re.search(r"\b(Q\d+)\b", str(val).strip(), re.IGNORECASE)
    return match.group(1).upper() if match else ""

print("Cell 2A loaded successfully!")

def build_targeted_sparql_index(df: pd.DataFrame) -> dict:
    index = {"by_census": {}, "by_lgd": {}, "by_district": {}, "entities": {}}

    census_codes = sorted(list({safe_col(r, "Census 2011 code") for _, r in df.iterrows() if safe_col(r, "Census 2011 code")}))
    lgd_codes = sorted(list({safe_col(r, "LGD village code") for _, r in df.iterrows() if safe_col(r, "LGD village code")}))
    districts = sorted(list({safe_col(r, "District") for _, r in df.iterrows() if safe_col(r, "District")}))

    def parse_sparql_rows(bindings):
        for b in bindings:
            qid = extract_qid(b.get("item", {}).get("value", ""))
            if not qid:
                continue
            if qid not in index["entities"]:
                index["entities"][qid] = {
                    "qid": qid, "label": "", "has_wd_label": False, "census": "", "lgd": "",
                    "names": set(), "wiki_titles": set(), "wikis": set(), "parents": set(), "desc": ""
                }
            ent = index["entities"][qid]
            if b.get("enLabel"):
                ent["label"] = b["enLabel"]["value"]
                ent["has_wd_label"] = True
                ent["names"].add(b["enLabel"]["value"])
            if b.get("localLabel"):
                ent["has_wd_label"] = True
                if not ent["label"]:
                    ent["label"] = b["localLabel"]["value"]
                ent["names"].add(b["localLabel"]["value"])
            if b.get("altLabel"):
                ent["names"].add(b["altLabel"]["value"])
            if b.get("wikiTitle"):
                wt = b["wikiTitle"]["value"]
                ent["wiki_titles"].add(wt)
                ent["names"].add(wt)
            if b.get("desc"):
                ent["desc"] = b["desc"]["value"]
            if b.get("parentLabel"):
                ent["parents"].add(b["parentLabel"]["value"])
            if b.get("census"):
                ent["census"] = b["census"]["value"]
                index["by_census"][ent["census"]] = ent
            if b.get("lgd"):
                ent["lgd"] = b["lgd"]["value"]
                index["by_lgd"][ent["lgd"]] = ent
            if b.get("wiki"):
                lang_m = re.search(r"https://([a-z\-]+)\.wikipedia\.org", b["wiki"]["value"])
                if lang_m:
                    ent["wikis"].add(f"{lang_m.group(1)}wiki")

    if census_codes:
        print(f"1/3 Querying Wikidata SPARQL for {len(census_codes)} Census 2011 codes...")
        for i in range(0, len(census_codes), 150):
            vals = " ".join(f'"{escape_sparql(c)}"' for c in census_codes[i:i+150])
            q_census = f"""
            SELECT DISTINCT ?item ?enLabel ?localLabel ?altLabel ?desc ?parentLabel ?census ?lgd ?wiki ?wikiTitle WHERE {{
              VALUES ?census {{ {vals} }}
              ?item wdt:P5578 ?census .
              OPTIONAL {{ ?item rdfs:label ?enLabel . FILTER(LANG(?enLabel) = "en") }}
              OPTIONAL {{ ?item rdfs:label ?localLabel . FILTER(LANG(?localLabel) IN ("hi", "ur", "pa")) }}
              OPTIONAL {{ ?item skos:altLabel ?altLabel . FILTER(LANG(?altLabel) IN ("en", "hi", "ur", "pa")) }}
              OPTIONAL {{ ?item schema:description ?desc . FILTER(LANG(?desc) = "en") }}
              OPTIONAL {{ ?item wdt:P131+ ?parent . ?parent rdfs:label ?parentLabel . FILTER(LANG(?parentLabel) = "en") }}
              OPTIONAL {{ ?item wdt:P12095 ?lgd . }}
              OPTIONAL {{ ?wiki schema:about ?item ; schema:name ?wikiTitle ; schema:isPartOf ?site . FILTER(CONTAINS(STR(?site), "wikipedia.org")) }}
            }}
            """
            res = safe_request_json(SPARQL_URL, params={"query": q_census, "format": "json"}, timeout=35)
            parse_sparql_rows(res.get("results", {}).get("bindings", []))
            time.sleep(0.4)

    remaining_lgd = [c for c in lgd_codes if c not in index["by_lgd"]]
    if remaining_lgd:
        print(f"2/3 Querying Wikidata SPARQL for {len(remaining_lgd)} LGD codes...")
        for i in range(0, len(remaining_lgd), 150):
            vals = " ".join(f'"{escape_sparql(c)}"' for c in remaining_lgd[i:i+150])
            q_lgd = f"""
            SELECT DISTINCT ?item ?enLabel ?localLabel ?altLabel ?desc ?parentLabel ?census ?lgd ?wiki ?wikiTitle WHERE {{
              VALUES ?lgd {{ {vals} }}
              ?item wdt:P12095 ?lgd .
              OPTIONAL {{ ?item rdfs:label ?enLabel . FILTER(LANG(?enLabel) = "en") }}
              OPTIONAL {{ ?item rdfs:label ?localLabel . FILTER(LANG(?localLabel) IN ("hi", "ur", "pa")) }}
              OPTIONAL {{ ?item skos:altLabel ?altLabel . FILTER(LANG(?altLabel) IN ("en", "hi", "ur", "pa")) }}
              OPTIONAL {{ ?item schema:description ?desc . FILTER(LANG(?desc) = "en") }}
              OPTIONAL {{ ?item wdt:P131+ ?parent . ?parent rdfs:label ?parentLabel . FILTER(LANG(?parentLabel) = "en") }}
              OPTIONAL {{ ?item wdt:P5578 ?census . }}
              OPTIONAL {{ ?wiki schema:about ?item ; schema:name ?wikiTitle ; schema:isPartOf ?site . FILTER(CONTAINS(STR(?site), "wikipedia.org")) }}
            }}
            """
            res = safe_request_json(SPARQL_URL, params={"query": q_lgd, "format": "json"}, timeout=35)
            parse_sparql_rows(res.get("results", {}).get("bindings", []))
            time.sleep(0.4)

    print(f"3/3 Indexing District-level settlements for {len(districts)} district(s)...")
    for dist in districts:
        d_esc = escape_sparql(dist)
        q_dist = f"""
        SELECT DISTINCT ?item ?enLabel ?localLabel ?altLabel ?desc ?parentLabel ?census ?lgd ?wiki ?wikiTitle WHERE {{
          VALUES ?distLabel {{ "{d_esc}"@en "{d_esc} district"@en "{d_esc} District"@en }}
          ?dist rdfs:label ?distLabel .
          ?dist wdt:P31 wd:Q1149652 .
          ?item (wdt:P131|wdt:P131/wdt:P131) ?dist .
          ?item wdt:P31/wdt:P279* wd:Q486972 .
          OPTIONAL {{ ?item rdfs:label ?enLabel . FILTER(LANG(?enLabel) = "en") }}
          OPTIONAL {{ ?item rdfs:label ?localLabel . FILTER(LANG(?localLabel) IN ("hi", "ur", "pa")) }}
          OPTIONAL {{ ?item skos:altLabel ?altLabel . FILTER(LANG(?altLabel) IN ("en", "hi", "ur", "pa")) }}
          OPTIONAL {{ ?item schema:description ?desc . FILTER(LANG(?desc) = "en") }}
          OPTIONAL {{ ?item wdt:P131+ ?parent . ?parent rdfs:label ?parentLabel . FILTER(LANG(?parentLabel) = "en") }}
          OPTIONAL {{ ?item wdt:P5578 ?census . }}
          OPTIONAL {{ ?item wdt:P12095 ?lgd . }}
          OPTIONAL {{ ?wiki schema:about ?item ; schema:name ?wikiTitle ; schema:isPartOf ?site . FILTER(CONTAINS(STR(?site), "wikipedia.org")) }}
        }}
        """
        res = safe_request_json(SPARQL_URL, params={"query": q_dist, "format": "json"}, timeout=35)
        parse_sparql_rows(res.get("results", {}).get("bindings", []))
        index["by_district"][normalize_name(dist)] = list(index["entities"].values())
        time.sleep(0.4)

    print(f"SPARQL harvest complete! Indexed {len(index['entities'])} verified entities.")
    return index

sparql_index = {"by_census": {}, "by_lgd": {}, "by_district": {}, "entities": {}}

def hunt_across_all_wikipedias(village, subdist, dist, state):
    clean_v = re.sub(r"\s*\([^)]*\)", "", village).strip()
    if not clean_v:
        return []
    first_word = clean_v.split()[0]
    found_qids = []

    for wiki_code, api_url in ALL_INDIAN_WIKIS.items():
        queries = [f"{clean_v} {dist}", f"{clean_v} {subdist}"]
        if wiki_code == "enwiki":
            queries.append(f"{first_word}~1 {dist}")

        for q in queries:
            if not q.strip():
                continue
            res = safe_request_json(api_url, params={
                "action": "query", "list": "search", "srsearch": q, "format": "json", "srlimit": 3
            }, timeout=12)
            for item in res.get("query", {}).get("search", []):
                title = item.get("title", "")
                snippet = re.sub(r"<[^>]+>", "", item.get("snippet", ""))
                if check_name_match(clean_v, title) in ("exact", "variant"):
                    geo_text = normalize_name(f"{title} {snippet}")
                    if any(normalize_name(g) in geo_text for g in [dist, subdist, state] if g):
                        pp = safe_request_json(api_url, params={
                            "action": "query", "titles": title, "prop": "pageprops", "ppprop": "wikibase_item", "format": "json"
                        }, timeout=12)
                        for page in pp.get("query", {}).get("pages", {}).values():
                            qid = page.get("pageprops", {}).get("wikibase_item")
                            if qid and qid not in [x[0] for x in found_qids]:
                                found_qids.append((qid, f"Found on {wiki_code} ('{title}')"))
            if found_qids:
                break
            time.sleep(0.15)
        if found_qids:
            break
    return found_qids

sheet_qids = set()
for col in ["Data Commons ID", "NEW DATA COMMONS ID", "Wikidata ID", "NEW WIKIDATA ID"]:
    if col in df.columns:
        sheet_qids.update(q for q in df[col].apply(extract_qid) if q)

row_candidates = {}
all_qids_to_verify = set(sheet_qids)

print("1/2 Matching rows against SPARQL index & hunting across 11 Wikipedias...")

print(f"2/2 Verifying exact Wikidata labels, sitelinks & P131 locations for {len(all_qids_to_verify)} Q-IDs...")
all_qs = sorted(list(all_qids_to_verify))
parent_ids_to_resolve = set()

for i in range(0, len(all_qs), 50):
    batch = all_qs[i:i+50]
    resp = safe_request_json(WD_API, params={
        "action": "wbgetentities", "ids": "|".join(batch),
        "props": "labels|aliases|descriptions|sitelinks|claims", "format": "json"
    }, timeout=20)
    for qid, ent in resp.get("entities", {}).items():
        if "missing" in ent:
            continue
        sparql_index["entities"].setdefault(qid, {
            "qid": qid, "label": "", "has_wd_label": False, "census": "", "lgd": "",
            "names": set(), "wiki_titles": set(), "wikis": set(), "parents": set(), "desc": ""
        })
        w = sparql_index["entities"][qid]
        w.setdefault("wiki_titles", set())
        w.setdefault("wikis", set())
        w.setdefault("names", set())
        w.setdefault("parents", set())

        labels = ent.get("labels", {})
        if labels:
            w["has_wd_label"] = True
            w["label"] = labels.get("en", {}).get("value") or next(iter(labels.values())).get("value", "")
            for lv in labels.values():
                w["names"].add(lv["value"])
        else:
            w["has_wd_label"] = False
            w["label"] = ""

        for lang_aliases in ent.get("aliases", {}).values():
            for a in lang_aliases:
                w["names"].add(a["value"])

        if ent.get("descriptions", {}).get("en"):
            w["desc"] = ent["descriptions"]["en"]["value"]

        for sk, sv in ent.get("sitelinks", {}).items():
            if sk.endswith("wiki"):
                w["wikis"].add(sk)
                w["wiki_titles"].add(sv["title"])
                w["names"].add(sv["title"])

        for stmt in ent.get("claims", {}).get("P131", []):
            val = stmt.get("mainsnak", {}).get("datavalue", {}).get("value", {})
            if isinstance(val, dict) and "id" in val:
                parent_ids_to_resolve.add(val["id"])
                w.setdefault("_p131_qids", set()).add(val["id"])
    time.sleep(0.25)

if parent_ids_to_resolve:
    p_list = sorted(list(parent_ids_to_resolve))
    p_labels = {}
    for i in range(0, len(p_list), 50):
        p_resp = safe_request_json(WD_API, params={
            "action": "wbgetentities", "ids": "|".join(p_list[i:i+50]),
            "props": "labels", "languages": "en", "format": "json"
        }, timeout=15)
        for pq, pe in p_resp.get("entities", {}).items():
            if pe.get("labels", {}).get("en"):
                p_labels[pq] = pe["labels"]["en"]["value"]
    for qid in all_qs:
        w = sparql_index["entities"].get(qid, {})
        for pq in w.get("_p131_qids", []):
            if p_labels.get(pq):
                w["parents"].add(p_labels[pq])

print("Cell 3B verification complete!")

def fetch_dc_bulk(qids):
    unique_qids = sorted(list({q for q in qids if q}))
    cache = {}
    for i in range(0, len(unique_qids), 50):
        batch = unique_qids[i:i+50]
        dcids = [f"wikidataId/{q}" for q in batch]
        resp = safe_request_json(DC_BROWSER_API, method="POST", json_body={"dcids": dcids, "prop": "name"}, timeout=20)
        for dcid, vals in resp.items():
            q = extract_qid(dcid)
            if vals and isinstance(vals, list):
                cache[q] = {"exists": True, "name": vals[0].get("value", "")}
            else:
                cache[q] = {"exists": False, "name": ""}
        time.sleep(0.3)
    return cache

def verify_entity_location(w, state, district, subdist, census, lgd):
    if not w:
        return False, "Entity missing on Wikidata"
    if census and w.get("census") == census:
        return True, f"Verified by Census 2011 code ({census})"
    if lgd and w.get("lgd") == lgd:
        return True, f"Verified by LGD code ({lgd})"

    parents = sorted(list(w.get("parents", [])))
    desc = w.get("desc", "")
    wiki_titles = " | ".join(w.get("wiki_titles", []))
    geo_blob = normalize_name(" | ".join(parents) + " | " + desc + " | " + wiki_titles)
    geo_phonetic = phonetic_indian_key(geo_blob)

    norm_state = normalize_name(state)
    norm_dist = normalize_name(district)
    norm_sub = normalize_name(subdist)

    dist_ok = bool(norm_dist and (norm_dist in geo_blob or phonetic_indian_key(norm_dist) in geo_phonetic))
    sub_ok = bool(norm_sub and (norm_sub in geo_blob or phonetic_indian_key(norm_sub) in geo_phonetic))
    state_ok = bool(norm_state and (norm_state in geo_blob or phonetic_indian_key(norm_state) in geo_phonetic))

    actual_loc = ", ".join([p for p in parents if p.lower() != "india"][:3]) or desc or "Unknown location"

    if dist_ok and state_ok:
        return True, f"Verified in {district}, {state}"
    if dist_ok:
        return True, f"Verified in {district} District"
    if sub_ok and state_ok:
        return True, f"Verified in {subdist}, {state}"

    if parents or desc:
        return False, f"WRONG LOCATION: Wikidata says [{actual_loc}], expected {subdist}, {district}, {state}"
    return False, f"UNVERIFIED LOCATION: Wikidata lacks P131 location claims for {district}, {state}"

print(f"Checking {len(all_qids_to_verify)} Q-IDs on live Data Commons...")
dc_live = fetch_dc_bulk(list(all_qids_to_verify))

def run_full_dataframe_audit(target_df):
    out_df = target_df.copy()
    suggested_wd_ids, suggested_dc_ids, suggested_names, audit_comments = [], [], [], []
    wd_entities = sparql_index["entities"]

    for idx, row in out_df.iterrows():
        village = safe_col(row, "Village")
        subdist = safe_col(row, "Sub-district")
        dist = safe_col(row, "District")
        state = safe_col(row, "State")
        census = safe_col(row, "Census 2011 code")
        lgd = safe_col(row, "LGD village code")

        dc_id_raw = safe_col(row, "NEW DATA COMMONS ID") or safe_col(row, "Data Commons ID")
        wd_id_raw = safe_col(row, "NEW WIKIDATA ID") or safe_col(row, "Wikidata ID")
        wd_name_col = safe_col(row, "Wikidata name")
        existing_comment = safe_col(row, "Comment")

        dc_qid = extract_qid(dc_id_raw)
        wd_qid = extract_qid(wd_id_raw)
        cands = row_candidates.get(idx, [])

        valid_cands = [
            (q, src) for q, src in cands
            if verify_entity_location(wd_entities.get(q, {}), state, dist, subdist, census, lgd)[0]
        ]

        best_q = valid_cands[0][0] if valid_cands else ""
        best_src = valid_cands[0][1] if valid_cands else ""

        if best_q:
            w_best = wd_entities.get(best_q, {})
            suggested_wd_ids.append(best_q)
            suggested_dc_ids.append(f"wikidataId/{best_q}" if dc_live.get(best_q, {}).get("exists") else "Not a node in DC")
            suggested_names.append(w_best.get("label") if w_best.get("has_wd_label") else "Wikidata has no name")
        else:
            suggested_wd_ids.append("")
            suggested_dc_ids.append("")
            suggested_names.append("")

        if not dc_qid and not wd_qid:
            if best_q:
                w = wd_entities.get(best_q, {})
                d = dc_live.get(best_q, {})
                wikis = ", ".join(sorted(list(w.get("wikis", [])))[:5]) or "Wikidata item"
                dc_txt = f"wikidataId/{best_q}" if d.get("exists") else "Not in DC"
                name_display = w.get("label") if w.get("has_wd_label") else "Wikidata has no name"
                audit_comments.append(f"FALSE 'NOT FOUND' ({best_src}): {best_q} ('{name_display}') | Wikis: [{wikis}] | DC: {dc_txt}")
            else:
                if "not found" in existing_comment.lower():
                    audit_comments.append(f"CONFIRMED NOT FOUND: Verified absent in {dist}/{state} across Wikidata & all Wikipedias.")
                else:
                    audit_comments.append("MISSING: Blank IDs (Confirmed absent online).")
            continue

        issues, notes = [], []
        if dc_qid and wd_qid and dc_qid != wd_qid:
            issues.append(f"ID Mismatch: DC={dc_qid} vs WD={wd_qid}")
        elif dc_qid and not wd_qid:
            issues.append(f"Missing WD ID (DC has {dc_qid})")
        elif wd_qid and not dc_qid and "not a node" not in dc_id_raw.lower():
            issues.append(f"Missing DC ID (WD has {wd_qid})")

        target_q = wd_qid or dc_qid
        w = wd_entities.get(target_q)
        if not w:
            issues.append(f"Invalid WD ID: {target_q} not found on Wikidata")
        else:
            loc_ok, loc_msg = verify_entity_location(w, state, dist, subdist, census, lgd)
            if not loc_ok:
                issues.append(loc_msg)
            else:
                notes.append(loc_msg)

            if not w.get("has_wd_label"):
                if "no name" in wd_name_col.lower() or "no label" in wd_name_col.lower():
                    notes.append("Verified 'Wikidata has no name'")
                else:
                    issues.append("Wikidata name column should be 'Wikidata has no name' (No label defined on Wikidata)")
            else:
                all_names = list(w.get("names", [])) + ([w.get("label", "")] if w.get("label") else [])
                matches = [check_name_match(village, n) for n in all_names if n]
                if "exact" not in matches:
                    if "variant" in matches:
                        notes.append(f"Cross-Language Spelling Variant ('{village}' <-> '{w.get('label')}')")
                    else:
                        issues.append(f"WD Name Mismatch: Sheet='{village}' vs Live='{w.get('label')}'")

        d = dc_live.get(target_q, {})
        if not d.get("exists"):
            issues.append(f"Not a node in Data Commons (wikidataId/{target_q})")
        else:
            if check_name_match(village, d.get("name", "")) == "mismatch":
                issues.append(f"DC Name Mismatch: Sheet='{village}' vs Live='{d.get('name')}'")

        if issues:
            audit_comments.append("REVIEW: " + " | ".join(issues + notes))
        elif notes:
            audit_comments.append(f"PASS ({target_q}): " + " | ".join(notes))
        else:
            audit_comments.append(f"PASS ({target_q}): Exact verified match on Wikidata & Data Commons.")

    out_df["Auto_Wikidata_ID"] = suggested_wd_ids
    out_df["Auto_DataCommons_ID"] = suggested_dc_ids
    out_df["Auto_Entity_Name"] = suggested_names
    out_df["Audit Comment"] = audit_comments
    return out_df

import plotly.express as px
import plotly.graph_objects as go

def fetch_coordinates_bulk(qids: list) -> dict:
    """Fetches P625 GPS coordinates (lat, lon) for verified Wikidata entities."""
    unique_qids = sorted(list({q for q in qids if q}))
    coords = {}
    for i in range(0, len(unique_qids), 80):
        chunk = " ".join(f"wd:{q}" for q in unique_qids[i:i+80])
        q_gps = f"""
        SELECT DISTINCT ?item ?lat ?lon WHERE {{
          VALUES ?item {{ {chunk} }}
          ?item p:P625/psv:P625 ?coordNode .
          ?coordNode wikibase:geoLatitude ?lat ;
                     wikibase:geoLongitude ?lon .
        }}
        """
        res = safe_request_json(SPARQL_URL, params={"query": q_gps, "format": "json"}, timeout=25)
        for b in res.get("results", {}).get("bindings", []):
            q = extract_qid(b.get("item", {}).get("value", ""))
            if q:
                coords[q] = (float(b["lat"]["value"]), float(b["lon"]["value"]))
    return coords

def build_audit_visuals(res_df: pd.DataFrame, coords_map: dict):
    total = len(res_df)
    comments = res_df["Audit Comment"].tolist()
    passed = sum(1 for c in comments if c.startswith("PASS") or c.startswith("CONFIRMED NOT FOUND"))
    discovered = sum(1 for c in comments if c.startswith("FALSE 'NOT FOUND'"))
    review = sum(1 for c in comments if c.startswith("REVIEW"))
    accuracy = round((passed / total) * 100, 1) if total else 0.0

    kpi_html = f"""
    <div style="display:grid; grid-template-columns: repeat(4, 1fr); gap:14px; margin-bottom:14px; font-family:'Inter',sans-serif;">
      <div style="background:rgba(15,23,42,0.85); border:1px solid rgba(56,189,248,0.35); border-radius:14px; padding:16px; text-align:center; box-shadow:0 4px 20px rgba(0,0,0,0.4);">
        <div style="font-size:11px; letter-spacing:1.2px; color:#94a3b8; font-weight:700;">TOTAL AUDITED</div>
        <div style="font-size:30px; font-weight:800; color:#f8fafc; margin-top:4px;">{total}</div>
      </div>
      <div style="background:rgba(6,78,59,0.45); border:1px solid rgba(16,185,129,0.45); border-radius:14px; padding:16px; text-align:center; box-shadow:0 4px 20px rgba(16,185,129,0.12);">
        <div style="font-size:11px; letter-spacing:1.2px; color:#6ee7b7; font-weight:700;">DATA ACCURACY</div>
        <div style="font-size:30px; font-weight:800; color:#34d399; margin-top:4px;">{accuracy}%</div>
      </div>
      <div style="background:rgba(120,53,15,0.45); border:1px solid rgba(245,158,11,0.45); border-radius:14px; padding:16px; text-align:center; box-shadow:0 4px 20px rgba(245,158,11,0.12);">
        <div style="font-size:11px; letter-spacing:1.2px; color:#fcd34d; font-weight:700;">AUTO-DISCOVERED</div>
        <div style="font-size:30px; font-weight:800; color:#fbbf24; margin-top:4px;">{discovered}</div>
      </div>
      <div style="background:rgba(127,29,29,0.45); border:1px solid rgba(239,68,68,0.45); border-radius:14px; padding:16px; text-align:center; box-shadow:0 4px 20px rgba(239,68,68,0.12);">
        <div style="font-size:11px; letter-spacing:1.2px; color:#fca5a5; font-weight:700;">TRAPS CAUGHT</div>
        <div style="font-size:30px; font-weight:800; color:#f87171; margin-top:4px;">{review}</div>
      </div>
    </div>
    """

    categories = res_df["Audit Comment"].apply(lambda x: x.split(":")[0]).value_counts()
    donut = px.pie(
        names=categories.index, values=categories.values, hole=0.58,
        title="Audit Classification Breakdown",
        color_discrete_sequence=["#22d3ee", "#f87171", "#fbbf24", "#34d399", "#818cf8"]
    )
    donut.update_layout(
        template="plotly_dark", paper_bgcolor="rgba(15,23,42,0.6)", plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(t=45, b=15, l=15, r=15), height=310, font=dict(color="#e2e8f0")
    )

    map_rows = []
    for _, row in res_df.iterrows():
        q = extract_qid(safe_col(row, "Wikidata ID")) or extract_qid(safe_col(row, "Auto_Wikidata_ID"))
        if q and q in coords_map:
            lat, lon = coords_map[q]
            c = row["Audit Comment"]
            status = "Needs Review (Trap)" if c.startswith("REVIEW") else ("Newly Discovered" if c.startswith("FALSE") else "Verified Pass")
            map_rows.append({
                "Village": safe_col(row, "Village"), "District": safe_col(row, "District"),
                "State": safe_col(row, "State"), "QID": q, "Status": status,
                "Audit": c[:90], "lat": lat, "lon": lon
            })

    if map_rows:
        mdf = pd.DataFrame(map_rows)
        fig_map = px.scatter_mapbox(
            mdf, lat="lat", lon="lon", color="Status",
            hover_name="Village", hover_data=["QID", "District", "State", "Audit"],
            color_discrete_map={"Verified Pass": "#34d399", "Newly Discovered": "#fbbf24", "Needs Review (Trap)": "#f87171"},
            zoom=5, height=310, title="Live Geospatial Verification (Wikidata P625)"
        )
        fig_map.update_layout(
            mapbox_style="carto-darkmatter", paper_bgcolor="rgba(15,23,42,0.6)",
            margin=dict(t=45, b=15, l=15, r=15), font=dict(color="#e2e8f0")
        )
    else:
        fig_map = go.Figure()
        fig_map.update_layout(
            template="plotly_dark", paper_bgcolor="rgba(15,23,42,0.6)",
            title="No GPS coordinates (P625) available for this batch", height=310
        )

    return kpi_html, donut, fig_map

def create_auto_repaired_df(res_df: pd.DataFrame) -> pd.DataFrame:
    """Creates an auto-healed spreadsheet filling missing IDs and 'Wikidata has no name' labels."""
    healed = res_df.copy()
    for idx, row in healed.iterrows():
        auto_q = safe_col(row, "Auto_Wikidata_ID")
        auto_dc = safe_col(row, "Auto_DataCommons_ID")
        auto_name = safe_col(row, "Auto_Entity_Name")
        if not extract_qid(safe_col(row, "Wikidata ID")) and auto_q:
            if "Wikidata ID" in healed.columns:
                healed.at[idx, "Wikidata ID"] = auto_q
            if "Data Commons ID" in healed.columns:
                healed.at[idx, "Data Commons ID"] = auto_dc
            if "Wikidata name" in healed.columns:
                healed.at[idx, "Wikidata name"] = auto_name
            if "Data Commons name" in healed.columns and auto_name != "Wikidata has no name":
                healed.at[idx, "Data Commons name"] = auto_name
    return healed

def make_built_in_demo_file() -> str:
    demo_rows = [
        {"State": "Uttarakhand", "District": "Dehradun", "Sub-district": "Rishikesh", "Village": "Rishikesh", "Census 2011 code": "", "LGD village code": "", "Data Commons ID": "wikidataId/Q502141", "Data Commons name": "Rishikesh", "Wikidata ID": "Q502141", "Wikidata name": "Rishikesh", "Comment": ""},
        {"State": "Uttarakhand", "District": "Haridwar", "Sub-district": "Narsan", "Village": "Khempur", "Census 2011 code": "56595", "LGD village code": "56595", "Data Commons ID": "wikidataId/Q15844925", "Data Commons name": "Khempur", "Wikidata ID": "Q15844925", "Wikidata name": "Khempur", "Comment": ""},
        {"State": "Uttarakhand", "District": "Haridwar", "Sub-district": "Narsan", "Village": "Maohanpur Mohammadpur (Ct)", "Census 2011 code": "56639", "LGD village code": "56639", "Data Commons ID": "wikidataId/Q786780", "Data Commons name": "Mohanpur Mohammadpur", "Wikidata ID": "Q786780", "Wikidata name": "Mohanpur Mohammadpur", "Comment": ""},
        {"State": "Uttarakhand", "District": "Dehradun", "Sub-district": "Vikas Nagar", "Village": "Kunja", "Census 2011 code": "", "LGD village code": "", "Data Commons ID": "", "Data Commons name": "", "Wikidata ID": "", "Wikidata name": "", "Comment": "Not found"},
    ]
    path = "BUILTIN_TRAP_DEMO_BATCH.xlsx"
    pd.DataFrame(demo_rows).to_excel(path, index=False)
    return path

print("Cell 5A (Map, Scorecard & Auto-Healer Engine) loaded!")

# Expanded list covering all major Indian languages + top global bot-stub Wikipedias
ALL_WIKIPEDIA_ENDPOINTS = {
    "enwiki": "https://" + "en.wikipedia.org" + "/w/api.php",
    "hiwiki": "https://" + "hi.wikipedia.org" + "/w/api.php",
    "urwiki": "https://" + "ur.wikipedia.org" + "/w/api.php",
    "newwiki": "https://" + "new.wikipedia.org" + "/w/api.php",
    "newiki": "https://" + "ne.wikipedia.org" + "/w/api.php",
    "pawiki": "https://" + "pa.wikipedia.org" + "/w/api.php",
    "sawiki": "https://" + "sa.wikipedia.org" + "/w/api.php",
    "bhwiki": "https://" + "bh.wikipedia.org" + "/w/api.php",
    "maiwiki": "https://" + "mai.wikipedia.org" + "/w/api.php",
    "bnwiki": "https://" + "bn.wikipedia.org" + "/w/api.php",
    "mrwiki": "https://" + "mr.wikipedia.org" + "/w/api.php",
    "guwiki": "https://" + "gu.wikipedia.org" + "/w/api.php",
    "tawiki": "https://" + "ta.wikipedia.org" + "/w/api.php",
    "tewiki": "https://" + "te.wikipedia.org" + "/w/api.php",
    "knwiki": "https://" + "kn.wikipedia.org" + "/w/api.php",
    "mlwiki": "https://" + "ml.wikipedia.org" + "/w/api.php",
    "orwiki": "https://" + "or.wikipedia.org" + "/w/api.php",
    "aswiki": "https://" + "as.wikipedia.org" + "/w/api.php",
    "cewiki": "https://" + "ce.wikipedia.org" + "/w/api.php",   # High-volume global village stubs
    "ttwiki": "https://" + "tt.wikipedia.org" + "/w/api.php",   # High-volume global village stubs
    "cebwiki": "https://" + "ceb.wikipedia.org" + "/w/api.php", # Cebuano global village stubs
    "svwiki": "https://" + "sv.wikipedia.org" + "/w/api.php",   # Swedish global village stubs
    "simplewiki": "https://" + "simple.wikipedia.org" + "/w/api.php",
}

def hunt_across_all_wikipedias(village: str, subdist: str, dist: str, state: str) -> list:
    """
    3-Tier Universal Wikipedia & Wikidata Hunter:
    1. Searches Wikidata across ALL 300+ languages (strictlanguage=false).
    2. Searches 23 regional Indian & global bot-stub Wikipedia editions.
    3. Verifies P131 geographic hierarchy before accepting any candidate.
    """
    clean_v = re.sub(r"\s*\([^)]*\)", "", village).strip()
    if not clean_v:
        return []
    first_word = clean_v.split()[0]
    candidate_qids = {}

    # TIER 1: Global cross-language search across ALL 300+ Wikidata/Wikipedia languages
    for q in [f"{clean_v} {dist}", f"{clean_v} {subdist}", clean_v]:
        if not q.strip():
            continue
        resp = safe_request_json(WD_API, params={
            "action": "wbsearchentities",
            "search": q,
            "language": "en",
            "strictlanguage": "false",  # Searches ALL 300+ languages!
            "type": "item",
            "limit": 8,
            "format": "json"
        }, timeout=12)
        for hit in resp.get("search", []):
            qid = hit.get("id")
            if qid and qid not in candidate_qids:
                candidate_qids[qid] = "Global Cross-Wiki Search (300+ languages)"
        if candidate_qids:
            break
        time.sleep(0.1)

    # TIER 2: Direct article & snippet search across 23 regional & global Wikipedia editions
    if not candidate_qids:
            for wiki_code, api_url in ALL_WORLD_WIKIPEDIAS.items():
            queries = [f"{clean_v} {dist}"]
            if subdist:
                queries.append(f"{clean_v} {subdist}")
            if wiki_code in ("enwiki", "simplewiki"):
                queries.append(f"{first_word}~1 {dist}")

            for q in queries:
                res = safe_request_json(api_url, params={
                    "action": "query", "list": "search", "srsearch": q, "format": "json", "srlimit": 3
                }, timeout=10)
                for item in res.get("query", {}).get("search", []):
                    title = item.get("title", "")
                    snippet = re.sub(r"<[^>]+>", "", item.get("snippet", ""))
                    if check_name_match(clean_v, title) in ("exact", "variant"):
                        geo_text = normalize_name(f"{title} {snippet}")
                        if any(normalize_name(g) in geo_text for g in [dist, subdist, state] if g):
                            pp = safe_request_json(api_url, params={
                                "action": "query", "titles": title, "prop": "pageprops", "ppprop": "wikibase_item", "format": "json"
                            }, timeout=10)
                            for page in pp.get("query", {}).get("pages", {}).values():
                                qid = page.get("pageprops", {}).get("wikibase_item")
                                if qid and qid not in candidate_qids:
                                    candidate_qids[qid] = f"Found on {wiki_code} ('{title}')"
                if candidate_qids:
                    break
                time.sleep(0.1)
            if candidate_qids:
                break

    if not candidate_qids:
        return []

    # TIER 3: Strictly verify P131 parent hierarchy so no wrong-district match slips through
    q_list = list(candidate_qids.keys())
    resp = safe_request_json(WD_API, params={
        "action": "wbgetentities", "ids": "|".join(q_list),
        "props": "labels|aliases|descriptions|sitelinks|claims", "format": "json"
    }, timeout=15)

    p131_to_fetch = set()
    temp_entities = {}
    for qid, ent in resp.get("entities", {}).items():
        if "missing" in ent:
            continue
        labels = ent.get("labels", {})
        p131_ids = [
            s.get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("id")
            for s in ent.get("claims", {}).get("P131", [])
        ]
        p131_ids = [p for p in p131_ids if p]
        p131_to_fetch.update(p131_ids)
        temp_entities[qid] = {
            "qid": qid,
            "has_wd_label": bool(labels),
            "label": labels.get("en", {}).get("value") or (next(iter(labels.values())).get("value", "") if labels else ""),
            "desc": ent.get("descriptions", {}).get("en", {}).get("value", ""),
            "wiki_titles": {sv["title"] for sv in ent.get("sitelinks", {}).values()},
            "wikis": {sk for sk in ent.get("sitelinks", {}).keys() if sk.endswith("wiki")},
            "names": {lv["value"] for lv in labels.values()} | {sv["title"] for sv in ent.get("sitelinks", {}).values()},
            "parents": set(),
            "_p131": p131_ids
        }

    if p131_to_fetch:
        pr = safe_request_json(WD_API, params={
            "action": "wbgetentities", "ids": "|".join(list(p131_to_fetch)[:50]),
            "props": "labels", "languages": "en", "format": "json"
        }, timeout=15)
        p_map = {pq: pe.get("labels", {}).get("en", {}).get("value", "") for pq, pe in pr.get("entities", {}).items()}
        for qid, w in temp_entities.items():
            for pq in w["_p131"]:
                if p_map.get(pq):
                    w["parents"].add(p_map[pq])

    verified_hits = []
    for qid, w in temp_entities.items():
        sparql_index["entities"][qid] = w
        # Check name match across labels & all Wikipedia titles + P131 location match
        name_ok = any(check_name_match(clean_v, n) in ("exact", "variant") for n in w["names"] if n)
        loc_ok, _ = verify_entity_location(w, state, dist, subdist, "", "")
        if name_ok and loc_ok:
            verified_hits.append((qid, candidate_qids[qid]))

    return verified_hits

print("Universal 300+ Wikipedia Hunter loaded successfully!")

from indic_transliteration import sanscript
from indic_transliteration.sanscript import transliterate

def latin_to_devanagari_variants(text: str) -> list:
    """Converts English/Latin village or district names into Devanagari script variants."""
    clean = re.sub(r"\s*\([^)]*\)", "", str(text)).strip().lower()
    if not clean:
        return []
    variants = set()
    try:
        # ITRANS / HK phonetic mapping to Devanagari (e.g., purna -> पूर्णा, chamoli -> चमोली)
        variants.add(transliterate(clean, sanscript.ITRANS, sanscript.DEVANAGARI))
        variants.add(transliterate(clean.replace("a", "aa"), sanscript.ITRANS, sanscript.DEVANAGARI))
        variants.add(transliterate(clean.replace("u", "oo"), sanscript.ITRANS, sanscript.DEVANAGARI))
        variants.add(transliterate(clean.replace("i", "ee"), sanscript.ITRANS, sanscript.DEVANAGARI))
    except Exception:
        pass
    return [v for v in variants if v]

def hunt_across_all_wikipedias(village: str, subdist: str, dist: str, state: str) -> list:
    """
    Universal Latin + Devanagari Multi-Wikipedia Hunter:
    Searches both Latin ('Purna') and Devanagari ('पूर्णा') across English, Hindi, Newar, Nepali & 20+ Wikipedias.
    """
    clean_v = re.sub(r"\s*\([^)]*\)", "", village).strip()
    if not clean_v:
        return []
    first_word = clean_v.split()[0]
    candidate_qids = {}

    # Generate Devanagari script equivalents for Hindi/Newar/Nepali/Sanskrit Wikipedias
    deva_villages = latin_to_devanagari_variants(clean_v)
    deva_dists = latin_to_devanagari_variants(dist)
    deva_subs = latin_to_devanagari_variants(subdist)

    devanagari_wikis = {"hiwiki", "newwiki", "newiki", "sawiki", "bhwiki", "maiwiki", "mrwiki"}

       for wiki_code, api_url in ALL_WORLD_WIKIPEDIAS.items():
        queries = []
        if wiki_code in devanagari_wikis and deva_villages:
            dv = deva_villages[0]
            dd = deva_dists[0] if deva_dists else ""
            ds = deva_subs[0] if deva_subs else ""
            if dd:
                queries.append(f"{dv} {dd}")
            if ds:
                queries.append(f"{dv} {ds}")
            queries.append(dv)
        else:
            if dist:
                queries.append(f"{clean_v} {dist}")
            if subdist:
                queries.append(f"{clean_v} {subdist}")
            if wiki_code in ("enwiki", "simplewiki"):
                queries.append(f"{first_word}~1 {dist}")

        for q in queries:
            res = safe_request_json(api_url, params={
                "action": "query", "list": "search", "srsearch": q, "format": "json", "srlimit": 4
            }, timeout=10)
            for item in res.get("query", {}).get("search", []):
                title = item.get("title", "")
                snippet = re.sub(r"<[^>]+>", "", item.get("snippet", ""))
                # unidecode converts Devanagari 'पूर्णा' -> 'puurnnaa' so check_name_match matches 'Purna'!
                if check_name_match(clean_v, title) in ("exact", "variant"):
                    geo_text = normalize_name(f"{title} {snippet}")
                    if any(normalize_name(g) in geo_text or phonetic_indian_key(g) in phonetic_indian_key(geo_text) for g in [dist, subdist, state] if g):
                        pp = safe_request_json(api_url, params={
                            "action": "query", "titles": title, "prop": "pageprops", "ppprop": "wikibase_item", "format": "json"
                        }, timeout=10)
                        for page in pp.get("query", {}).get("pages", {}).values():
                            qid = page.get("pageprops", {}).get("wikibase_item")
                            if qid and qid not in candidate_qids:
                                candidate_qids[qid] = f"Found on {wiki_code} ('{title}')"
            if candidate_qids:
                break
            time.sleep(0.1)
        if candidate_qids:
            break

    if not candidate_qids:
        return []

    # Verify P131 parent hierarchy (supports both English & Devanagari parent labels!)
    q_list = list(candidate_qids.keys())
    resp = safe_request_json(WD_API, params={
        "action": "wbgetentities", "ids": "|".join(q_list),
        "props": "labels|aliases|descriptions|sitelinks|claims", "format": "json"
    }, timeout=15)

    p131_to_fetch = set()
    temp_entities = {}
    for qid, ent in resp.get("entities", {}).items():
        if "missing" in ent:
            continue
        labels = ent.get("labels", {})
        p131_ids = [
            s.get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("id")
            for s in ent.get("claims", {}).get("P131", [])
        ]
        p131_ids = [p for p in p131_ids if p]
        p131_to_fetch.update(p131_ids)
        temp_entities[qid] = {
            "qid": qid,
            "has_wd_label": bool(labels),
            "label": labels.get("en", {}).get("value") or (next(iter(labels.values())).get("value", "") if labels else ""),
            "desc": ent.get("descriptions", {}).get("en", {}).get("value", ""),
            "wiki_titles": {sv["title"] for sv in ent.get("sitelinks", {}).values()},
            "wikis": {sk for sk in ent.get("sitelinks", {}).keys() if sk.endswith("wiki")},
            "names": {lv["value"] for lv in labels.values()} | {sv["title"] for sv in ent.get("sitelinks", {}).values()},
            "parents": set(),
            "_p131": p131_ids
        }

    if p131_to_fetch:
        pr = safe_request_json(WD_API, params={
            "action": "wbgetentities", "ids": "|".join(list(p131_to_fetch)[:50]),
            "props": "labels", "languages": "en|hi|new", "format": "json"
        }, timeout=15)
        for pq, pe in pr.get("entities", {}).items():
            p_lbls = [v["value"] for v in pe.get("labels", {}).values()]
            for qid, w in temp_entities.items():
                if pq in w["_p131"]:
                    w["parents"].update(p_lbls)

    verified_hits = []
    for qid, w in temp_entities.items():
        sparql_index["entities"][qid] = w
        name_ok = any(check_name_match(clean_v, n) in ("exact", "variant") for n in w["names"] if n)
        loc_ok, _ = verify_entity_location(w, state, dist, subdist, "", "")
        if name_ok and loc_ok:
            verified_hits.append((qid, candidate_qids[qid]))

    return verified_hits

print("Devanagari + Latin Universal Wikipedia Hunter loaded!")

import gradio as gr

custom_kg_theme = gr.themes.Ocean(
    primary_hue="cyan",
    secondary_hue="slate",
    neutral_hue="slate",
    font=[gr.themes.GoogleFont("Inter"), "ui-sans-serif", "system-ui", "sans-serif"],
    font_mono=[gr.themes.GoogleFont("JetBrains Mono"), "ui-monospace", "monospace"],
).set(
    body_background_fill="*neutral_50",
    block_background_fill="white",
    block_border_width="1px",
    block_shadow="0 4px 12px rgba(0, 0, 0, 0.05)",
    button_primary_background_fill="*primary_600",
    button_primary_background_fill_hover="*primary_700",
)

def process_batch_pipeline(file_obj, use_demo=False):
    if use_demo:
        file_path = make_built_in_demo_file()
    elif file_obj is not None:
        file_path = file_obj if isinstance(file_obj, str) else file_obj.name
    else:
        return "Upload a file or click 'Load Built-In Trap Demo Batch'.", None, None, None, None, pd.DataFrame(), pd.DataFrame()

    up_df = pd.read_csv(file_path, dtype=str).fillna("") if file_path.lower().endswith(".csv") else pd.read_excel(file_path, dtype=str).fillna("")
    up_df.columns = [str(c).strip() for c in up_df.columns]
    up_df = up_df[up_df.apply(lambda r: any(str(v).strip() != "" for v in r), axis=1)].reset_index(drop=True)
    for code_col in ["LGD village code", "Census 2011 code"]:
        if code_col in up_df.columns:
            up_df[code_col] = up_df[code_col].apply(lambda x: re.sub(r"\.0$", "", str(x).strip()))

    local_sparql = build_targeted_sparql_index(up_df)
    sparql_index["entities"].update(local_sparql["entities"])
    sparql_index["by_census"].update(local_sparql["by_census"])
    sparql_index["by_lgd"].update(local_sparql["by_lgd"])
    sparql_index["by_district"].update(local_sparql["by_district"])

    qids_needed = set()
    for col in ["Data Commons ID", "NEW DATA COMMONS ID", "Wikidata ID", "NEW WIKIDATA ID"]:
        if col in up_df.columns:
            qids_needed.update(q for q in up_df[col].apply(extract_qid) if q)

    row_candidates.clear()
    for idx, row in up_df.iterrows():
        village, subdist, dist, state = safe_col(row, "Village"), safe_col(row, "Sub-district"), safe_col(row, "District"), safe_col(row, "State")
        census, lgd = safe_col(row, "Census 2011 code"), safe_col(row, "LGD village code")
        matches = []
        if census and census in sparql_index["by_census"]:
            matches.append((sparql_index["by_census"][census]["qid"], f"Exact Census 2011 Code ({census})"))
        elif lgd and lgd in sparql_index["by_lgd"]:
            matches.append((sparql_index["by_lgd"][lgd]["qid"], f"Exact LGD Code ({lgd})"))
        else:
            for item in sparql_index["by_district"].get(normalize_name(dist), []):
                if any(check_name_match(village, n) in ("exact", "variant") for n in item["names"]):
                    matches.append((item["qid"], f"District SPARQL Match ({dist})"))

        existing_q = extract_qid(safe_col(row, "NEW WIKIDATA ID") or safe_col(row, "Wikidata ID") or safe_col(row, "Data Commons ID"))
        if not matches and not existing_q:
            matches.extend(hunt_across_all_wikipedias(village, subdist, dist, state))

        row_candidates[idx] = matches
        for q, _ in matches:
            qids_needed.add(q)

    all_q_list = sorted(list(qids_needed))
    parent_ids = set()
    for i in range(0, len(all_q_list), 50):
        resp = safe_request_json(WD_API, params={"action": "wbgetentities", "ids": "|".join(all_q_list[i:i+50]), "props": "labels|aliases|descriptions|sitelinks|claims", "format": "json"}, timeout=20)
        for qid, ent in resp.get("entities", {}).items():
            if "missing" in ent:
                continue
            sparql_index["entities"].setdefault(qid, {"qid": qid, "label": "", "has_wd_label": False, "census": "", "lgd": "", "names": set(), "wiki_titles": set(), "wikis": set(), "parents": set(), "desc": ""})
            w = sparql_index["entities"][qid]
            w.setdefault("wiki_titles", set())
            w.setdefault("wikis", set())
            w.setdefault("names", set())
            w.setdefault("parents", set())
            labels = ent.get("labels", {})
            if labels:
                w["has_wd_label"] = True
                w["label"] = labels.get("en", {}).get("value") or next(iter(labels.values())).get("value", "")
                for lv in labels.values():
                    w["names"].add(lv["value"])
            else:
                w["has_wd_label"] = False
                w["label"] = ""
            for sk, sv in ent.get("sitelinks", {}).items():
                if sk.endswith("wiki"):
                    w["wikis"].add(sk)
                    w["wiki_titles"].add(sv["title"])
                    w["names"].add(sv["title"])
            for stmt in ent.get("claims", {}).get("P131", []):
                val = stmt.get("mainsnak", {}).get("datavalue", {}).get("value", {})
                if isinstance(val, dict) and "id" in val:
                    parent_ids.add(val["id"])
                    w.setdefault("_p131_qids", set()).add(val["id"])

    if parent_ids:
        p_list = sorted(list(parent_ids))
        p_labels = {}
        for i in range(0, len(p_list), 50):
            p_resp = safe_request_json(WD_API, params={"action": "wbgetentities", "ids": "|".join(p_list[i:i+50]), "props": "labels", "languages": "en", "format": "json"}, timeout=15)
            for pq, pe in p_resp.get("entities", {}).items():
                if pe.get("labels", {}).get("en"):
                    p_labels[pq] = pe["labels"]["en"]["value"]
        for qid in all_q_list:
            w = sparql_index["entities"].get(qid, {})
            for pq in w.get("_p131_qids", []):
                if p_labels.get(pq):
                    w["parents"].add(p_labels[pq])

    dc_live.update(fetch_dc_bulk(all_q_list))
    coords_map = fetch_coordinates_bulk(all_q_list)

    result_df = run_full_dataframe_audit(up_df)
    healed_df = create_auto_repaired_df(result_df)

    audited_path = "AUDITED_REPORT.xlsx"
    healed_path = "AUTO_REPAIRED_SHEET.xlsx"
    result_df.to_excel(audited_path, index=False)
    healed_df.to_excel(healed_path, index=False)

    kpi_html, donut_fig, map_fig = build_audit_visuals(result_df, coords_map)
    preview_cols = [c for c in ["Village", "District", "Data Commons ID", "Wikidata ID", "Auto_Wikidata_ID", "Auto_Entity_Name", "Audit Comment"] if c in result_df.columns]
    return kpi_html, donut_fig, map_fig, audited_path, healed_path, result_df[preview_cols], result_df[preview_cols]

def filter_audit_table(full_preview_df, filter_choice):
    if full_preview_df is None or len(full_preview_df) == 0:
        return pd.DataFrame()
    if filter_choice == "Needs Review":
        return full_preview_df[full_preview_df["Audit Comment"].str.startswith("REVIEW")]
    if filter_choice == "Newly Discovered":
        return full_preview_df[full_preview_df["Audit Comment"].str.startswith("FALSE")]
    if filter_choice == "Passed":
        return full_preview_df[full_preview_df["Audit Comment"].str.startswith(("PASS", "CONFIRMED"))]
    return full_preview_df

def single_entity_live_ui(state, district, subdistrict, village, wd_id, dc_id):
    q = extract_qid(wd_id) or extract_qid(dc_id)
    if not q:
        hits = hunt_across_all_wikipedias(village, subdistrict, district, state)
        if hits:
            found_q, src = hits[0]
            return f"DISCOVERED ({src})\n• Wikidata ID: {found_q}\n• Data Commons ID: wikidataId/{found_q}"
        return f"CONFIRMED NOT FOUND\nNo matching settlement in {district}, {state} across Wikidata & 11 Wikipedias."

    if q not in sparql_index["entities"]:
        resp = safe_request_json(WD_API, params={"action": "wbgetentities", "ids": q, "props": "labels|aliases|descriptions|sitelinks|claims", "format": "json"}, timeout=15)
        ent = resp.get("entities", {}).get(q, {})
        if ent and "missing" not in ent:
            labels = ent.get("labels", {})
            p131_ids = [s.get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("id") for s in ent.get("claims", {}).get("P131", [])]
            p131_ids = [p for p in p131_ids if p]
            parents = set()
            if p131_ids:
                pr = safe_request_json(WD_API, params={"action": "wbgetentities", "ids": "|".join(p131_ids), "props": "labels", "languages": "en", "format": "json"}, timeout=15)
                parents = {pe.get("labels", {}).get("en", {}).get("value", "") for pe in pr.get("entities", {}).values() if pe.get("labels", {}).get("en")}
            sparql_index["entities"][q] = {
                "qid": q, "has_wd_label": bool(labels),
                "label": labels.get("en", {}).get("value") or (next(iter(labels.values())).get("value", "") if labels else ""),
                "parents": parents, "desc": ent.get("descriptions", {}).get("en", {}).get("value", ""),
                "wiki_titles": {sv["title"] for sv in ent.get("sitelinks", {}).values()}
            }

    w = sparql_index["entities"].get(q)
    if not w:
        return f"Invalid Wikidata ID: {q} does not exist."
    loc_ok, loc_msg = verify_entity_location(w, state, district, subdistrict, "", "")
    name_label = w.get("label") if w.get("has_wd_label") else "Wikidata has no name"
    status = "PASS" if loc_ok else "REVIEW"
    return f"{status} ({q} — '{name_label}')\n• Location Audit: {loc_msg}"

print("Cell 5B loaded successfully!")

award_winning_head = """
<style>
  @keyframes pulseGlow {
    0%, 100% { box-shadow: 0 0 12px rgba(34, 211, 238, 0.4); }
    50% { box-shadow: 0 0 24px rgba(52, 211, 153, 0.85); }
  }
  #kg-live-canvas {
    position: fixed;
    top: 0; left: 0;
    width: 100vw; height: 100vh;
    z-index: 0;
    pointer-events: none;
    background:
      radial-gradient(circle at 18% 15%, rgba(6, 182, 212, 0.16) 0%, transparent 45%),
      radial-gradient(circle at 82% 80%, rgba(16, 185, 129, 0.14) 0%, transparent 45%),
      linear-gradient(180deg, #030712 0%, #090d16 50%, #020617 100%);
  }
  .gradio-container {
    position: relative;
    z-index: 1;
    max-width: 1380px !important;
    margin: 0 auto !important;
    background: transparent !important;
  }
  .gradio-container .block, .gradio-container .form, .gradio-container .tabs, .gradio-container .tabitem {
    background: rgba(15, 23, 42, 0.72) !important;
    backdrop-filter: blur(16px) !important;
    -webkit-backdrop-filter: blur(16px) !important;
    border: 1px solid rgba(56, 189, 248, 0.22) !important;
    border-radius: 16px !important;
    box-shadow: 0 12px 40px rgba(0, 0, 0, 0.55) !important;
  }
  .gradio-container button.primary {
    background: linear-gradient(135deg, #06b6d4 0%, #10b981 100%) !important;
    border: none !important;
    color: #020617 !important;
    font-weight: 800 !important;
    animation: pulseGlow 3s infinite;
  }
  .gradio-container h1, .gradio-container h2, .gradio-container h3,
  .gradio-container p, .gradio-container label, .gradio-container span {
    color: #f1f5f9 !important;
  }
  .gradio-container input, .gradio-container textarea {
    background: rgba(2, 6, 23, 0.85) !important;
    border: 1px solid rgba(71, 85, 105, 0.6) !important;
    color: #f8fafc !important;
    border-radius: 10px !important;
  }
</style>
<script>
  window.addEventListener("load", () => {
    if (document.getElementById("kg-live-canvas")) return;
    const canvas = document.createElement("canvas");
    canvas.id = "kg-live-canvas";
    document.body.prepend(canvas);
    const ctx = canvas.getContext("2d");

    let w, h, nodes = [], mouse = { x: -999, y: -999 };
    const resize = () => {
      w = canvas.width = window.innerWidth;
      h = canvas.height = window.innerHeight;
    };
    window.addEventListener("resize", resize);
    window.addEventListener("mousemove", e => { mouse.x = e.clientX; mouse.y = e.clientY; });
    resize();

    const palette = ["#22d3ee", "#34d399", "#818cf8", "#38bdf8"];
    for (let i = 0; i < 65; i++) {
      nodes.push({
        x: Math.random() * w, y: Math.random() * h,
        vx: (Math.random() - 0.5) * 0.5, vy: (Math.random() - 0.5) * 0.5,
        r: Math.random() * 2.4 + 1.3,
        color: palette[i % palette.length]
      });
    }

    function animate() {
      ctx.clearRect(0, 0, w, h);
      for (let i = 0; i < nodes.length; i++) {
        let a = nodes[i];
        a.x += a.vx; a.y += a.vy;
        if (a.x < 0 || a.x > w) a.vx *= -1;
        if (a.y < 0 || a.y > h) a.vy *= -1;

        let md = Math.hypot(a.x - mouse.x, a.y - mouse.y);
        if (md < 180) {
          a.x += (mouse.x - a.x) * 0.008;
          a.y += (mouse.y - a.y) * 0.008;
        }

        ctx.beginPath();
        ctx.arc(a.x, a.y, a.r, 0, Math.PI * 2);
        ctx.fillStyle = a.color;
        ctx.fill();

        for (let j = i + 1; j < nodes.length; j++) {
          let b = nodes[j];
          let dist = Math.hypot(a.x - b.x, a.y - b.y);
          if (dist < 155) {
            ctx.beginPath();
            ctx.moveTo(a.x, a.y);
            ctx.lineTo(b.x, b.y);
            ctx.strokeStyle = `rgba(34, 211, 238, ${0.24 * (1 - dist / 155)})`;
            ctx.lineWidth = 1;
            ctx.stroke();
          }
        }
      }
      requestAnimationFrame(animate);
    }
    animate();
  });
</script>
"""

def single_entity_rich_card(state, district, subdistrict, village, wd_id, dc_id):
    raw_result = single_entity_live_ui(state, district, subdistrict, village, wd_id, dc_id)
    q = extract_qid(wd_id) or extract_qid(dc_id) or extract_qid(raw_result)

    if raw_result.startswith("PASS"):
        badge_bg, badge_border, badge_text, title = "rgba(6,78,59,0.65)", "#10b981", "#34d399", "VERIFIED MATCH"
    elif raw_result.startswith("DISCOVERED"):
        badge_bg, badge_border, badge_text, title = "rgba(120,53,15,0.65)", "#f59e0b", "#fbbf24", "AUTO-DISCOVERED ACROSS WIKIPEDIAS"
    elif raw_result.startswith("REVIEW"):
        badge_bg, badge_border, badge_text, title = "rgba(127,29,29,0.65)", "#ef4444", "#f87171", "LOCATION / ENTITY TRAP CAUGHT"
    else:
        badge_bg, badge_border, badge_text, title = "rgba(30,41,59,0.75)", "#64748b", "#cbd5e1", "ENTITY AUDIT RESULT"

    links_html = ""
    if q:
        wd_url = "https://" + f"www.wikidata.org/wiki/{q}"
        dc_url = "https://" + f"datacommons.org/browser/wikidataId/{q}"
        links_html = f"""
        <div style="margin-top:14px; display:flex; gap:10px; flex-wrap:wrap;">
          <a href="{wd_url}" target="_blank" style="background:#0891b2; color:#fff; padding:7px 14px; border-radius:8px; text-decoration:none; font-size:12px; font-weight:700;">Inspect {q} on Wikidata</a>
          <a href="{dc_url}" target="_blank" style="background:#059669; color:#fff; padding:7px 14px; border-radius:8px; text-decoration:none; font-size:12px; font-weight:700;">Inspect wikidataId/{q} on Data Commons</a>
        </div>
        """

    return f"""
    <div style="background:{badge_bg}; border:1px solid {badge_border}; border-radius:14px; padding:20px; font-family:'Inter',sans-serif;">
      <div style="font-size:12px; font-weight:800; letter-spacing:1.2px; color:{badge_text}; margin-bottom:6px;">{title}</div>
      <div style="font-size:18px; font-weight:700; color:#f8fafc; margin-bottom:8px;">{village} — {subdistrict}, {district} ({state})</div>
      <pre style="white-space:pre-wrap; font-family:'JetBrains Mono',monospace; font-size:13px; color:#e2e8f0; background:rgba(2,6,23,0.6); padding:12px; border-radius:8px; margin:0;">{raw_result}</pre>
      {links_html}
    </div>
    """

hero_banner_html = """
<div style="text-align:center; padding:18px 10px 8px 10px; font-family:'Inter',sans-serif;">
  <div style="display:inline-block; background:rgba(6,182,212,0.15); border:1px solid rgba(34,211,238,0.45); color:#22d3ee; font-size:11px; font-weight:800; letter-spacing:1.5px; padding:5px 14px; border-radius:999px; margin-bottom:10px;">
    ● LIVE KNOWLEDGE GRAPH ENGINE • 11 WIKIPEDIAS + SPARQL + DATA COMMONS
  </div>
  <h1 style="font-size:34px; font-weight:900; margin:0; background:linear-gradient(90deg, #f8fafc 0%, #38bdf8 50%, #34d399 100%); -webkit-background-clip:text; -webkit-text-fill-color:transparent;">
    Multilingual Knowledge Graph Reconciliation Command Center
  </h1>
  <p style="color:#94a3b8; font-size:14px; max-width:760px; margin:8px auto 0 auto;">
    Autonomous entity discovery, Indic phonetic transliteration matching, P131 geographic hierarchy verification, and auto-healing Excel exports.
  </p>
</div>
"""

print("Cell 5C loaded successfully!")

from indic_transliteration import sanscript
from indic_transliteration.sanscript import transliterate

def latin_to_devanagari_variants(text: str) -> list:
    """Generates accurate Devanagari variants including retroflex N/T/D/R (e.g. Purna -> पूर्णा, Karnaprayag -> कर्णप्रयाग)."""
    clean = re.sub(r"\s*\([^)]*\)", "", str(text)).strip().lower()
    if not clean:
        return []
    # Generate ITRANS candidates covering long vowels (aa/ee/oo) and retroflex consonants (N, T, D, R, Sh)
    itrans_forms = {
        clean,
        clean + "a",
        clean.replace("u", "oo").replace("i", "ee"),
        clean.replace("n", "N"),
        clean.replace("n", "N") + "a",
        clean.replace("u", "oo").replace("n", "N") + "a",
        clean.replace("rn", "rN"),
        clean.replace("rn", "rN") + "a",
        clean.replace("u", "oo").replace("rn", "rN") + "a",
        clean.replace("t", "T").replace("d", "D"),
        clean.replace("sh", "Sh"),
    }
    variants = []
    for form in itrans_forms:
        try:
            dev = transliterate(form, sanscript.ITRANS, sanscript.DEVANAGARI)
            if dev and dev not in variants:
                variants.append(dev)
        except Exception:
            pass
    return variants[:8]

def hunt_across_all_wikipedias(village: str, subdist: str, dist: str, state: str) -> list:
    clean_v = re.sub(r"\s*\([^)]*\)", "", village).strip()
    if not clean_v:
        return []
    first_word = clean_v.split()[0]
    candidate_qids = {}

    deva_villages = latin_to_devanagari_variants(clean_v)
    deva_dists = latin_to_devanagari_variants(dist)
    deva_subs = latin_to_devanagari_variants(subdist)
    devanagari_wikis = {"hiwiki", "newwiki", "newiki", "sawiki", "bhwiki", "maiwiki", "mrwiki"}

        for wiki_code, api_url in ALL_WORLD_WIKIPEDIAS.items():
        queries = []
        if wiki_code in devanagari_wikis and deva_villages:
            # Combine top Devanagari village variants with District / Sub-district (e.g. पूर्णा कर्णप्रयाग)
            dd = deva_dists[0] if deva_dists else ""
            ds = deva_subs[0] if deva_subs else ""
            for dv in deva_villages[:5]:
                if ds:
                    queries.append(f"{dv} {ds}")
                if dd:
                    queries.append(f"{dv} {dd}")
        else:
            if dist:
                queries.append(f"{clean_v} {dist}")
            if subdist:
                queries.append(f"{clean_v} {subdist}")
            if wiki_code in ("enwiki", "simplewiki"):
                queries.append(f"{first_word}~1 {dist}")

        for q in queries:
            res = safe_request_json(api_url, params={
                "action": "query", "list": "search", "srsearch": q, "format": "json", "srlimit": 4
            }, timeout=10)
            for item in res.get("query", {}).get("search", []):
                title = item.get("title", "")
                snippet = re.sub(r"<[^>]+>", "", item.get("snippet", ""))
                if check_name_match(clean_v, title) in ("exact", "variant"):
                    geo_text = normalize_name(f"{title} {snippet}")
                    if any(normalize_name(g) in geo_text or phonetic_indian_key(g) in phonetic_indian_key(geo_text) for g in [dist, subdist, state] if g):
                        pp = safe_request_json(api_url, params={
                            "action": "query", "titles": title, "prop": "pageprops", "ppprop": "wikibase_item", "format": "json"
                        }, timeout=10)
                        for page in pp.get("query", {}).get("pages", {}).values():
                            qid = page.get("pageprops", {}).get("wikibase_item")
                            if qid and qid not in candidate_qids:
                                candidate_qids[qid] = f"Found on {wiki_code} ('{title}')"
            if candidate_qids:
                break
            time.sleep(0.08)
        if candidate_qids:
            break

    if not candidate_qids:
        return []

    q_list = list(candidate_qids.keys())
    resp = safe_request_json(WD_API, params={
        "action": "wbgetentities", "ids": "|".join(q_list),
        "props": "labels|aliases|descriptions|sitelinks|claims", "format": "json"
    }, timeout=15)

    p131_to_fetch = set()
    temp_entities = {}
    for qid, ent in resp.get("entities", {}).items():
        if "missing" in ent:
            continue
        labels = ent.get("labels", {})
        p131_ids = [s.get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("id") for s in ent.get("claims", {}).get("P131", [])]
        p131_ids = [p for p in p131_ids if p]
        p131_to_fetch.update(p131_ids)
        temp_entities[qid] = {
            "qid": qid,
            "has_wd_label": bool(labels),
            "label": labels.get("en", {}).get("value") or (next(iter(labels.values())).get("value", "") if labels else ""),
            "desc": ent.get("descriptions", {}).get("en", {}).get("value", ""),
            "wiki_titles": {sv["title"] for sv in ent.get("sitelinks", {}).values()},
            "wikis": {sk for sk in ent.get("sitelinks", {}).keys() if sk.endswith("wiki")},
            "names": {lv["value"] for lv in labels.values()} | {sv["title"] for sv in ent.get("sitelinks", {}).values()},
            "parents": set(),
            "_p131": p131_ids
        }

    if p131_to_fetch:
        pr = safe_request_json(WD_API, params={
            "action": "wbgetentities", "ids": "|".join(list(p131_to_fetch)[:50]),
            "props": "labels", "languages": "en|hi|new", "format": "json"
        }, timeout=15)
        for pq, pe in pr.get("entities", {}).items():
            p_lbls = [v["value"] for v in pe.get("labels", {}).values()]
            for qid, w in temp_entities.items():
                if pq in w["_p131"]:
                    w["parents"].update(p_lbls)

    verified_hits = []
    for qid, w in temp_entities.items():
        sparql_index["entities"][qid] = w
        name_ok = any(check_name_match(clean_v, n) in ("exact", "variant") for n in w["names"] if n)
        loc_ok, _ = verify_entity_location(w, state, dist, subdist, "", "")
        if name_ok and loc_ok:
            verified_hits.append((qid, candidate_qids[qid]))

    return verified_hits

def single_entity_live_ui(state, district, subdistrict, village, wd_id, dc_id):
    q = extract_qid(wd_id) or extract_qid(dc_id)
    if not q:
        hits = hunt_across_all_wikipedias(village, subdistrict, district, state)
        if hits:
            found_q, src = hits[0]
            w = sparql_index["entities"].get(found_q, {})
            name_label = w.get("label") if w.get("has_wd_label") else "Wikidata has no name"
            return f"DISCOVERED ({src})\n• Wikidata ID: {found_q} ('{name_label}')\n• Data Commons ID: wikidataId/{found_q}"
        return f"CONFIRMED NOT FOUND\nNo matching settlement in {district}, {state} across Wikidata & all 23+ Wikipedia editions."

    if q not in sparql_index["entities"]:
        resp = safe_request_json(WD_API, params={"action": "wbgetentities", "ids": q, "props": "labels|aliases|descriptions|sitelinks|claims", "format": "json"}, timeout=15)
        ent = resp.get("entities", {}).get(q, {})
        if ent and "missing" not in ent:
            labels = ent.get("labels", {})
            p131_ids = [s.get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("id") for s in ent.get("claims", {}).get("P131", [])]
            p131_ids = [p for p in p131_ids if p]
            parents = set()
            if p131_ids:
                pr = safe_request_json(WD_API, params={"action": "wbgetentities", "ids": "|".join(p131_ids), "props": "labels", "languages": "en|hi|new", "format": "json"}, timeout=15)
                for pe in pr.get("entities", {}).values():
                    parents.update(v["value"] for v in pe.get("labels", {}).values())
            sparql_index["entities"][q] = {
                "qid": q, "has_wd_label": bool(labels),
                "label": labels.get("en", {}).get("value") or (next(iter(labels.values())).get("value", "") if labels else ""),
                "parents": parents, "desc": ent.get("descriptions", {}).get("en", {}).get("value", ""),
                "wiki_titles": {sv["title"] for sv in ent.get("sitelinks", {}).values()}
            }

    w = sparql_index["entities"].get(q)
    if not w:
        return f"Invalid Wikidata ID: {q} does not exist."
    loc_ok, loc_msg = verify_entity_location(w, state, district, subdistrict, "", "")
    name_label = w.get("label") if w.get("has_wd_label") else "Wikidata has no name"
    status = "PASS" if loc_ok else "REVIEW"
    return f"{status} ({q} — '{name_label}')\n• Location Audit: {loc_msg}"

print("Devanagari retroflex + Latin Universal Hunter & UI handler updated!")

def google_transliterate_to_hindi(text: str) -> list:
    """Uses Google Input Tools (hi-t-i0-und) to convert English names into exact native Devanagari spellings."""
    clean = re.sub(r"\s*\([^)]*\)", "", str(text)).strip()
    if not clean:
        return []
        url = "https://" + ".".join(["inputtools", "google", "com"]) + "/request"
    params = {"text": clean, "itc": "hi-t-i0-und", "num": 5, "cp": 0, "cs": 1, "ie": "utf-8", "oe": "utf-8"}
    try:
        r = requests.get(url, params=params, timeout=8).json()
        if r and r[0] == "SUCCESS":
            # r[1][0][1] contains the ranked list of native Hindi/Devanagari spellings (e.g. ['पूर्णा', 'पूर्ण', ...])
            return r[1][0][1]
    except Exception:
        pass
    return []

def hunt_across_all_wikipedias(village: str, subdist: str, dist: str, state: str) -> list:
    clean_v = re.sub(r"\s*\([^)]*\)", "", village).strip()
    if not clean_v:
        return []
    first_word = clean_v.split()[0]
    candidate_qids = {}

    # Get exact native Hindi/Devanagari spellings via Google Input Tools (e.g. Purna -> ['पूर्णा', 'पूर्ण'])
    deva_villages = google_transliterate_to_hindi(clean_v)
    deva_subs = google_transliterate_to_hindi(subdist)
    deva_dists = google_transliterate_to_hindi(dist)

    devanagari_wikis = {"hiwiki", "newwiki", "newiki", "sawiki", "bhwiki", "maiwiki", "mrwiki"}

        for wiki_code, api_url in ALL_WORLD_WIKIPEDIAS.items():
        queries = []
        if wiki_code in devanagari_wikis and deva_villages:
            ds = deva_subs[0] if deva_subs else ""
            dd = deva_dists[0] if deva_dists else ""
            for dv in deva_villages[:3]:
                if ds:
                    queries.append(f"{dv} {ds}")
                if dd:
                    queries.append(f"{dv} {dd}")
        else:
            if dist:
                queries.append(f"{clean_v} {dist}")
            if subdist:
                queries.append(f"{clean_v} {subdist}")
            if wiki_code in ("enwiki", "simplewiki"):
                queries.append(f"{first_word}~1 {dist}")

        for q in queries:
            res = safe_request_json(api_url, params={
                "action": "query", "list": "search", "srsearch": q, "format": "json", "srlimit": 4
            }, timeout=10)
            for item in res.get("query", {}).get("search", []):
                title = item.get("title", "")
                snippet = re.sub(r"<[^>]+>", "", item.get("snippet", ""))
                if check_name_match(clean_v, title) in ("exact", "variant"):
                    geo_text = normalize_name(f"{title} {snippet}")
                    if any(normalize_name(g) in geo_text or phonetic_indian_key(g) in phonetic_indian_key(geo_text) for g in [dist, subdist, state] if g):
                        pp = safe_request_json(api_url, params={
                            "action": "query", "titles": title, "prop": "pageprops", "ppprop": "wikibase_item", "format": "json"
                        }, timeout=10)
                        for page in pp.get("query", {}).get("pages", {}).values():
                            qid = page.get("pageprops", {}).get("wikibase_item")
                            if qid and qid not in candidate_qids:
                                candidate_qids[qid] = f"Found on {wiki_code} ('{title}')"
            if candidate_qids:
                break
            time.sleep(0.08)
        if candidate_qids:
            break

    if not candidate_qids:
        return []

    # Verify P131 parent hierarchy (supports English, Hindi & Newar labels!)
    q_list = list(candidate_qids.keys())
    resp = safe_request_json(WD_API, params={
        "action": "wbgetentities", "ids": "|".join(q_list),
        "props": "labels|aliases|descriptions|sitelinks|claims", "format": "json"
    }, timeout=15)

    p131_to_fetch = set()
    temp_entities = {}
    for qid, ent in resp.get("entities", {}).items():
        if "missing" in ent:
            continue
        labels = ent.get("labels", {})
        p131_ids = [s.get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("id") for s in ent.get("claims", {}).get("P131", [])]
        p131_ids = [p for p in p131_ids if p]
        p131_to_fetch.update(p131_ids)
        temp_entities[qid] = {
            "qid": qid,
            "has_wd_label": bool(labels),
            "label": labels.get("en", {}).get("value") or (next(iter(labels.values())).get("value", "") if labels else ""),
            "desc": ent.get("descriptions", {}).get("en", {}).get("value", ""),
            "wiki_titles": {sv["title"] for sv in ent.get("sitelinks", {}).values()},
            "wikis": {sk for sk in ent.get("sitelinks", {}).keys() if sk.endswith("wiki")},
            "names": {lv["value"] for lv in labels.values()} | {sv["title"] for sv in ent.get("sitelinks", {}).values()},
            "parents": set(),
            "_p131": p131_ids
        }

    if p131_to_fetch:
        pr = safe_request_json(WD_API, params={
            "action": "wbgetentities", "ids": "|".join(list(p131_to_fetch)[:50]),
            "props": "labels", "languages": "en|hi|new", "format": "json"
        }, timeout=15)
        for pq, pe in pr.get("entities", {}).items():
            p_lbls = [v["value"] for v in pe.get("labels", {}).values()]
            for qid, w in temp_entities.items():
                if pq in w["_p131"]:
                    w["parents"].update(p_lbls)

    verified_hits = []
    for qid, w in temp_entities.items():
        sparql_index["entities"][qid] = w
        name_ok = any(check_name_match(clean_v, n) in ("exact", "variant") for n in w["names"] if n)
        loc_ok, _ = verify_entity_location(w, state, dist, subdist, "", "")
        if name_ok and loc_ok:
            verified_hits.append((qid, candidate_qids[qid]))

    return verified_hits

print("Quick test of Google Input Tools Hindi transliteration for 'Purna':", google_transliterate_to_hindi("Purna"))

HARVESTED_AREAS = set()

def transliterate_multi_script(text):
    clean = re.sub(r"\s*\([^)]*\)", "", str(text)).strip()
    if not clean:
        return {}
    scripts = {
        "deva": "hi-t-i0-und",
        "urdu": "ur-t-i0-und",
        "guru": "pa-t-i0-und",
        "beng": "bn-t-i0-und",
    }
    results = {}
     url = "https://" + ".".join(["inputtools", "google", "com"]) + "/request"
    for key, itc in scripts.items():
        try:
            r = requests.get(url, params={"text": clean, "itc": itc, "num": 4, "cp": 0, "cs": 1, "ie": "utf-8", "oe": "utf-8"}, timeout=6).json()
            if r and r[0] == "SUCCESS":
                results[key] = r[1][0][1]
        except Exception:
            pass
    return results

def resolve_admin_qids(area_name, state_name=""):
    if not area_name:
        return []
    qids = []
    for query_str in [f"{area_name} {state_name}".strip(), area_name]:
        resp = safe_request_json(WD_API, params={
            "action": "wbsearchentities", "search": query_str, "language": "en",
            "strictlanguage": "false", "type": "item", "limit": 5, "format": "json"
        }, timeout=12)
        for hit in resp.get("search", []):
            desc = hit.get("description", "").lower()
            if any(k in desc for k in ["district", "tehsil", "taluk", "subdistrict", "sub-district", "block", "division", normalize_name(state_name)]):
                if hit["id"] not in qids:
                    qids.append(hit["id"])
        if qids:
            break
    return qids

def harvest_area_all_languages(area_name, state_name=""):
    cache_key = f"{normalize_name(area_name)}|{normalize_name(state_name)}"
    if not area_name or cache_key in HARVESTED_AREAS:
        return
    HARVESTED_AREAS.add(cache_key)

    area_qids = resolve_admin_qids(area_name, state_name)
    if not area_qids:
        return

    for aq in area_qids[:2]:
        q_area = f"""
        SELECT DISTINCT ?item ?enLabel ?anyLabel ?altLabel ?desc ?census ?lgd ?wiki ?wikiTitle WHERE {{
          ?item wdt:P131+ wd:{aq} .
          OPTIONAL {{ ?item rdfs:label ?enLabel . FILTER(LANG(?enLabel) = "en") }}
          OPTIONAL {{ ?item rdfs:label ?anyLabel . }}
          OPTIONAL {{ ?item skos:altLabel ?altLabel . }}
          OPTIONAL {{ ?item schema:description ?desc . FILTER(LANG(?desc) = "en") }}
          OPTIONAL {{ ?item wdt:P5578 ?census . }}
          OPTIONAL {{ ?item wdt:P12095 ?lgd . }}
          OPTIONAL {{ ?wiki schema:about ?item ; schema:name ?wikiTitle ; schema:isPartOf ?site . FILTER(CONTAINS(STR(?site), "wikipedia.org")) }}
        }}
        """
        res = safe_request_json(SPARQL_URL, params={"query": q_area, "format": "json"}, timeout=45)
        for b in res.get("results", {}).get("bindings", []):
            qid = extract_qid(b.get("item", {}).get("value", ""))
            if not qid:
                continue
            if qid not in sparql_index["entities"]:
                sparql_index["entities"][qid] = {
                    "qid": qid, "label": "", "has_wd_label": False, "census": "", "lgd": "",
                    "names": set(), "wiki_titles": set(), "wikis": set(), "parents": {area_name, state_name}, "desc": ""
                }
            ent = sparql_index["entities"][qid]
            ent.setdefault("parents", set()).update([area_name, state_name])
            ent.setdefault("wiki_titles", set())
            ent.setdefault("wikis", set())
            ent.setdefault("names", set())

            if b.get("enLabel"):
                ent["label"] = b["enLabel"]["value"]
                ent["has_wd_label"] = True
                ent["names"].add(b["enLabel"]["value"])
            if b.get("anyLabel"):
                ent["has_wd_label"] = True
                if not ent["label"]:
                    ent["label"] = b["anyLabel"]["value"]
                ent["names"].add(b["anyLabel"]["value"])
            if b.get("altLabel"):
                ent["names"].add(b["altLabel"]["value"])
            if b.get("wikiTitle"):
                wt = b["wikiTitle"]["value"]
                ent["wiki_titles"].add(wt)
                ent["names"].add(wt)
            if b.get("desc"):
                ent["desc"] = b["desc"]["value"]
            if b.get("census"):
                ent["census"] = b["census"]["value"]
                sparql_index["by_census"][ent["census"]] = ent
            if b.get("lgd"):
                ent["lgd"] = b["lgd"]["value"]
                sparql_index["by_lgd"][ent["lgd"]] = ent
            if b.get("wiki"):
                lang_m = re.search(r"https://([a-z\-]+)\.wikipedia\.org", b["wiki"]["value"])
                if lang_m:
                    ent["wikis"].add(f"{lang_m.group(1)}wiki")

        sparql_index["by_district"][normalize_name(area_name)] = [
            e for e in sparql_index["entities"].values()
            if normalize_name(area_name) in [normalize_name(p) for p in e.get("parents", [])]
        ]

print("Part 1 loaded successfully!")

def hunt_across_all_wikipedias(village, subdist, dist, state):
    clean_v = re.sub(r"\s*\([^)]*\)", "", village).strip()
    if not clean_v:
        return []

    if subdist:
        harvest_area_all_languages(subdist, state)
    if dist:
        harvest_area_all_languages(dist, state)

    local_hits = []
    for area in [subdist, dist]:
        if not area:
            continue
        for ent in sparql_index["by_district"].get(normalize_name(area), []):
            if any(check_name_match(clean_v, n) in ("exact", "variant") for n in ent.get("names", []) if n):
                wikis = ", ".join(sorted(list(ent.get("wikis", [])))[:4]) or "Wikidata"
                local_hits.append((ent["qid"], f"Verified in {area} [{wikis}]"))
        if local_hits:
            return local_hits

    v_scripts = transliterate_multi_script(clean_v)
    s_scripts = transliterate_multi_script(subdist)
    d_scripts = transliterate_multi_script(dist)

    deva_wikis = {"hiwiki", "newwiki", "newiki", "sawiki", "bhwiki", "maiwiki", "mrwiki"}
    candidate_qids = {}

       for wiki_code, api_url in ALL_WORLD_WIKIPEDIAS.items():
        queries = []
        if wiki_code in deva_wikis and v_scripts.get("deva"):
            loc_term = (s_scripts.get("deva") or d_scripts.get("deva") or [""])[0]
            for dv in v_scripts["deva"][:3]:
                queries.append(f"{dv} {loc_term}".strip())
        elif wiki_code == "urwiki" and v_scripts.get("urdu"):
            loc_term = (s_scripts.get("urdu") or d_scripts.get("urdu") or [""])[0]
            for uv in v_scripts["urdu"][:2]:
                queries.append(f"{uv} {loc_term}".strip())
        elif wiki_code == "pawiki" and v_scripts.get("guru"):
            loc_term = (s_scripts.get("guru") or d_scripts.get("guru") or [""])[0]
            queries.append(f"{v_scripts['guru'][0]} {loc_term}".strip())
        elif wiki_code == "bnwiki" and v_scripts.get("beng"):
            loc_term = (s_scripts.get("beng") or d_scripts.get("beng") or [""])[0]
            queries.append(f"{v_scripts['beng'][0]} {loc_term}".strip())
        else:
            if subdist:
                queries.append(f"{clean_v} {subdist}")
            if dist:
                queries.append(f"{clean_v} {dist}")

        for q in queries:
            res = safe_request_json(api_url, params={"action": "query", "list": "search", "srsearch": q, "format": "json", "srlimit": 4}, timeout=10)
            for item in res.get("query", {}).get("search", []):
                title = item.get("title", "")
                snippet = re.sub(r"<[^>]+>", "", item.get("snippet", ""))
                if check_name_match(clean_v, title) in ("exact", "variant"):
                    geo_text = normalize_name(f"{title} {snippet}")
                    if any(normalize_name(g) in geo_text or phonetic_indian_key(g) in phonetic_indian_key(geo_text) for g in [dist, subdist, state] if g):
                        pp = safe_request_json(api_url, params={"action": "query", "titles": title, "prop": "pageprops", "ppprop": "wikibase_item", "format": "json"}, timeout=10)
                        for page in pp.get("query", {}).get("pages", {}).values():
                            qid = page.get("pageprops", {}).get("wikibase_item")
                            if qid and qid not in candidate_qids:
                                candidate_qids[qid] = f"Found on {wiki_code} ('{title}')"
            if candidate_qids:
                break
        if candidate_qids:
            break

    if not candidate_qids:
        return []

    q_list = list(candidate_qids.keys())
    resp = safe_request_json(WD_API, params={"action": "wbgetentities", "ids": "|".join(q_list), "props": "labels|aliases|descriptions|sitelinks|claims", "format": "json"}, timeout=15)
    p131_to_fetch = set()
    temp_entities = {}
    for qid, ent in resp.get("entities", {}).items():
        if "missing" in ent:
            continue
        labels = ent.get("labels", {})
        p131_ids = [s.get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("id") for s in ent.get("claims", {}).get("P131", [])]
        p131_ids = [p for p in p131_ids if p]
        p131_to_fetch.update(p131_ids)
        temp_entities[qid] = {
            "qid": qid, "has_wd_label": bool(labels),
            "label": labels.get("en", {}).get("value") or (next(iter(labels.values())).get("value", "") if labels else ""),
            "desc": ent.get("descriptions", {}).get("en", {}).get("value", ""),
            "wiki_titles": {sv["title"] for sv in ent.get("sitelinks", {}).values()},
            "wikis": {sk for sk in ent.get("sitelinks", {}).keys() if sk.endswith("wiki")},
            "names": {lv["value"] for lv in labels.values()} | {sv["title"] for sv in ent.get("sitelinks", {}).values()},
            "parents": set(), "_p131": p131_ids
        }

    if p131_to_fetch:
        pr = safe_request_json(WD_API, params={"action": "wbgetentities", "ids": "|".join(list(p131_to_fetch)[:50]), "props": "labels", "languages": "en|hi|new", "format": "json"}, timeout=15)
        for pq, pe in pr.get("entities", {}).items():
            p_lbls = [v["value"] for v in pe.get("labels", {}).values()]
            for qid, w in temp_entities.items():
                if pq in w["_p131"]:
                    w["parents"].update(p_lbls)

    verified = []
    for qid, w in temp_entities.items():
        sparql_index["entities"][qid] = w
        if any(check_name_match(clean_v, n) in ("exact", "variant") for n in w["names"] if n):
            if verify_entity_location(w, state, dist, subdist, "", "")[0]:
                verified.append((qid, candidate_qids[qid]))
    return verified

print("Part 2 loaded successfully!")

WIKI_DOMAINS = [
    "en.wikipedia.org", "hi.wikipedia.org", "ur.wikipedia.org", "new.wikipedia.org",
    "ne.wikipedia.org", "pa.wikipedia.org", "sa.wikipedia.org", "bh.wikipedia.org",
    "mai.wikipedia.org", "bn.wikipedia.org", "mr.wikipedia.org", "gu.wikipedia.org",
    "ta.wikipedia.org", "te.wikipedia.org", "kn.wikipedia.org", "ml.wikipedia.org",
    "or.wikipedia.org", "as.wikipedia.org", "ce.wikipedia.org", "tt.wikipedia.org",
    "ceb.wikipedia.org", "sv.wikipedia.org", "simple.wikipedia.org"
]

ALL_WIKIPEDIA_ENDPOINTS = {
    d.split(".")[0] + "wiki": "https://" + d + "/w/api.php"
    for d in WIKI_DOMAINS
}

def transliterate_multi_script(text):
    clean = re.sub(r"\s*\([^)]*\)", "", str(text)).strip()
    if not clean:
        return {}
    scripts = {"deva": "hi-t-i0-und", "urdu": "ur-t-i0-und", "guru": "pa-t-i0-und", "beng": "bn-t-i0-und"}
    results = {}
    api_host = "inputtools" + ".google.com"
    url = "https://" + api_host + "/request"
    for key, itc in scripts.items():
        try:
            r = requests.get(url, params={"text": clean, "itc": itc, "num": 4, "cp": 0, "cs": 1, "ie": "utf-8", "oe": "utf-8"}, timeout=6).json()
            if r and r[0] == "SUCCESS":
                results[key] = r[1][0][1]
        except Exception:
            pass
    return results

print("Block A loaded:", len(ALL_WIKIPEDIA_ENDPOINTS), "Wikipedias ready!")

def single_entity_live_ui(state, district, subdistrict, village, wd_id, dc_id):
    q = extract_qid(wd_id) or extract_qid(dc_id)
    if not q:
        hits = hunt_across_all_wikipedias(village, subdistrict, district, state)
        if hits:
            found_q, src = hits[0]
            w = sparql_index["entities"].get(found_q, {})
            name_label = w.get("label") if w.get("has_wd_label") else "Wikidata has no name"
            return f"DISCOVERED ({src})\n• Wikidata ID: {found_q} ('{name_label}')\n• Data Commons ID: wikidataId/{found_q}"
        return f"CONFIRMED NOT FOUND\nNo matching settlement in {subdistrict}, {district} ({state}) across Wikidata & all Wikipedia editions."

    if q not in sparql_index["entities"]:
        resp = safe_request_json(WD_API, params={"action": "wbgetentities", "ids": q, "props": "labels|aliases|descriptions|sitelinks|claims", "format": "json"}, timeout=15)
        ent = resp.get("entities", {}).get(q, {})
        if ent and "missing" not in ent:
            labels = ent.get("labels", {})
            p131_ids = [s.get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("id") for s in ent.get("claims", {}).get("P131", [])]
            p131_ids = [p for p in p131_ids if p]
            parents = set()
            if p131_ids:
                pr = safe_request_json(WD_API, params={"action": "wbgetentities", "ids": "|".join(p131_ids), "props": "labels", "languages": "en|hi|new", "format": "json"}, timeout=15)
                for pe in pr.get("entities", {}).values():
                    parents.update(v["value"] for v in pe.get("labels", {}).values())
            sparql_index["entities"][q] = {
                "qid": q, "has_wd_label": bool(labels),
                "label": labels.get("en", {}).get("value") or (next(iter(labels.values())).get("value", "") if labels else ""),
                "parents": parents, "desc": ent.get("descriptions", {}).get("en", {}).get("value", ""),
                "wiki_titles": {sv["title"] for sv in ent.get("sitelinks", {}).values()}
            }

    w = sparql_index["entities"].get(q)
    if not w:
        return f"REVIEW: Invalid Wikidata ID {q} does not exist."
    loc_ok, loc_msg = verify_entity_location(w, state, district, subdistrict, "", "")
    name_label = w.get("label") if w.get("has_wd_label") else "Wikidata has no name"
    status = "PASS" if loc_ok else "REVIEW"
    return f"{status} ({q} — '{name_label}')\n• Location Audit: {loc_msg}"

print("Block B loaded!")

from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import lru_cache

PRIORITY_WIKIS = ALL_WORLD_WIKIPEDIAS

@lru_cache(maxsize=512)
def cached_transliterate_hindi(text: str) -> tuple:
    clean = re.sub(r"\s*\([^)]*\)", "", str(text)).strip()
    if not clean:
        return ()
        url = "https://" + ".".join(["inputtools", "google", "com"]) + "/request"
    try:
        r = requests.get(url, params={"text": clean, "itc": "hi-t-i0-und", "num": 3, "cp": 0, "cs": 1, "ie": "utf-8", "oe": "utf-8"}, timeout=5).json()
        if r and r[0] == "SUCCESS":
            return tuple(r[1][0][1])
    except Exception:
        pass
    return ()

def fast_hunt_single_row(village: str, subdist: str, dist: str, state: str) -> list:
    clean_v = re.sub(r"\s*\([^)]*\)", "", village).strip()
    if not clean_v:
        return []

    # 1. Check already-harvested Sub-district & District cache first (instant, 0 network calls)
    for area in [subdist, dist]:
        if not area:
            continue
        for ent in sparql_index["by_district"].get(normalize_name(area), []):
            if any(check_name_match(clean_v, n) in ("exact", "variant") for n in ent.get("names", []) if n):
                wikis = ", ".join(sorted(list(ent.get("wikis", [])))[:4]) or "Wikidata"
                return [(ent["qid"], f"Verified in {area} [{wikis}]")]

    # 2. Global Cross-Language Wikidata Search (covers all 300+ Wikipedias in 1 call)
    candidate_qids = {}
    for q in [f"{clean_v} {subdist}".strip(), f"{clean_v} {dist}".strip()]:
        if not q:
            continue
        resp = safe_request_json(WD_API, params={
            "action": "wbsearchentities", "search": q, "language": "en",
            "strictlanguage": "false", "type": "item", "limit": 5, "format": "json"
        }, timeout=8)
        for hit in resp.get("search", []):
            if hit.get("id"):
                candidate_qids[hit["id"]] = "Global Cross-Wiki Search"
        if candidate_qids:
            break

    # 3. Search Priority English + Devanagari Wikipedias if not found yet
    if not candidate_qids:
        deva_v = cached_transliterate_hindi(clean_v)
        deva_loc = (cached_transliterate_hindi(subdist) or cached_transliterate_hindi(dist) or ("",))[0]
        deva_wikis = {"hiwiki", "newwiki", "newiki", "mrwiki"}

        for wiki_code, api_url in PRIORITY_WIKIS.items():
            if wiki_code in deva_wikis and deva_v:
                q_list = [f"{dv} {deva_loc}".strip() for dv in deva_v[:2]]
            else:
                q_list = [f"{clean_v} {subdist or dist}".strip()]

            for q in q_list:
                res = safe_request_json(api_url, params={"action": "query", "list": "search", "srsearch": q, "format": "json", "srlimit": 3}, timeout=8)
                for item in res.get("query", {}).get("search", []):
                    title = item.get("title", "")
                    snippet = re.sub(r"<[^>]+>", "", item.get("snippet", ""))
                    if check_name_match(clean_v, title) in ("exact", "variant"):
                        geo_text = normalize_name(f"{title} {snippet}")
                        if any(normalize_name(g) in geo_text or phonetic_indian_key(g) in phonetic_indian_key(geo_text) for g in [dist, subdist, state] if g):
                            pp = safe_request_json(api_url, params={"action": "query", "titles": title, "prop": "pageprops", "ppprop": "wikibase_item", "format": "json"}, timeout=8)
                            for page in pp.get("query", {}).get("pages", {}).values():
                                qid = page.get("pageprops", {}).get("wikibase_item")
                                if qid:
                                    candidate_qids[qid] = f"Found on {wiki_code} ('{title}')"
                if candidate_qids:
                    break
            if candidate_qids:
                break

    return [(q, src) for q, src in candidate_qids.items()]

print("Fast Parallel Multi-Wiki Hunter loaded!")

def process_batch_pipeline(file_obj, use_demo=False, progress=gr.Progress()):
    progress(0.05, desc="Step 1/5: Reading & cleaning uploaded spreadsheet...")
    if use_demo:
        file_path = make_built_in_demo_file()
    elif file_obj is not None:
        file_path = file_obj if isinstance(file_obj, str) else file_obj.name
    else:
        return "Upload a file or click 'Load Built-In Trap Demo Batch'.", None, None, None, None, pd.DataFrame(), pd.DataFrame()

    up_df = pd.read_csv(file_path, dtype=str).fillna("") if file_path.lower().endswith(".csv") else pd.read_excel(file_path, dtype=str).fillna("")
    up_df.columns = [str(c).strip() for c in up_df.columns]
    up_df = up_df[up_df.apply(lambda r: any(str(v).strip() != "" for v in r), axis=1)].reset_index(drop=True)
    for code_col in ["LGD village code", "Census 2011 code"]:
        if code_col in up_df.columns:
            up_df[code_col] = up_df[code_col].apply(lambda x: re.sub(r"\.0$", "", str(x).strip()))

    progress(0.15, desc=f"Step 2/5: Harvesting Wikidata SPARQL index for {len(up_df)} rows...")
    local_sparql = build_targeted_sparql_index(up_df)
    sparql_index["entities"].update(local_sparql["entities"])
    sparql_index["by_census"].update(local_sparql["by_census"])
    sparql_index["by_lgd"].update(local_sparql["by_lgd"])
    sparql_index["by_district"].update(local_sparql["by_district"])

    # Pre-harvest unique Sub-districts & Districts once in advance
    unique_areas = {(safe_col(r, "Sub-district"), safe_col(r, "State")) for _, r in up_df.iterrows() if safe_col(r, "Sub-district")}
    unique_areas.update({(safe_col(r, "District"), safe_col(r, "State")) for _, r in up_df.iterrows() if safe_col(r, "District")})
    for area_name, st_name in unique_areas:
        harvest_area_all_languages(area_name, st_name)

    qids_needed = set()
    for col in ["Data Commons ID", "NEW DATA COMMONS ID", "Wikidata ID", "NEW WIKIDATA ID"]:
        if col in up_df.columns:
            qids_needed.update(q for q in up_df[col].apply(extract_qid) if q)

    row_candidates.clear()
    unmatched_tasks = []

    for idx, row in up_df.iterrows():
        village, subdist, dist, state = safe_col(row, "Village"), safe_col(row, "Sub-district"), safe_col(row, "District"), safe_col(row, "State")
        census, lgd = safe_col(row, "Census 2011 code"), safe_col(row, "LGD village code")
        matches = []
        if census and census in sparql_index["by_census"]:
            matches.append((sparql_index["by_census"][census]["qid"], f"Exact Census 2011 Code ({census})"))
        elif lgd and lgd in sparql_index["by_lgd"]:
            matches.append((sparql_index["by_lgd"][lgd]["qid"], f"Exact LGD Code ({lgd})"))
        else:
            for area in [subdist, dist]:
                for item in sparql_index["by_district"].get(normalize_name(area), []):
                    if any(check_name_match(village, n) in ("exact", "variant") for n in item["names"]):
                        matches.append((item["qid"], f"SPARQL Area Match ({area})"))
                if matches:
                    break

        existing_q = extract_qid(safe_col(row, "NEW WIKIDATA ID") or safe_col(row, "Wikidata ID") or safe_col(row, "Data Commons ID"))
        if matches:
            row_candidates[idx] = matches
            for q, _ in matches:
                qids_needed.add(q)
        elif not existing_q:
            unmatched_tasks.append((idx, village, subdist, dist, state))
        else:
            row_candidates[idx] = []

    # Step 3: Parallel Multi-Threaded Wikipedia Search with Live Progress Bar!
    total_tasks = len(unmatched_tasks)
    if total_tasks > 0:
        completed = 0
        with ThreadPoolExecutor(max_workers=8) as executor:
            future_map = {
                executor.submit(fast_hunt_single_row, v, sd, d, st): idx
                for idx, v, sd, d, st in unmatched_tasks
            }
            for future in as_completed(future_map):
                idx = future_map[future]
                completed += 1
                pct = 0.30 + (0.45 * (completed / total_tasks))
                progress(pct, desc=f"Step 3/5: Searching Wikipedias ({completed}/{total_tasks} unmatched rows)...")
                try:
                    hits = future.result()
                    row_candidates[idx] = hits
                    for q, _ in hits:
                        qids_needed.add(q)
                except Exception:
                    row_candidates[idx] = []

    progress(0.80, desc=f"Step 4/5: Verifying {len(qids_needed)} entities on Wikidata & Data Commons...")
    all_q_list = sorted(list(qids_needed))
    parent_ids = set()
    for i in range(0, len(all_q_list), 50):
        resp = safe_request_json(WD_API, params={"action": "wbgetentities", "ids": "|".join(all_q_list[i:i+50]), "props": "labels|aliases|descriptions|sitelinks|claims", "format": "json"}, timeout=20)
        for qid, ent in resp.get("entities", {}).items():
            if "missing" in ent:
                continue
            sparql_index["entities"].setdefault(qid, {"qid": qid, "label": "", "has_wd_label": False, "census": "", "lgd": "", "names": set(), "wiki_titles": set(), "wikis": set(), "parents": set(), "desc": ""})
            w = sparql_index["entities"][qid]
            w.setdefault("wiki_titles", set()); w.setdefault("wikis", set()); w.setdefault("names", set()); w.setdefault("parents", set())
            labels = ent.get("labels", {})
            if labels:
                w["has_wd_label"] = True
                w["label"] = labels.get("en", {}).get("value") or next(iter(labels.values())).get("value", "")
                for lv in labels.values():
                    w["names"].add(lv["value"])
            else:
                w["has_wd_label"] = False; w["label"] = ""
            for sk, sv in ent.get("sitelinks", {}).items():
                if sk.endswith("wiki"):
                    w["wikis"].add(sk); w["wiki_titles"].add(sv["title"]); w["names"].add(sv["title"])
            for stmt in ent.get("claims", {}).get("P131", []):
                val = stmt.get("mainsnak", {}).get("datavalue", {}).get("value", {})
                if isinstance(val, dict) and "id" in val:
                    parent_ids.add(val["id"]); w.setdefault("_p131_qids", set()).add(val["id"])

    if parent_ids:
        p_list = sorted(list(parent_ids))
        p_labels = {}
        for i in range(0, len(p_list), 50):
            p_resp = safe_request_json(WD_API, params={"action": "wbgetentities", "ids": "|".join(p_list[i:i+50]), "props": "labels", "languages": "en|hi|new", "format": "json"}, timeout=15)
            for pq, pe in p_resp.get("entities", {}).items():
                p_labels[pq] = [v["value"] for v in pe.get("labels", {}).values()]
        for qid in all_q_list:
            w = sparql_index["entities"].get(qid, {})
            for pq in w.get("_p131_qids", []):
                w["parents"].update(p_labels.get(pq, []))

    dc_live.update(fetch_dc_bulk(all_q_list))
    coords_map = fetch_coordinates_bulk(all_q_list)

    progress(0.95, desc="Step 5/5: Building KPI Scorecard, GPS Map & Excel Reports...")
    result_df = run_full_dataframe_audit(up_df)
    healed_df = create_auto_repaired_df(result_df)

    audited_path = "AUDITED_REPORT.xlsx"
    healed_path = "AUTO_REPAIRED_SHEET.xlsx"
    result_df.to_excel(audited_path, index=False)
    healed_df.to_excel(healed_path, index=False)

    kpi_html, donut_fig, map_fig = build_audit_visuals(result_df, coords_map)
    preview_cols = [c for c in ["Village", "District", "Data Commons ID", "Wikidata ID", "Auto_Wikidata_ID", "Auto_Entity_Name", "Audit Comment"] if c in result_df.columns]
    progress(1.0, desc="Audit Complete!")
    return kpi_html, donut_fig, map_fig, audited_path, healed_path, result_df[preview_cols], result_df[preview_cols]

print("Fast Parallel Pipeline with Live Progress Bar loaded!")

import io
import csv

STANDARD_SHEET_COLS = [
    "State", "District", "Sub-district", "Village", "LGD village code", "Census 2011 code",
    "In Data Commons?", "Matched by", "Data Commons ID", "NEW DATA COMMONS ID",
    "Data Commons name", "Name check", "Wikidata ID", "NEW WIKIDATA ID",
    "Wikidata found by", "Wikidata name", "Comment"
]

def save_pasted_data_to_excel(raw_text: str, default_state: str = "Uttarakhand") -> str:
    """Converts pasted tab- or comma-separated rows from Excel/Sheets into a clean .xlsx file."""
    lines = [line for line in str(raw_text).strip().splitlines() if line.strip()]
    if not lines:
        return ""

    delimiter = "\t" if "\t" in lines[0] else ","
    reader = csv.reader(lines, delimiter=delimiter)
    rows = [[cell.strip() for cell in r] for r in reader if any(c.strip() for c in r)]
    if not rows:
        return ""

    # Detect if first row is already a header row
    first_row_lower = [c.lower() for c in rows[0]]
    has_header = any(k in first_row_lower for k in ["village", "district", "sub-district", "wikidata id"])

    if has_header:
        headers = rows[0]
        data_rows = rows[1:]
        max_len = max(len(headers), max((len(r) for r in data_rows), default=0))
        headers = headers + [f"Extra_{i}" for i in range(len(headers), max_len)]
        padded = [r + [""] * (max_len - len(r)) for r in data_rows]
        parsed_df = pd.DataFrame(padded, columns=headers)
    else:
        num_cols = max(len(r) for r in rows)
        padded = [r + [""] * (num_cols - len(r)) for r in rows]
        if num_cols == 3:
            parsed_df = pd.DataFrame(padded, columns=["District", "Sub-district", "Village"])
            parsed_df.insert(0, "State", default_state.strip() or "Uttarakhand")
        elif num_cols == 4:
            parsed_df = pd.DataFrame(padded, columns=["State", "District", "Sub-district", "Village"])
        elif num_cols == 2:
            parsed_df = pd.DataFrame(padded, columns=["District", "Village"])
            parsed_df.insert(0, "State", default_state.strip() or "Uttarakhand")
        elif num_cols == 1:
            parsed_df = pd.DataFrame(padded, columns=["Village"])
            parsed_df.insert(0, "State", default_state.strip() or "Uttarakhand")
        else:
            cols = STANDARD_SHEET_COLS[:num_cols] + [f"Extra_{i}" for i in range(len(STANDARD_SHEET_COLS), num_cols)]
            parsed_df = pd.DataFrame(padded, columns=cols)

    # Ensure core columns exist
    for req in ["State", "District", "Sub-district", "Village", "Wikidata ID", "Data Commons ID", "Comment"]:
        if req not in parsed_df.columns:
            parsed_df[req] = ""

    out_path = "PASTED_BATCH_INPUT.xlsx"
    parsed_df.to_excel(out_path, index=False)
    return out_path

def run_any_batch_source(file_obj, use_demo=False, pasted_text="", default_state="Uttarakhand", progress=gr.Progress()):
    if pasted_text and str(pasted_text).strip():
        pasted_path = save_pasted_data_to_excel(pasted_text, default_state)
        if not pasted_path:
            return "Could not parse pasted text. Check formatting.", None, None, None, None, pd.DataFrame(), pd.DataFrame()
        return process_batch_pipeline(pasted_path, use_demo=False, progress=progress)
    return process_batch_pipeline(file_obj, use_demo=use_demo, progress=progress)

print("Smart Paste-to-Excel & Batch Router loaded!")

import os
import json
import hashlib
import requests
import pandas as pd
import gradio as gr
from datetime import datetime, timezone, timedelta

USERS_DB_FILE = "kg_users.json"
ACCESS_LOG_FILE = "access_logs.csv"
ADMIN_EMAIL = "admin@kg-audit.io"

# Optional: Paste a Discord or Slack Webhook URL here for instant alerts
WEBHOOK_URL = ""

def get_eat_timestamp():
    eat = timezone(timedelta(hours=3))
    return datetime.now(eat).strftime("%Y-%m-%d %H:%M:%S EAT")

def log_access_event(event_type, name, email):
    ts = get_eat_timestamp()
    row = pd.DataFrame([{"Timestamp": ts, "Event": event_type, "Name": name, "Email": email}])
    header = not os.path.exists(ACCESS_LOG_FILE)
    row.to_csv(ACCESS_LOG_FILE, mode="a", header=header, index=False)
    print(f"[{ts}] {event_type}: {name} ({email})")

    if WEBHOOK_URL:
        try:
            msg = f"KG Command Center Alert | {event_type}\n• User: {name} ({email})\n• Time: {ts}"
            requests.post(WEBHOOK_URL, json={"content": msg, "text": msg}, timeout=5)
        except Exception:
            pass

def get_access_logs_df():
    if os.path.exists(ACCESS_LOG_FILE):
        return pd.read_csv(ACCESS_LOG_FILE).iloc[::-1]
    return pd.DataFrame(columns=["Timestamp", "Event", "Name", "Email"])

def download_logs_file():
    if not os.path.exists(ACCESS_LOG_FILE):
        get_access_logs_df().to_csv(ACCESS_LOG_FILE, index=False)
    return ACCESS_LOG_FILE

def load_users():
    if os.path.exists(USERS_DB_FILE):
        with open(USERS_DB_FILE, "r") as f:
            return json.load(f)
    default_users = {
        ADMIN_EMAIL: {
            "name": "Emmanuel Mutinda",
            "password": hashlib.sha256("Audit2026!".encode()).hexdigest()
        }
    }
    with open(USERS_DB_FILE, "w") as f:
        json.dump(default_users, f)
    return default_users

def save_users(users):
    with open(USERS_DB_FILE, "w") as f:
        json.dump(users, f, indent=2)

def hash_pw(pw):
    return hashlib.sha256(str(pw).strip().encode()).hexdigest()

def handle_login(email, password):
    email = str(email).strip().lower()
    users = load_users()
    if email in users and users[email]["password"] == hash_pw(password):
        user_name = users[email]["name"]
        log_access_event("LOGIN", user_name, email)
        is_admin = (email == ADMIN_EMAIL)
        banner = f"<div style='text-align:right; color:#34d399; font-weight:700; font-size:13px;'>● Signed in as {user_name} ({email})</div>"
        return "", banner, gr.update(visible=False), gr.update(visible=True), gr.update(visible=is_admin), get_access_logs_df()
    return "<div style='color:#f87171; font-weight:700;'>Invalid email or password. Please try again or Sign Up.</div>", "", gr.update(visible=True), gr.update(visible=False), gr.update(visible=False), pd.DataFrame()

def handle_signup(full_name, email, password, confirm_pw):
    full_name = str(full_name).strip()
    email = str(email).strip().lower()
    if not full_name or not email or "@" not in email:
        return "<div style='color:#f87171; font-weight:700;'>Enter a valid full name and email address.</div>", "", gr.update(visible=True), gr.update(visible=False), gr.update(visible=False), pd.DataFrame()
    if len(str(password).strip()) < 6:
        return "<div style='color:#f87171; font-weight:700;'>Password must be at least 6 characters.</div>", "", gr.update(visible=True), gr.update(visible=False), gr.update(visible=False), pd.DataFrame()
    if password != confirm_pw:
        return "<div style='color:#f87171; font-weight:700;'>Passwords do not match.</div>", "", gr.update(visible=True), gr.update(visible=False), gr.update(visible=False), pd.DataFrame()

    users = load_users()
    if email in users:
        return "<div style='color:#fbbf24; font-weight:700;'>Account already exists. Switch to the Sign In tab.</div>", "", gr.update(visible=True), gr.update(visible=False), gr.update(visible=False), pd.DataFrame()

    users[email] = {"name": full_name, "password": hash_pw(password)}
    save_users(users)
    log_access_event("SIGN_UP", full_name, email)
    banner = f"<div style='text-align:right; color:#34d399; font-weight:700; font-size:13px;'>● Account Created • Signed in as {full_name} ({email})</div>"
    return "", banner, gr.update(visible=False), gr.update(visible=True), gr.update(visible=False), pd.DataFrame()

def handle_guest_login():
    log_access_event("GUEST_PASS", "Recruiter / Visitor", "guest@preview")
    banner = "<div style='text-align:right; color:#22d3ee; font-weight:700; font-size:13px;'>● Recruiter / Guest Preview Session Active</div>"
    return "", banner, gr.update(visible=False), gr.update(visible=True), gr.update(visible=False), pd.DataFrame()

def handle_logout():
    return "", "", gr.update(visible=True), gr.update(visible=False), gr.update(visible=False), pd.DataFrame()

print("Cell 5D-1 (Auth & Access Logging) loaded!")

with gr.Blocks() as demo:
    gr.HTML(hero_banner_html)
    stored_table = gr.State(pd.DataFrame())

    # --- SECTION 1: SIGNUP & LOGIN GATE ---
    with gr.Column(visible=True) as auth_gate:
        with gr.Row():
            with gr.Column(scale=1):
                pass
            with gr.Column(scale=2):
                gr.Markdown("### Authenticate to Access the Knowledge Graph Command Center")
                auth_msg = gr.HTML()
                with gr.Tabs():
                    with gr.Tab("Sign In"):
                        login_email = gr.Textbox(label="Work Email", placeholder="you@company.com")
                        login_pw = gr.Textbox(label="Password", type="password", placeholder="••••••••")
                        with gr.Row():
                            login_btn = gr.Button("Sign In", variant="primary")
                            guest_btn = gr.Button("1-Click Recruiter Guest Pass", variant="secondary")

                    with gr.Tab("Create Account (Sign Up)"):
                        reg_name = gr.Textbox(label="Full Name", placeholder="Jane Doe")
                        reg_email = gr.Textbox(label="Work Email", placeholder="jane@company.com")
                        reg_pw = gr.Textbox(label="Password (min 6 chars)", type="password", placeholder="••••••••")
                        reg_confirm = gr.Textbox(label="Confirm Password", type="password", placeholder="••••••••")
                        signup_btn = gr.Button("Create Account & Enter", variant="primary")
            with gr.Column(scale=1):
                pass

    # --- SECTION 2: PROTECTED COMMAND CENTER ---
    with gr.Column(visible=False) as main_app:
        with gr.Row():
            user_status_html = gr.HTML()
            logout_btn = gr.Button("Log Out", size="sm")

        with gr.Tabs():
            with gr.Tab("Batch Spreadsheet Auditor & Geospatial Map"):
                with gr.Row():
                    with gr.Column(scale=1):
                        with gr.Tabs():
                            with gr.Tab("Paste Copied Rows"):
                                paste_state_in = gr.Textbox(value="Uttarakhand", label="Default State (when pasting 3 columns)")
                                paste_box = gr.Textbox(
                                    lines=6,
                                    label="Paste Rows from Excel / Google Sheets",
                                    placeholder="Chamoli\tKarnaprayag\tPurna\nChamoli\tKarnaprayag\tMatiyala\nChamoli\tKarnaprayag\tBagoli"
                                )
                                paste_btn = gr.Button("Audit Pasted Data", variant="primary")

                            with gr.Tab("Upload File"):
                                file_in = gr.File(label="Upload Spreadsheet (.xlsx / .xls / .csv)", file_types=[".xlsx", ".xls", ".csv"])
                                run_btn = gr.Button("Run File Audit", variant="primary")
                                demo_btn = gr.Button("Load Built-In Trap Demo Batch", variant="secondary")

                        audited_dl = gr.File(label="1. Download Audited Report (.xlsx)")
                        healed_dl = gr.File(label="2. Download Auto-Repaired Sheet (.xlsx)")

                    with gr.Column(scale=2):
                        kpi_out = gr.HTML()
                        with gr.Row():
                            donut_out = gr.Plot()
                            map_out = gr.Plot()
                        filter_radio = gr.Radio(
                            choices=["All Rows", "Needs Review", "Newly Discovered", "Passed"],
                            value="All Rows", label="Filter Audit Results"
                        )
                        table_out = gr.Dataframe(label="Live Audit Results")

                paste_btn.click(
                    fn=lambda txt, st: run_any_batch_source(None, use_demo=False, pasted_text=txt, default_state=st),
                    inputs=[paste_box, paste_state_in],
                    outputs=[kpi_out, donut_out, map_out, audited_dl, healed_dl, stored_table, table_out]
                )
                run_btn.click(
                    fn=lambda f: run_any_batch_source(f, use_demo=False),
                    inputs=[file_in],
                    outputs=[kpi_out, donut_out, map_out, audited_dl, healed_dl, stored_table, table_out]
                )
                demo_btn.click(
                    fn=lambda: run_any_batch_source(None, use_demo=True),
                    inputs=[],
                    outputs=[kpi_out, donut_out, map_out, audited_dl, healed_dl, stored_table, table_out]
                )
                filter_radio.change(fn=filter_audit_table, inputs=[stored_table, filter_radio], outputs=[table_out])

            with gr.Tab("Single Entity & Edge-Case Trap Inspector"):
                with gr.Row():
                    with gr.Column(scale=1):
                        s_in = gr.Textbox(value="Uttarakhand", label="State")
                        d_in = gr.Textbox(value="Haridwar", label="District")
                        sd_in = gr.Textbox(value="Narsan", label="Sub-district")
                        v_in = gr.Textbox(value="Khempur", label="Village Name")
                        wd_in = gr.Textbox(value="Q15844925", label="Wikidata ID (Leave blank to auto-discover)")
                        dc_in = gr.Textbox(value="wikidataId/Q15844925", label="Data Commons ID")
                        single_btn = gr.Button("Audit / Discover Entity", variant="primary")
                    with gr.Column(scale=1):
                        card_out = gr.HTML(label="Entity Verification Card")
                        gr.Examples(
                            examples=[
                                ["Uttarakhand", "Haridwar", "Narsan", "Khempur", "Q15844925", "wikidataId/Q15844925"],
                                ["Uttarakhand", "Dehradun", "Vikas Nagar", "Kunja", "", ""],
                                ["Uttarakhand", "Haridwar", "Narsan", "Maohanpur Mohammadpur (Ct)", "Q786780", "wikidataId/Q786780"],
                            ],
                            inputs=[s_in, d_in, sd_in, v_in, wd_in, dc_in],
                            label="1-Click Edge-Case Trap Presets"
                        )
                single_btn.click(fn=single_entity_rich_card, inputs=[s_in, d_in, sd_in, v_in, wd_in, dc_in], outputs=[card_out])

            with gr.Tab("Admin Access Logs", visible=False) as admin_tab:
                gr.Markdown("### Live Visitor & Recruiter Sign-In Activity (EAT)")
                with gr.Row():
                    refresh_logs_btn = gr.Button("Refresh Activity Logs", variant="primary")
                    export_logs_btn = gr.Button("Export CSV Log", variant="secondary")
                logs_dl_file = gr.File(label="Download access_logs.csv")
                logs_table = gr.Dataframe(value=get_access_logs_df, label="Sign-In & Signup History")
                refresh_logs_btn.click(fn=get_access_logs_df, inputs=[], outputs=[logs_table])
                export_logs_btn.click(fn=download_logs_file, inputs=[], outputs=[logs_dl_file])

    login_btn.click(fn=handle_login, inputs=[login_email, login_pw], outputs=[auth_msg, user_status_html, auth_gate, main_app, admin_tab, logs_table])
    signup_btn.click(fn=handle_signup, inputs=[reg_name, reg_email, reg_pw, reg_confirm], outputs=[auth_msg, user_status_html, auth_gate, main_app, admin_tab, logs_table])
    guest_btn.click(fn=handle_guest_login, inputs=[], outputs=[auth_msg, user_status_html, auth_gate, main_app, admin_tab, logs_table])
    logout_btn.click(fn=handle_logout, inputs=[], outputs=[auth_msg, user_status_html, auth_gate, main_app, admin_tab, logs_table])

demo.launch(server_name="0.0.0.0", server_port=int(os.environ.get("PORT", 10000)), theme=custom_kg_theme, head=award_winning_head)
