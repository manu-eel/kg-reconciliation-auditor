import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import pytest
from kgaudit.audit import Auditor
from kgaudit.httpclient import HttpClient, LookupFailed
from kgaudit.models import RowInput, Status
from kgaudit.textutil import name_similarity, contains_phrase, to_latin, extract_qid, names_equal
from kgaudit import io_utils, report


# ---------- text matching ----------
def test_no_substring_false_positives():
    assert name_similarity("Una", "Kunal")[1] == "mismatch"
    assert not contains_phrase("village in Kunal district", "Una")
    assert contains_phrase("village in Una district, Himachal Pradesh", "Una")

def test_variants_match():
    assert name_similarity("Khempur", "Khemapur")[1] in ("phonetic", "fuzzy")
    assert name_similarity("Maohanpur Mohammadpur (Ct)", "Mohanpur Mohammadpur")[0] > 0.7
    assert names_equal("Haridwar", "Haridwar district")

def test_devanagari_to_latin():
    assert name_similarity("Khempur", "खेमपुर")[1] in ("exact", "phonetic", "fuzzy")
    assert to_latin("पूर्णा").startswith("purn")

def test_extract_qid():
    assert extract_qid("wikidataId/q123") == "Q123"


# ---------- fake network ----------
class FakeHttp:
    """Serves canned Wikidata/DC responses. `fail` makes every call raise LookupFailed."""
    def __init__(self, entities, search=None, dc=None, fail=False):
        self.entities, self.search_map, self.dc, self.fail = entities, search or {}, dc or {}, fail
        self.calls = 0
    def _boom(self):
        self.calls += 1
        if self.fail: raise LookupFailed("simulated outage")
    def get_json(self, url, params=None, **kw):
        self._boom()
        a = params.get("action")
        if a == "wbgetentities":
            ids = params["ids"].split("|")
            return {"entities": {q: self.entities.get(q, {"id": q, "missing": ""}) for q in ids}}
        if params.get("list") == "search":
            return {"query": {"search": [{"title": q} for q in self.search_map.get(params["srsearch"], self.search_map.get("*", []))]}}
        if a == "wbsearchentities":
            return {"search": []}
        if params.get("generator") == "search":
            return {"query": {"pages": {}}}
        raise AssertionError(params)
    def post_json(self, url, body, **kw):
        self._boom()
        return {d: ([{"value": self.dc[d]}] if d in self.dc else []) for d in body["dcids"]}

def ent(qid, label, p131=(), p31=("Q532",), desc="", census=""):
    claims = {"P31": [{"mainsnak": {"datavalue": {"value": {"id": x}}}} for x in p31],
              "P131": [{"mainsnak": {"datavalue": {"value": {"id": x}}}} for x in p131]}
    if census: claims["P5578"] = [{"mainsnak": {"datavalue": {"value": census}}}]
    e = {"id": qid, "labels": {"en": {"value": label}} if label else {}, "claims": claims,
         "descriptions": {"en": {"value": desc}} if desc else {}, "sitelinks": {}, "aliases": {}}
    return e

WORLD = {
    "Q1": ent("Q1", "Uttarakhand", p31=("Q12443800",)),
    "Q2": ent("Q2", "Haridwar district", p131=("Q1",), p31=("Q1149652",)),
    "Q3": ent("Q3", "Narsan", p131=("Q2",), p31=()),
    "Q10": ent("Q10", "Khempur", p131=("Q3",), census="56595"),
    "Q11": ent("Q11", "Khempur", p131=("Q20",)),            # same name, other state
    "Q20": ent("Q20", "Bihar", p31=("Q12443800",)),
    "Q12": ent("Q12", "Khempur Primary School", p131=("Q3",), p31=("Q3914",)),
}
def aud(**kw): return Auditor(FakeHttp(WORLD, **kw))
def row(**kw):
    base = dict(idx=0, state="Uttarakhand", district="Haridwar", subdistrict="Narsan", village="Khempur")
    base.update(kw); return RowInput(**base)


def test_verify_pass():
    a = Auditor(FakeHttp(WORLD, dc={"wikidataId/Q10": "Khempur"}))
    r = a.audit_row(row(wd_raw="Q10", dc_raw="wikidataId/Q10"))
    assert r.status == Status.PASS, r.comment

