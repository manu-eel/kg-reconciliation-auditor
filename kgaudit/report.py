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


PREVIEW_COLS = ["Village", "District", "Status", "Confidence", "Wikidata ID", "Auto_Wikidata_ID", "Audit Comment"]
PREVIEW_WIDTHS = ["14%", "12%", "11%", "12%", "11%", "13%", "27%"]


def preview(df: pd.DataFrame) -> pd.DataFrame:
    """Always the same 7 columns, so the table layout (and column widths) never jumps around."""
    return df.reindex(columns=PREVIEW_COLS).fillna("")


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


def kpi_html(df: pd.DataFrame | None = None) -> str:
    if df is None or df.empty:
        n = done = failed = 0
        c = pd.Series(dtype=int)
    else:
        n = len(df)
        c = df["Status"].value_counts()
        done = n - int(c.get("PENDING", 0))
        failed = int(c.get("LOOKUP FAILED", 0))
    good = int(c.get("PASS", 0)) + int(c.get("NOT FOUND", 0))
    acc = f"{round(100 * good / max(done - failed, 1))}%" if done - failed > 0 else "-"
    cards = [("ROWS AUDITED", f"{done}/{n}" if n else "-", "#38bdf8", "of this run"),
             ("VERIFIED", acc, "#34d399", "pass or confirmed absent"),
             ("DISCOVERED", int(c.get("DISCOVERED", 0)) if n else "-", "#fbbf24", "IDs found for blank rows"),
             ("NEEDS REVIEW", int(c.get("REVIEW", 0)) if n else "-", "#f87171", "conflicting evidence"),
             ("LOOKUP FAILED", failed if n else "-", "#facc15", "retry these rows")]
    body = "".join(
        f'<div class="kg-kpi" style="--c:{col}"><div class="t">{html.escape(t)}</div>'
        f'<div class="v">{html.escape(str(v))}</div><div class="s">{html.escape(sub)}</div></div>'
        for t, v, col, sub in cards)
    return f'<div class="kg-kpis">{body}</div>'


STATUS_STYLE = {"PASS": "rgba(52,211,153,.18);color:#6ee7b7", "REVIEW": "rgba(248,113,113,.20);color:#fca5a5",
                "DISCOVERED": "rgba(251,191,36,.18);color:#fcd34d", "NOT FOUND": "rgba(148,163,184,.20);color:#cbd5e1",
                "LOOKUP FAILED": "rgba(250,204,21,.18);color:#fde68a"}


def styled(df: pd.DataFrame):
    """Colour the Status column. Falls back to the plain frame if styling is unavailable."""
    if df is None or df.empty or "Status" not in df.columns:
        return df
    try:
        return df.style.map(lambda v: f"background-color:{STATUS_STYLE[v]};font-weight:700" if v in STATUS_STYLE else "",
                            subset=["Status"])
    except Exception:
        return df


_FONT = dict(family="Inter, system-ui, sans-serif", color="#dbe6f5")


def _transparent(fig, height=330, title=""):
    fig.update_layout(template="plotly_dark", height=height, title=dict(text=title, font=dict(size=15)),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font=_FONT,
                      margin=dict(t=48, b=12, l=12, r=12))
    return fig


def donut(df: pd.DataFrame):
    counts = df["Status"].value_counts()
    fig = px.pie(names=counts.index, values=counts.values, hole=0.62, color=counts.index, color_discrete_map=COLORS)
    fig.update_traces(textinfo="value", marker=dict(line=dict(color="rgba(5,11,24,.9)", width=3)), sort=False)
    fig.add_annotation(text=f"<b>{int(counts.sum())}</b><br>rows", showarrow=False, font=dict(size=20, color="#fff"))
    return _transparent(fig, title="Audit status")


def map_fig(df: pd.DataFrame, results: list[AuditResult]):
    by = {r.idx: r for r in results}
    pts = []
    for i, row in df.iterrows():
        r = by.get(i)
        if r and r.coords:
            pts.append({"Village": row.get("Village", ""), "Status": r.status.value, "QID": r.qid or r.suggested_qid,
                        "lat": r.coords[0], "lon": r.coords[1]})
    if not pts:
        return _transparent(go.Figure(), title="No coordinates (P625) available for these rows")
    m = pd.DataFrame(pts)
    # flag points far from the batch median: likely wrong matches
    med_lat, med_lon = m["lat"].median(), m["lon"].median()
    far = ((m["lat"] - med_lat).abs() > 3) | ((m["lon"] - med_lon).abs() > 3)
    m.loc[far, "Status"] = m.loc[far, "Status"] + " (far from batch)"
    fig = px.scatter_map(m, lat="lat", lon="lon", color="Status", hover_name="Village", hover_data=["QID"],
                         color_discrete_map=COLORS, zoom=6)
    fig.update_layout(map_style="carto-darkmatter")
    return _transparent(fig, title="Wikidata coordinates (P625)")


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
