"""Input parsing and validation. Every failure raises InputError with a message the UI shows."""
from __future__ import annotations

import csv
import re

import pandas as pd

from . import config
from .models import RowInput

DEFAULT_STATE = "Uttarakhand"
ALIASES = {
    "village": "Village", "village name": "Village", "state": "State", "district": "District",
    "sub-district": "Sub-district", "subdistrict": "Sub-district", "sub district": "Sub-district",
    "tehsil": "Sub-district", "block": "Sub-district",
    "lgd village code": "LGD village code", "lgd code": "LGD village code",
    "census 2011 code": "Census 2011 code", "census code": "Census 2011 code",
    "data commons id": "Data Commons ID", "new data commons id": "NEW DATA COMMONS ID",
    "wikidata id": "Wikidata ID", "new wikidata id": "NEW WIKIDATA ID",
    "wikidata name": "Wikidata name", "comment": "Comment",
}
TEMPLATE_COLS = ["State", "District", "Sub-district", "Village", "LGD village code", "Census 2011 code",
                 "Data Commons ID", "NEW DATA COMMONS ID", "Wikidata ID", "NEW WIKIDATA ID", "Wikidata name", "Comment"]


class InputError(ValueError):
    pass


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.fillna("").astype(str)
    df.columns = [ALIASES.get(re.sub(r"\s+", " ", str(c)).strip().lower(), str(c).strip()) for c in df.columns]
    df = df.loc[:, ~df.columns.duplicated()]
    df = df[df.apply(lambda r: any(v.strip() for v in r), axis=1)].reset_index(drop=True)
    for col in ("LGD village code", "Census 2011 code"):
        if col in df.columns:
            df[col] = df[col].str.strip().str.replace(r"\.0$", "", regex=True)
    return df


def read_table(path: str) -> pd.DataFrame:
    try:
        if path.lower().endswith(".csv"):
            last = None
            for enc in ("utf-8-sig", "cp1252", "latin-1"):
                try:
                    return _clean(pd.read_csv(path, dtype=str, encoding=enc))
                except UnicodeDecodeError as e:
                    last = e
            raise InputError(f"Could not decode the CSV ({last}). Save it as UTF-8.")
        return _clean(pd.read_excel(path, dtype=str))
    except InputError:
        raise
    except Exception as e:
        raise InputError(f"Could not read the file: {type(e).__name__}: {e}")


def parse_pasted(text: str, default_state: str = DEFAULT_STATE) -> pd.DataFrame:
    lines = [l for l in str(text or "").strip().splitlines() if l.strip()]
    if not lines:
        raise InputError("Nothing to parse - paste some rows first.")
    delim = "\t" if "\t" in lines[0] else ","
    rows = [[c.strip() for c in r] for r in csv.reader(lines, delimiter=delim) if any(c.strip() for c in r)]
    first = [ALIASES.get(c.lower(), "") for c in rows[0]]
    if "Village" in first:
        width = max(len(r) for r in rows)
        hdr = rows[0] + [f"Extra_{i}" for i in range(len(rows[0]), width)]
        body = [r + [""] * (width - len(r)) for r in rows[1:]]
        return _clean(pd.DataFrame(body, columns=hdr))
    width = max(len(r) for r in rows)
    layouts = {1: ["Village"], 2: ["District", "Village"], 3: ["District", "Sub-district", "Village"],
               4: ["State", "District", "Sub-district", "Village"]}
    if width not in layouts:
        raise InputError("Pasted rows need 1-4 columns (State, District, Sub-district, Village) or a header row.")
    df = pd.DataFrame([r + [""] * (width - len(r)) for r in rows], columns=layouts[width])
    if "State" not in df.columns:
        df.insert(0, "State", (default_state or DEFAULT_STATE).strip())
    return _clean(df)


def to_rows(df: pd.DataFrame) -> list[RowInput]:
    if "Village" not in df.columns:
        raise InputError("The sheet has no 'Village' column. Found: " + ", ".join(map(str, df.columns)))
    if df.empty:
        raise InputError("The sheet has no data rows.")
    if len(df) > config.MAX_ROWS:
        raise InputError(f"{len(df)} rows is over this server's limit of {config.MAX_ROWS} per run. Split the file.")
    g = lambda r, c: str(r[c]).strip() if c in df.columns else ""
    return [RowInput(
        idx=i, state=g(r, "State"), district=g(r, "District"), subdistrict=g(r, "Sub-district"),
        village=g(r, "Village"), census=g(r, "Census 2011 code"), lgd=g(r, "LGD village code"),
        wd_raw=g(r, "NEW WIKIDATA ID") or g(r, "Wikidata ID"), dc_raw=g(r, "NEW DATA COMMONS ID") or g(r, "Data Commons ID"),
        wd_name=g(r, "Wikidata name"), comment=g(r, "Comment")) for i, r in df.iterrows()]


DEMO_ROWS = [
    {"State": "Uttarakhand", "District": "Dehradun", "Sub-district": "Rishikesh", "Village": "Rishikesh", "Data Commons ID": "wikidataId/Q502141", "Wikidata ID": "Q502141"},
    {"State": "Uttarakhand", "District": "Haridwar", "Sub-district": "Narsan", "Village": "Khempur", "Census 2011 code": "56595", "LGD village code": "56595", "Data Commons ID": "wikidataId/Q15844925", "Wikidata ID": "Q15844925"},
    {"State": "Uttarakhand", "District": "Haridwar", "Sub-district": "Narsan", "Village": "Maohanpur Mohammadpur (Ct)", "Census 2011 code": "56639", "Data Commons ID": "wikidataId/Q786780", "Wikidata ID": "Q786780"},
    {"State": "Uttarakhand", "District": "Dehradun", "Sub-district": "Vikas Nagar", "Village": "Kunja", "Comment": "Not found"},
]


def demo_df() -> pd.DataFrame:
    return _clean(pd.DataFrame(DEMO_ROWS))
