"""Knowledge Graph Reconciliation Command Center - Gradio UI (thin layer over kgaudit).
Run:  python app.py      Pin: gradio>=5.20,<6 (theme/css are Blocks() arguments in Gradio 5)."""
import html
import logging
import os
import time

import gradio as gr
import pandas as pd

from kgaudit import config, io_utils, report, ui_theme
from kgaudit.audit import Auditor
from kgaudit.io_utils import InputError
from kgaudit.models import RowInput, Status

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")

EMPTY = pd.DataFrame()


def msg(text, color="#f87171"):
    return f"<div class='kg-pill' style='--c:{color}'>{html.escape(text)}</div>"


# ---- batch ------------------------------------------------------------------------------------------------
BATCH_OUT = 8   # status, kpi, donut, map, audited, healed, table, stored


def _fail(text):
    return (msg(text), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update())


def _run(src_df, progress):
    try:
        rows = io_utils.to_rows(src_df)
    except InputError as e:
        yield _fail(str(e))
        return
    aud, results, t0, total = Auditor(), [], time.time(), len(rows)
    cols = io_utils.mapping_report(src_df)
    progress(0, desc=f"Starting {total} rows...")
    yield (msg(cols, "#7dd3fc"), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update())
    for res in aud.iter_audit(rows):
        results.append(res)
        n = len(results)
        eta = (time.time() - t0) / n * (total - n)
        desc = f"Audited {n}/{total} rows - about {int(eta)}s left"
        progress(n / total, desc=desc)
        if n % 5 == 0 and n < total:
            table = report.build_table(src_df, results)
            yield (msg(desc, "#7dd3fc"), report.kpi_html(table), gr.update(), gr.update(), gr.update(), gr.update(),
                   report.styled(report.preview(table)), gr.update())
    table = report.build_table(src_df, results)
    audited, healed = report.write_exports(table)
    failed = int((table["Status"] == Status.FAILED.value).sum())
    note = f"Done in {int(time.time() - t0)}s. " + (f"{failed} row(s) hit lookup failures - run the file again to retry them (successful lookups are cached)." if failed else "No lookup failures.")
    yield (msg(note + " " + cols, "#fbbf24" if failed else "#34d399"), report.kpi_html(table), report.donut(table),
           report.map_fig(table, results), audited, healed, report.styled(report.preview(table)), table)


def run_file(file, progress=gr.Progress()):
    if file is None:
        yield _fail("Upload a spreadsheet first.")
        return
    try:
        df = io_utils.read_table(file if isinstance(file, str) else file.name)
    except InputError as e:
        yield _fail(str(e))
        return
    yield from _run(df, progress)


def run_paste(text, state, progress=gr.Progress()):
    try:
        df = io_utils.parse_pasted(text, state)
    except InputError as e:
        yield _fail(str(e))
        return
    yield from _run(df, progress)


def run_demo(progress=gr.Progress()):
    yield from _run(io_utils.demo_df(), progress)


def filter_table(table, choice):
    if table is None or not isinstance(table, pd.DataFrame) or table.empty:
        return EMPTY
    want = {"Needs Review": ["REVIEW"], "Newly Discovered": ["DISCOVERED"], "Passed": ["PASS", "NOT FOUND"],
            "Lookup Failed": ["LOOKUP FAILED"]}.get(choice)
    return report.styled(report.preview(table if want is None else table[table["Status"].isin(want)]))


# ---- single entity ---------------------------------------------------------------------------------------
def single_entity(state, district, sub, village, wd, dc):
    row = RowInput(0, state.strip(), district.strip(), sub.strip(), village.strip(), wd_raw=wd.strip(), dc_raw=dc.strip())
    aud = Auditor()
    res = aud.audit_row(row)
    colour = {Status.PASS: "#34d399", Status.DISCOVERED: "#fbbf24", Status.REVIEW: "#f87171",
              Status.NOT_FOUND: "#94a3b8", Status.FAILED: "#facc15"}[res.status]
    links = []
    qid = res.qid or res.suggested_qid
    if qid:
        links.append(f"<a href='https://www.wikidata.org/wiki/{qid}' target='_blank' rel='noopener'>Wikidata {qid}</a>")
        links.append(f"<a href='https://datacommons.org/browser/wikidataId/{qid}' target='_blank' rel='noopener'>Data Commons</a>")
        ent = aud.entity(qid)
        if ent:
            for dbname, title in sorted(ent.sitelinks.items()):
                if dbname.endswith("wiki") and dbname not in config.NON_LANG_SITES:
                    lang = dbname[:-4].replace("_", "-")
                    url = f"https://{lang}.wikipedia.org/wiki/{title.replace(' ', '_')}"
                    links.append(f"<a href='{html.escape(url, quote=True)}' target='_blank' rel='noopener'>{html.escape(lang)}</a>")
    pct = int(res.confidence * 100)
    bar = f"<div class='kg-bar'><i style='width:{pct}%'></i></div>" if res.confidence else ""
    conf = f" &middot; {pct}% confidence" if res.confidence else ""
    why = ""
    return (f"<div class='kg-card' style='--c:{colour}'><div class='big'>{html.escape(res.status.value)}{conf}</div>{bar}"
            f"<p>{html.escape(res.comment)}</p>{why}<div class='kg-links'>{''.join(links)}</div></div>")


