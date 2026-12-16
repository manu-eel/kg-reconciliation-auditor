"""Results table, KPIs, charts and styled Excel export."""
from __future__ import annotations

import html
import os
import tempfile

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .models import AuditResult, Status

FILL = {Status.PASS: "C6F6D5", Status.REVIEW: "FED7D7", Status.DISCOVERED: "FEEBC8",
        Status.NOT_FOUND: "E2E8F0", Status.FAILED: "FAF089"}
COLORS = {"PASS": "#34d399", "REVIEW": "#f87171", "DISCOVERED": "#fbbf24", "NOT FOUND": "#94a3b8", "LOOKUP FAILED": "#facc15"}
WD = "https://www.wikidata.org/wiki/"


def build_table(src: pd.DataFrame, results: list[AuditResult]) -> pd.DataFrame:
    by = {r.idx: r for r in results}
    out = src.copy()
    rs = [by.get(i) for i in out.index]
    out["Status"] = [r.status.value if r else "PENDING" for r in rs]
    out["Confidence"] = [f"{int(r.confidence * 100)}%" if r and r.confidence else "" for r in rs]
    out["Audit Comment"] = [r.comment if r else "" for r in rs]
    out["Auto_Wikidata_ID"] = [r.suggested_qid if r else "" for r in rs]
    out["Auto_DataCommons_ID"] = [r.suggested_dc if r else "" for r in rs]
    out["Auto_Entity_Name"] = [r.suggested_name if r else "" for r in rs]
    out["Wikipedias"] = [", ".join(r.wikis[:8]) if r else "" for r in rs]
    out["Wikidata link"] = [WD + (r.qid or r.suggested_qid) if r and (r.qid or r.suggested_qid) else "" for r in rs]
    return out


def preview(df: pd.DataFrame) -> pd.DataFrame:
    cols = [c for c in ["Village", "District", "Status", "Confidence", "Wikidata ID", "Auto_Wikidata_ID", "Audit Comment"] if c in df.columns]
    return df[cols]


def heal(df: pd.DataFrame) -> pd.DataFrame:
    """Fill blank IDs only for high-confidence DISCOVERED rows; everything else is left untouched."""
    h = df.copy()
    h["Auto-filled"] = ""
    for i, r in h.iterrows():
        conf = int(str(r["Confidence"]).rstrip("%") or 0)
        if r["Status"] == Status.DISCOVERED.value and conf >= 85 and not str(r.get("Wikidata ID", "")).strip():
            h.at[i, "Wikidata ID"] = r["Auto_Wikidata_ID"]
            h.at[i, "Data Commons ID"] = r["Auto_DataCommons_ID"]
            h.at[i, "Wikidata name"] = r["Auto_Entity_Name"]
            h.at[i, "Auto-filled"] = f"yes ({conf}%)"
    return h


def kpi_html(df: pd.DataFrame) -> str:
    n = len(df)
    c = df["Status"].value_counts()
    done = n - c.get("PENDING", 0)
    failed = c.get("LOOKUP FAILED", 0)
    good = c.get("PASS", 0) + c.get("NOT FOUND", 0)
    acc = f"{round(100 * good / max(done - failed, 1), 1)}%" if done - failed else "-"
    cards = [("TOTAL", f"{done}/{n}", "#38bdf8"), ("VERIFIED", acc, "#34d399"), ("DISCOVERED", c.get("DISCOVERED", 0), "#fbbf24"),
             ("NEEDS REVIEW", c.get("REVIEW", 0), "#f87171"), ("LOOKUP FAILED", failed, "#facc15")]
    body = "".join(
        f'<div style="border:1px solid {col}66;border-radius:12px;padding:14px;text-align:center;background:rgba(15,23,42,.75)">'
        f'<div style="font-size:11px;letter-spacing:1px;color:#cbd5e1;font-weight:700">{html.escape(t)}</div>'
        f'<div style="font-size:28px;font-weight:800;color:{col}">{html.escape(str(v))}</div></div>' for t, v, col in cards)
    return f'<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:12px">{body}</div>'


