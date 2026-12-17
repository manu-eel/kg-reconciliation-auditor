"""Knowledge Graph Reconciliation Command Center - Gradio UI (thin layer over kgaudit).
Run:  python app.py      Pin: gradio>=5.20,<6 (theme/css are Blocks() arguments in Gradio 5)."""
import html
import logging
import os
import tempfile
import time

import gradio as gr
import pandas as pd

from kgaudit import config, io_utils, report
from kgaudit.audit import Auditor
from kgaudit.auth import AuthStore
from kgaudit.io_utils import InputError
from kgaudit.models import RowInput, Status

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
store = AuthStore()

CSS = """
.kg-hero{padding:22px;border-radius:16px;background:linear-gradient(135deg,#0f172a,#1e3a5f);color:#f8fafc;margin-bottom:12px}
.kg-hero h1{margin:0 0 6px;font-size:1.6rem}.kg-hero p{margin:0;color:#cbd5e1}
.kg-card{border:1px solid #334155;border-radius:14px;padding:16px;background:#0f172a;color:#e2e8f0}
.kg-card a{color:#7dd3fc}
"""
HERO = ("<div class='kg-hero'><h1>Knowledge Graph Reconciliation Command Center</h1>"
        "<p>Audit and discover Wikidata / Data Commons IDs for Indian villages. Searches Wikidata in every language "
        "plus 21 prioritised Wikipedias, verifies location by P131 ancestry, and reports lookup failures instead of "
        "guessing.</p></div>")
PRIVACY = ("Your name and email are stored only to run this demo and to keep an access log visible to the site "
           "administrator. Contact the administrator to have your data deleted.")
EMPTY = pd.DataFrame()


def msg(text, color="#f87171"):
    return f"<div style='color:{color};font-weight:700'>{html.escape(text)}</div>"


# ---- batch ------------------------------------------------------------------------------------------------
BATCH_OUT = 8   # status, kpi, donut, map, audited, healed, table, stored


def _fail(text):
    return (msg(text), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update())


def _run(src_df, session, progress):
    if not session:
        yield _fail("Please sign in first.")
        return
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
                   report.preview(table), gr.update())
    table = report.build_table(src_df, results)
    audited, healed = report.write_exports(table)
    failed = int((table["Status"] == Status.FAILED.value).sum())
    note = f"Done in {int(time.time() - t0)}s. " + (f"{failed} row(s) hit lookup failures - run the file again to retry them (successful lookups are cached)." if failed else "No lookup failures.")
    yield (msg(note + " " + cols, "#fbbf24" if failed else "#34d399"), report.kpi_html(table), report.donut(table),
           report.map_fig(table, results), audited, healed, report.preview(table), table)


def run_file(file, session, progress=gr.Progress()):
    if file is None:
        yield _fail("Upload a spreadsheet first.")
        return
    try:
        df = io_utils.read_table(file if isinstance(file, str) else file.name)
    except InputError as e:
        yield _fail(str(e))
        return
    yield from _run(df, session, progress)


def run_paste(text, state, session, progress=gr.Progress()):
    try:
        df = io_utils.parse_pasted(text, state)
    except InputError as e:
        yield _fail(str(e))
        return
    yield from _run(df, session, progress)


def run_demo(session, progress=gr.Progress()):
    yield from _run(io_utils.demo_df(), session, progress)


def filter_table(table, choice):
    if table is None or not isinstance(table, pd.DataFrame) or table.empty:
        return EMPTY
    want = {"Needs Review": ["REVIEW"], "Newly Discovered": ["DISCOVERED"], "Passed": ["PASS", "NOT FOUND"],
            "Lookup Failed": ["LOOKUP FAILED"]}.get(choice)
    return report.preview(table if want is None else table[table["Status"].isin(want)])


# ---- single entity ---------------------------------------------------------------------------------------
def single_entity(session, state, district, sub, village, wd, dc):
    if not session:
        return msg("Please sign in first.")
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
    conf = f" &middot; confidence {int(res.confidence * 100)}%" if res.confidence else ""
    return (f"<div class='kg-card'><div style='font-size:20px;font-weight:800;color:{colour}'>{html.escape(res.status.value)}{conf}</div>"
            f"<p>{html.escape(res.comment)}</p><p>{' &middot; '.join(links)}</p></div>")