def test_wrong_state_is_caught_not_passed():
    a = Auditor(FakeHttp(WORLD, dc={"wikidataId/Q11": "Khempur"}))
    r = a.audit_row(row(wd_raw="Q11", dc_raw="wikidataId/Q11"))
    assert r.status == Status.REVIEW and "WRONG LOCATION" in r.comment

def test_school_not_accepted_as_discovery():
    a = Auditor(FakeHttp(WORLD, search={"*": ["Q12"]}))
    r = a.audit_row(row())
    assert r.status == Status.NOT_FOUND

def test_discovery_picks_right_state():
    a = Auditor(FakeHttp(WORLD, search={"*": ["Q11", "Q10"]}, dc={"wikidataId/Q10": "Khempur"}))
    r = a.audit_row(row())
    assert r.status == Status.DISCOVERED and r.suggested_qid == "Q10"

def test_outage_is_failed_not_not_found():
    r = Auditor(FakeHttp(WORLD, fail=True)).audit_row(row())
    assert r.status == Status.FAILED and "LOOKUP FAILED" in r.comment
    r2 = Auditor(FakeHttp(WORLD, fail=True)).audit_row(row(wd_raw="Q10"))
    assert r2.status == Status.FAILED

def test_dc_outage_alone_is_failed_not_missing_node():
    class H(FakeHttp):
        def post_json(self, *a, **k): raise LookupFailed("dc down")
    r = Auditor(H(WORLD)).audit_row(row(wd_raw="Q10", dc_raw="wikidataId/Q10"))
    assert r.status == Status.FAILED and "Not a node" not in r.comment

def test_invalid_and_missing_village():
    r = aud().audit_row(row(wd_raw="Q999"))
    assert r.status == Status.REVIEW and "Invalid WD ID" in r.comment
    assert aud().audit_row(row(village="")).status == Status.FAILED


# ---------- http client ----------
def test_http_retries_then_raises(monkeypatch):
    import requests
    c = HttpClient(user_agent="t", sleep=lambda s: None)
    n = {"c": 0}
    def boom(*a, **k): n["c"] += 1; raise requests.Timeout()
    monkeypatch.setattr(c.session, "get", boom)
    with pytest.raises(LookupFailed):
        c.get_json("https://example.org/w/api.php", {"a": 1}, retries=3)
    assert n["c"] == 3

def test_http_non_json_is_failure(monkeypatch):
    c = HttpClient(user_agent="t", sleep=lambda s: None)
    class R:
        status_code = 200; headers = {}
        def json(self): raise ValueError()
    monkeypatch.setattr(c.session, "get", lambda *a, **k: R())
    with pytest.raises(LookupFailed):
        c.get_json("https://example.org/x", retries=2)


# ---------- io + report ----------
def test_input_validation(tmp_path):
    import pandas as pd
    with pytest.raises(io_utils.InputError):
        io_utils.to_rows(pd.DataFrame({"Name": ["x"]}))
    p = tmp_path / "w.csv"; p.write_bytes("Village,District\nKhemp\xfcr,Haridwar\n".encode("cp1252"))
    assert io_utils.read_table(str(p)).iloc[0]["Village"].startswith("Khemp")
    df = io_utils.parse_pasted("Chamoli\tKarnaprayag\tPurna", "Uttarakhand")
    assert list(df.columns) == ["State", "District", "Sub-district", "Village"]

def test_report_export_is_formula_safe(tmp_path):
    import pandas as pd, openpyxl
    from kgaudit.models import AuditResult
    src = pd.DataFrame({"Village": ["=cmd()"], "District": ["x"]})
    t = report.build_table(src, [AuditResult(0, Status.PASS, "PASS", 0.9, "Q10")])
    report.export_xlsx(t, str(tmp_path / "o.xlsx"))
    cell = openpyxl.load_workbook(tmp_path / "o.xlsx")["Audit"]["A2"]
    assert cell.data_type == "s"
    assert "1/1" in report.kpi_html(t)

def test_iter_audit_streams_all_rows():
    a = Auditor(FakeHttp(WORLD, dc={"wikidataId/Q10": "Khempur"}))
    rows = [row(idx=i, wd_raw="Q10", dc_raw="wikidataId/Q10") for i in range(5)]
    assert sorted(r.idx for r in a.iter_audit(rows)) == list(range(5))
