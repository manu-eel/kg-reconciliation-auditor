# KG Reconciliation Command Center (v5 rebuild)

    pip install -r requirements.txt
    CONTACT_EMAIL=you@example.com python app.py
    pytest -q tests            # offline, uses a fake network

## Environment variables (set in Render)
| Name | Purpose |
|---|---|
| CONTACT_EMAIL | **Required by Wikimedia's User-Agent policy** |
| DATA_DIR | where SQLite (HTTP cache) lives. Free-tier disk is wiped on redeploy |
| MAX_ROWS (300), WORKERS (6) | per-run row cap, concurrency |

## Layout
`app.py` UI only. `kgaudit/`: `httpclient.py` (retry/backoff/circuit breaker/cache), `wikidata.py`, `wikipedia.py`,
`datacommons.py`, `textutil.py` (matching), `audit.py` (one `audit_row` for both tabs), `io_utils.py`, `report.py`. The app is open to everyone (no sign-in).