# ---- auth wiring -------------------------------------------------------------------------------------------
def _enter(session, banner_color="#34d399"):
    who = html.escape(f"{session['name']} ({session['email']})")
    banner = f"<div style='text-align:right;color:{banner_color};font-weight:700'>Signed in as {who}</div>"
    return "", banner, gr.update(visible=False), gr.update(visible=True), gr.update(visible=session["admin"]), session


def _deny(text):
    return msg(text), "", gr.update(visible=True), gr.update(visible=False), gr.update(visible=False), None


def do_login(email, pw):
    ok, err, s = store.login(email, pw)
    return _enter(s) if ok else _deny(err)


def do_signup(name, email, pw, confirm):
    ok, err, s = store.signup(name, email, pw, confirm)
    return _enter(s) if ok else _deny(err)


def do_guest():
    return _enter(store.guest(), "#22d3ee")


def do_logout():
    return "", "", gr.update(visible=True), gr.update(visible=False), gr.update(visible=False), None


def get_logs(session):
    try:
        return store.logs(session)
    except PermissionError:
        return EMPTY


def export_logs(session):
    df = get_logs(session)
    if df.empty:
        return None
    path = os.path.join(tempfile.mkdtemp(prefix="kglogs_"), "access_logs.csv")
    df.to_csv(path, index=False)
    return path


# ---- layout ---------------------------------------------------------------------------------------------------
theme = gr.themes.Soft(primary_hue="cyan", neutral_hue="slate")
with gr.Blocks(theme=theme, css=CSS, title="KG Reconciliation Command Center") as demo:
    gr.HTML(HERO)
    session = gr.State(None)                 # server-side per-visitor session; handlers re-check it every call
    stored = gr.State(EMPTY)

    with gr.Column(visible=True) as gate:
        auth_msg = gr.HTML()
        with gr.Tabs():
            with gr.Tab("Sign In"):
                l_email = gr.Textbox(label="Email")
                l_pw = gr.Textbox(label="Password", type="password")
                with gr.Row():
                    login_btn = gr.Button("Sign In", variant="primary")
                    guest_btn = gr.Button("Continue as guest")
            with gr.Tab("Create Account"):
                r_name = gr.Textbox(label="Full name")
                r_email = gr.Textbox(label="Email")
                r_pw = gr.Textbox(label=f"Password (min {8} characters)", type="password")
                r_conf = gr.Textbox(label="Confirm password", type="password")
                signup_btn = gr.Button("Create account", variant="primary")
        gr.Markdown(f"<small>{PRIVACY}</small>")

    with gr.Column(visible=False) as main:
        with gr.Row():
            status_user = gr.HTML()
            logout_btn = gr.Button("Log out", size="sm")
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
                        run_status = gr.HTML()
                        kpi_out = gr.HTML()
                        with gr.Row():
                            donut_out = gr.Plot()
                            map_out = gr.Plot()
                        flt = gr.Radio(["All Rows", "Needs Review", "Newly Discovered", "Passed", "Lookup Failed"],
                                       value="All Rows", label="Filter")
                        table_out = gr.Dataframe(label="Results", wrap=True)
                outs = [run_status, kpi_out, donut_out, map_out, audited_dl, healed_dl, table_out, stored]
                e1 = p_btn.click(run_paste, [p_box, p_state, session], outs)
                e2 = f_btn.click(run_file, [f_in, session], outs)
                e3 = d_btn.click(run_demo, [session], outs)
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
                s_btn.click(single_entity, [session, s_state, s_dist, s_sub, s_vil, s_wd, s_dc], [card])

            with gr.Tab("Admin access log", visible=False) as admin_tab:
                with gr.Row():
                    refresh = gr.Button("Refresh", variant="primary")
                    export = gr.Button("Export CSV")
                logs_file = gr.File(label="access_logs.csv")
                logs_table = gr.Dataframe(label="Sign-in history")
                refresh.click(get_logs, [session], [logs_table])
                export.click(export_logs, [session], [logs_file])

    auth_outs = [auth_msg, status_user, gate, main, admin_tab, session]
    login_btn.click(do_login, [l_email, l_pw], auth_outs)
    signup_btn.click(do_signup, [r_name, r_email, r_pw, r_conf], auth_outs)
    guest_btn.click(do_guest, None, auth_outs)
    logout_btn.click(do_logout, None, auth_outs)

demo.queue(default_concurrency_limit=2, max_size=20)

if __name__ == "__main__":
    demo.launch(server_name="0.0.0.0", server_port=int(os.environ.get("PORT", 10000)))
