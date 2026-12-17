"""Central configuration. Everything is read lazily from the environment; nothing here does network I/O."""
import os

CONTACT = os.environ.get("CONTACT_EMAIL", "").strip()
PROJECT_URL = os.environ.get("PROJECT_URL", "https://github.com/your-user/your-repo")
# Wikimedia's User-Agent policy asks for a real way to contact you. Set CONTACT_EMAIL in Render.
USER_AGENT = f"KGReconciliationAuditor/5.0 ({PROJECT_URL}; {CONTACT or 'set CONTACT_EMAIL'}) python-requests"

WIKIDATA_API = "https://www.wikidata.org/w/api.php"
DC_NODE_API = "https://datacommons.org/api/node/propvals/out"

DATA_DIR = os.environ.get("DATA_DIR", "/tmp/kg_audit")
CACHE_PATH = os.path.join(DATA_DIR, "http_cache.sqlite")
DB_PATH = os.path.join(DATA_DIR, "app.sqlite")

MAX_ROWS = int(os.environ.get("MAX_ROWS", "300"))
WORKERS = int(os.environ.get("WORKERS", "6"))

TTL_ENTITY = 24 * 3600
TTL_SEARCH = 6 * 3600
TTL_DC = 24 * 3600

# Wikipedias searched directly when Wikidata search finds nothing (language codes).
# Indic languages first, then the bot-heavy wikis that carry many geo-tagged village stubs.
PRIORITY_LANGS = [
    "en", "hi", "bn", "mr", "gu", "pa", "ta", "te", "kn", "ml", "or", "as",
    "ur", "ne", "new", "mai", "sa", "bh", "ceb", "sv", "simple",
]

INDIA_QID = "Q668"

# Wikidata classes (verify on first live run; they are only used as soft signals).
SETTLEMENT_TYPES = {"Q532", "Q486972", "Q5084", "Q3957", "Q515"}   # village, human settlement, hamlet, town, city
BAD_TYPES = {"Q4167410", "Q13406463", "Q3914", "Q55488"}          # disambiguation, list article, school, railway station
NON_LANG_SITES = {"commonswiki", "wikidatawiki", "specieswiki", "metawiki", "mediawikiwiki", "outreachwiki"}

# Admin areas renamed/split since Census 2011. Each set is treated as the same place when comparing
# district/state names. Extend freely (lower-case, no "district"). Trade-off: Telangana/Andhra Pradesh
# are treated as equivalent for the P131 check, so 2011-era items still verify.
HISTORICAL_ALIASES = [
    {"telangana", "andhra pradesh"}, {"bhadradri kothagudem", "khammam"}, {"uttarakhand", "uttaranchal"},
    {"odisha", "orissa"}, {"puducherry", "pondicherry"}, {"kolkata", "calcutta"}, {"mumbai", "bombay"},
    {"chennai", "madras"}, {"prayagraj", "allahabad"}, {"ayodhya", "faizabad"}, {"mahabubabad", "warangal"},
    {"jayashankar bhupalpally", "warangal", "karimnagar"}, {"mulugu", "warangal"},
    {"kamareddy", "nizamabad"}, {"nagarkurnool", "mahbubnagar"}, {"vikarabad", "rangareddy"},
]
