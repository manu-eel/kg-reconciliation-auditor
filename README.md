# 🌐 Multilingual Knowledge Graph Reconciliation Command Center
**🚀 Live App:** [https://kg-reconciliation-auditor.onrender.com](https://kg-reconciliation-auditor.onrender.com) *(Use the **1-Click Recruiter Guest Pass** for instant access)*

An autonomous entity-resolution, geospatial verification, and Quality Assurance (QA) command center that reconciles geographic spreadsheets against **Wikidata**, **23+ Wikipedia language editions**, and **Google Data Commons**.

## 🎯 The Problem It Solves
Manual entity reconciliation across public knowledge graphs suffers from four recurring failure modes:
1. **False `"Not Found"` Records:** Villages absent from English Wikipedia often exist on regional editions (Hindi `hiwiki`, Newar `newwiki`, Nepali `newiki`, Urdu `urwiki`, etc.) or as `"No label defined"` Wikidata stubs.
2. **Cross-Language Spelling Variants:** Regional transliterations into Latin script (e.g., *Maohanpur* ↔ *Mohanpur*) trigger false-negative mismatches under standard string comparisons.
3. **Same-Name Geographic Collisions:** Linking a village to a same-name settlement in the wrong district or state (e.g., *Khempur* in Rajasthan instead of Uttarakhand).
4. **Graph Sync Drift:** Wikidata Q-IDs that have been redirected, lack labels, or do not resolve to valid nodes in Google Data Commons (`wikidataId/Q...`).

## ✨ Key Features
- **Autonomous Multi-Source Discovery:** Executes targeted **Wikidata SPARQL** harvests using Census 2011 codes (`P5578`), LGD codes (`P12095`), and `P131` administrative hierarchies, paired with parallel multi-threaded searches (`ThreadPoolExecutor`) across **23+ Wikipedia language editions**.
- **Indic Phonetic & Cross-Language Matching:** Combines `unidecode` script normalization with custom Indic phonetic rules (`ao→o`, `oo→u`, `ee→i`, `kh→k`) and fuzzy similarity scoring to distinguish valid spelling variants from true mismatches.
- **Strict `P131` Hierarchy & Live GPS Map:** Walks Wikidata's `P131` parent chain to block wrong-district/wrong-state matches and plots `P625` coordinates on an interactive **Plotly** geospatial map.
- **Auto-Healing Excel Exports & Smart Paste:** Accepts `.xlsx`, `.xls`, `.csv`, or direct tab-separated copy-pastes from Excel/Google Sheets, exporting both a detailed **Audited Report** and an **Auto-Repaired Spreadsheet**.
- **Role-Based Auth Gate & Activity Logging:** Includes Sign-Up / Sign-In authentication, a **1-Click Recruiter Guest Pass**, EAT timestamped access logs (`access_logs.csv`), and optional Discord/Slack webhook alerts.

## 🏗️ Architecture
```text
Input (.xlsx / .csv / Pasted Rows)
        │
        ▼
┌─────────────────────────────────────────┐
│ 1. Targeted Wikidata SPARQL Harvester   │ ──► Indexes Census (P5578), LGD (P12095) & P131
└─────────────────────────────────────────┘
        │
        ▼
┌─────────────────────────────────────────┐
│ 2. Parallel 23-Wiki Multi-Script Hunter │ ──► Transliterates & searches regional Wikipedias
└─────────────────────────────────────────┘
        │
        ▼
┌─────────────────────────────────────────┐
│ 3. Live Wikidata & Data Commons Audit   │ ──► Verifies labels, P131 location & DC nodes
└─────────────────────────────────────────┘
        │
        ▼
Interactive Command Center (KPIs • GPS Map • Filtered Table • Auto-Repaired .xlsx)
```

## 🚀 Quickstart (Local or Render)

1. **Clone the repository:**
   ```bash
   git clone https://github.com
   cd kg-reconciliation-auditor
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Run the application:**
   ```bash
   python app.py
   ```
   The server binds to `0.0.0.0` on port `10000` (or the port specified by the `PORT` environment variable).

## 🧪 Built-In Demo & Edge-Case Presets
Click **Load Built-In Trap Demo Batch** inside the web app to test four real-world reconciliation edge cases immediately without uploading a file:
- **Exact Match:** `Rishikesh` (`Q502141`)
- **Wrong-State Geographic Trap:** `Khempur` (`Q15844925` — located in Udaipur, Rajasthan instead of Haridwar, Uttarakhand)
- **Cross-Language Phonetic Variant:** `Maohanpur Mohammadpur (Ct)` ↔ `Mohanpur Mohammadpur` (`Q786780`)
- **False `"Not Found"` & No-Label Stub:** `Kunja` (`Q20580518` — discovered on Newar Wikipedia with `"Wikidata has no name"`)

## 🛠️ Tech Stack
- **Backend & Data Engineering:** Python, Pandas, Concurrent Futures, OpenPyXL, `unidecode`, `difflib`
- **Knowledge Graphs & APIs:** Wikidata SPARQL Endpoint, MediaWiki Action API, Google Input Tools API, Google Data Commons API
- **Frontend & Visualization:** Gradio 5 (Custom Glassmorphic UI + HTML5 Canvas), Plotly Geospatial Maps

## 📄 License
Distributed under the MIT License.