def donut(df: pd.DataFrame):
    counts = df["Status"].value_counts()
    fig = px.pie(names=counts.index, values=counts.values, hole=0.55, title="Audit status",
                 color=counts.index, color_discrete_map=COLORS)
    fig.update_layout(template="plotly_dark", height=320, margin=dict(t=45, b=10, l=10, r=10))
    return fig


def map_fig(df: pd.DataFrame, results: list[AuditResult]):
    by = {r.idx: r for r in results}
    pts = []
    for i, row in df.iterrows():
        r = by.get(i)
        if r and r.coords:
            pts.append({"Village": row.get("Village", ""), "Status": r.status.value, "QID": r.qid or r.suggested_qid,
                        "lat": r.coords[0], "lon": r.coords[1]})
    if not pts:
        fig = go.Figure()
        fig.update_layout(template="plotly_dark", height=320, title="No coordinates (P625) available yet")
        return fig
    m = pd.DataFrame(pts)
    # flag points far from the batch median: likely wrong matches
    med_lat, med_lon = m["lat"].median(), m["lon"].median()
    far = ((m["lat"] - med_lat).abs() > 3) | ((m["lon"] - med_lon).abs() > 3)
    m.loc[far, "Status"] = m.loc[far, "Status"] + " (far from batch)"
    fig = px.scatter_map(m, lat="lat", lon="lon", color="Status", hover_name="Village", hover_data=["QID"],
                         color_discrete_map=COLORS, zoom=6, height=320, title="Wikidata coordinates (P625)")
    fig.update_layout(map_style="carto-darkmatter", margin=dict(t=45, b=10, l=10, r=10), template="plotly_dark")
    return fig


def _cell(ws, row, col, value, **kw):
    c = ws.cell(row=row, column=col, value=value)
    if isinstance(value, str) and value[:1] in "=+-@":
        c.data_type = "s"           # never let spreadsheet text become a formula
    return c


def export_xlsx(df: pd.DataFrame, path: str):
    wb = Workbook()
    ws = wb.active
    ws.title = "Audit"
    cols = list(df.columns)
    for j, name in enumerate(cols, 1):
        c = _cell(ws, 1, j, name)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1E3A5F")
    for i, (_, r) in enumerate(df.iterrows(), 2):
        status = next((s for s in Status if s.value == r.get("Status")), None)
        for j, name in enumerate(cols, 1):
            v = r[name]
            c = _cell(ws, i, j, "" if pd.isna(v) else str(v))
            if name == "Status" and status:
                c.fill = PatternFill("solid", fgColor=FILL[status])
            if name == "Wikidata link" and str(v).startswith("https://"):
                c.hyperlink = str(v)
                c.font = Font(color="0563C1", underline="single")
    for j, name in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(j)].width = 60 if name == "Audit Comment" else min(max(len(name) + 4, 14), 28)
        if name == "Audit Comment":
            for row in ws.iter_rows(min_row=2, min_col=j, max_col=j):
                row[0].alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    s = wb.create_sheet("Summary")
    s.append(["Status", "Rows"])
    for k, v in df["Status"].value_counts().items():
        s.append([k, int(v)])
    s["A1"].font = s["B1"].font = Font(bold=True)
    wb.save(path)


def write_exports(table: pd.DataFrame) -> tuple[str, str]:
    d = tempfile.mkdtemp(prefix="kgaudit_")       # unique per run: users can never overwrite each other
    a, h = os.path.join(d, "AUDITED_REPORT.xlsx"), os.path.join(d, "AUTO_REPAIRED_SHEET.xlsx")
    export_xlsx(table, a)
    export_xlsx(heal(table), h)
    return a, h


def template_file() -> str:
    d = tempfile.mkdtemp(prefix="kgtemplate_")
    p = os.path.join(d, "audit_template.xlsx")
    pd.DataFrame(columns=["State", "District", "Sub-district", "Village", "LGD village code", "Census 2011 code",
                          "Data Commons ID", "Wikidata ID", "Wikidata name", "Comment"]).to_excel(p, index=False)
    return p