# ---- layout ---------------------------------------------------------------------------------------------------
with gr.Blocks(theme=ui_theme.build_theme(), css=ui_theme.CSS, head=ui_theme.HEAD,
               title="KG Reconciliation Command Center") as demo:
    gr.HTML(ui_theme.HERO)
    stored = gr.State(EMPTY)

    with gr.Column():
        with gr.Tabs():
            with gr.Tab("Batch auditor"):
                with gr.Row():
                    with gr.Column(scale=1):
                        with gr.Tabs():
                            with gr.Tab("Paste rows"):
                                p_state = gr.Textbox(value=io_utils.DEFAULT_STATE, label="Default state (for 1-3 column pastes)")
                                p_box = gr.Textbox(lines=6, label="Rows from Excel / Sheets",
                                                   placeholder="Chamoli\tKarnaprayag\tPurna")
                                p_btn = gr.Button("Audit pasted rows", variant="primary")
                            with gr.Tab("Upload file"):
                                f_in = gr.File(label=".xlsx / .xls / .csv", file_types=[".xlsx", ".xls", ".csv"])
                                f_btn = gr.Button("Run file audit", variant="primary")
                                d_btn = gr.Button("Run built-in demo")
                                tpl = gr.DownloadButton("Download template", value=report.template_file())
                        cancel_btn = gr.Button("Cancel run", variant="stop")
                        audited_dl = gr.File(label="Audited report (.xlsx)")
                        healed_dl = gr.File(label="Auto-repaired sheet (.xlsx)")
                    with gr.Column(scale=2):
                        run_status = gr.HTML("<div class='kg-empty'>Paste rows or upload a sheet, then press <b>Audit</b>. "
                                             "Try <b>Run built-in demo</b> to see how it works.</div>")
                        kpi_out = gr.HTML(report.kpi_html())
                        with gr.Row():
                            donut_out = gr.Plot()
                            map_out = gr.Plot()
                        flt = gr.Radio(["All Rows", "Needs Review", "Newly Discovered", "Passed", "Lookup Failed"],
                                       value="All Rows", label="Filter")
                        table_out = gr.Dataframe(value=pd.DataFrame(columns=report.PREVIEW_COLS), label="Results", wrap=True, max_height=520,
                                                 show_search="search", show_copy_button=True, column_widths=report.PREVIEW_WIDTHS)
                outs = [run_status, kpi_out, donut_out, map_out, audited_dl, healed_dl, table_out, stored]
                e1 = p_btn.click(run_paste, [p_box, p_state], outs)
                e2 = f_btn.click(run_file, [f_in], outs)
                e3 = d_btn.click(run_demo, None, outs)
                cancel_btn.click(None, None, None, cancels=[e1, e2, e3])
                flt.change(filter_table, [stored, flt], [table_out])

            with gr.Tab("Single entity"):
                with gr.Row():
                    with gr.Column():
                        s_state = gr.Textbox(value="Uttarakhand", label="State")
                        s_dist = gr.Textbox(value="Haridwar", label="District")
                        s_sub = gr.Textbox(value="Narsan", label="Sub-district")
                        s_vil = gr.Textbox(value="Khempur", label="Village")
                        s_wd = gr.Textbox(value="Q15844925", label="Wikidata ID (blank = discover)")
                        s_dc = gr.Textbox(value="wikidataId/Q15844925", label="Data Commons ID")
                        s_btn = gr.Button("Audit / discover", variant="primary")
                    with gr.Column():
                        card = gr.HTML()
                        gr.Examples([["Uttarakhand", "Haridwar", "Narsan", "Khempur", "Q15844925", "wikidataId/Q15844925"],
                                     ["Uttarakhand", "Dehradun", "Vikas Nagar", "Kunja", "", ""]],
                                    [s_state, s_dist, s_sub, s_vil, s_wd, s_dc])
                s_btn.click(single_entity, [s_state, s_dist, s_sub, s_vil, s_wd, s_dc], [card])

    gr.HTML(ui_theme.FOOTER)

demo.queue(default_concurrency_limit=2, max_size=20)

if __name__ == "__main__":
    demo.launch(server_name="0.0.0.0", server_port=int(os.environ.get("PORT", 10000)))
