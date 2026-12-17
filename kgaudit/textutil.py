"""Name normalisation and similarity.

Differences from the original normalize_name: it no longer cuts text at the first comma or strips
parentheses (that destroyed the district/state evidence in descriptions). Parentheses are removed only
for *village names*, through strip_parentheses(). Similarity is whole-name based, never substring based."""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

from unidecode import unidecode

try:  # offline Indic transliteration
    from indic_transliteration import sanscript
except Exception:  # pragma: no cover
    sanscript = None
try:
    from rapidfuzz import fuzz as _fuzz
except Exception:  # pragma: no cover
    _fuzz = None

QID_RE = re.compile(r"\bQ\d+\b", re.I)


def extract_qid(val) -> str:
    m = QID_RE.search(str(val or ""))
    return m.group(0).upper() if m else ""


def strip_parentheses(s: str) -> str:
    return re.sub(r"\s*\([^)]*\)", "", str(s or "")).strip()


# --- scripts -----------------------------------------------------------------------------------------
# name: (unicode range, consonant range or None, sanscript attribute)
_SCRIPTS = {
    "deva": ((0x0900, 0x097F), (0x0915, 0x0939), "DEVANAGARI"),
    "beng": ((0x0980, 0x09FF), (0x0995, 0x09B9), "BENGALI"),
    "guru": ((0x0A00, 0x0A7F), (0x0A15, 0x0A39), "GURMUKHI"),
    "gujr": ((0x0A80, 0x0AFF), (0x0A95, 0x0AB9), "GUJARATI"),
    "orya": ((0x0B00, 0x0B7F), (0x0B15, 0x0B39), "ORIYA"),
    "taml": ((0x0B80, 0x0BFF), None, "TAMIL"),
    "telu": ((0x0C00, 0x0C7F), None, "TELUGU"),
    "knda": ((0x0C80, 0x0CFF), None, "KANNADA"),
    "mlym": ((0x0D00, 0x0D7F), None, "MALAYALAM"),
}
_LANG_SCRIPT = {
    "hi": "deva", "mr": "deva", "ne": "deva", "new": "deva", "mai": "deva", "sa": "deva", "bh": "deva",
    "bn": "beng", "as": "beng", "pa": "guru", "gu": "gujr", "or": "orya",
    "ta": "taml", "te": "telu", "kn": "knda", "ml": "mlym",
}


def _script_of(word: str):
    for ch in word:
        cp = ord(ch)
        for name, (rng, _c, _s) in _SCRIPTS.items():
            if rng[0] <= cp <= rng[1]:
                return name
    return None


def to_latin(text: str) -> str:
    """Indic scripts go through IAST (offline, accurate) with a schwa-deletion fix for north-Indian
    scripts; anything else (including Urdu) falls back to unidecode."""
    out = []
    for word in unicodedata.normalize("NFKC", str(text or "")).split():
        script = _script_of(word)
        if script and sanscript is not None:
            _rng, cons, attr = _SCRIPTS[script]
            latin = sanscript.transliterate(word, getattr(sanscript, attr), sanscript.IAST)
            if cons and cons[0] <= ord(word[-1]) <= cons[1] and latin.endswith("a"):
                latin = latin[:-1]      # Hindi/Bengali/Punjabi... drop the final inherent 'a'
            out.append(unidecode(latin))
        else:
            out.append(unidecode(word))
    return " ".join(out)


def latin_to_script(text: str, lang: str) -> list[str]:
    """Approximate Latin -> script variants for *query generation only*. Verification never depends on it."""
    script = _LANG_SCRIPT.get(lang)
    if not script or sanscript is None:
        return []
    scheme = getattr(sanscript, _SCRIPTS[script][2])
    base = strip_parentheses(text).lower()
    variants = []
    for cand in (base, re.sub(r"a\b", "aa", base)):
        try:
            v = sanscript.transliterate(cand, sanscript.ITRANS, scheme)
        except Exception:
            continue
        if v and v not in variants:
            variants.append(v)
    return variants


# --- normalisation ---------------------------------------------------------------------------------
def normalize_name(name: str) -> str:
    s = to_latin(name).lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return s.strip()


def village_key(name: str) -> str:
    """For village / area names only: drop '(Ct)'-style qualifiers and anything after a comma."""
    return normalize_name(strip_parentheses(str(name or "").split(",")[0]))


_PHONETIC = [
    (r"chh", "ch"), (r"kh", "k"), (r"gh", "g"), (r"jh", "j"), (r"th", "t"), (r"dh", "d"),
    (r"ph", "f"), (r"bh", "b"), (r"sh", "s"), (r"ee|ii", "i"), (r"oo|uu", "u"), (r"aa", "a"),
    (r"ao|au", "o"), (r"w", "v"), (r"z", "j"), (r"q", "k"), (r"([a-z])\1+", r"\1"),
]


def phonetic_key(norm: str) -> str:
    s = norm
    for pat, rep in _PHONETIC:
        s = re.sub(pat, rep, s)
    return s.replace(" ", "")


def skeleton(key: str) -> str:
    return re.sub(r"[aeiou]", "", key)


def _ratio(a: str, b: str) -> float:
    if _fuzz is not None:
        return _fuzz.ratio(a, b) / 100.0
    return SequenceMatcher(None, a, b).ratio()


def name_similarity(a: str, b: str) -> tuple[float, str]:
    """Whole-name similarity -> (score 0..1, kind). kind in exact|phonetic|fuzzy|skeleton|mismatch|missing."""
    na, nb = village_key(a), village_key(b)
    if not na or not nb:
        return 0.0, "missing"
    ca, cb = na.replace(" ", ""), nb.replace(" ", "")
    if ca == cb:
        return 1.0, "exact"
    pa, pb = phonetic_key(na), phonetic_key(nb)
    if pa == pb:
        return 0.93, "phonetic"
    r = _ratio(pa, pb)
    need = 0.90 if min(len(pa), len(pb)) < 5 else 0.86
    if r >= need:
        return round(r * 0.95, 3), "fuzzy"
    sa, sb = skeleton(pa), skeleton(pb)
    if len(pa) >= 4 and len(pb) >= 4 and len(sa) >= 3 and sa == sb:
        return 0.78, "skeleton"
    return round(r * 0.6, 3), "mismatch"


def _alias_sets():
    from . import config
    return [{village_key(n).replace(" ", "") for n in grp} for grp in config.HISTORICAL_ALIASES]


def names_equal(a: str, b: str) -> bool:
    """Used for admin areas (district/state): whole-name match, tolerant of spelling variants and of
    names that changed since Census 2011 (config.HISTORICAL_ALIASES)."""
    score, kind = name_similarity(strip_district_word(a), strip_district_word(b))
    if kind in ("exact", "phonetic", "fuzzy"):
        return True
    ka, kb = (village_key(strip_district_word(x)).replace(" ", "") for x in (a, b))
    return any(ka in grp and kb in grp for grp in _alias_sets())


def strip_district_word(s: str) -> str:
    return re.sub(r"\b(district|zila|tehsil|taluk|taluka|subdistrict|sub-district|block|mandal)\b", " ",
                  str(s or ""), flags=re.I).strip()


def contains_phrase(text: str, phrase: str) -> bool:
    """Whole-word phrase containment ('Una' is NOT inside 'Kunal')."""
    t, p = normalize_name(text), normalize_name(strip_district_word(phrase))
    return bool(p) and f" {p} " in f" {t} "
