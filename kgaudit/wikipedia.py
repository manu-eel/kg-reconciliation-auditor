from __future__ import annotations



def api_url(lang: str) -> str:
    return f"https://{lang}.wikipedia.org/w/api.php"


class WikipediaClient:
    def __init__(self, http):
        self.http = http

    def search_qids(self, lang: str, query: str, limit: int = 5) -> list[tuple[str, str]]:
        """ONE call per wiki: generator=search + pageprops returns the Wikidata QID with the hit
        (the original code needed a second request per hit)."""
        data = self.http.get_json(api_url(lang), {
            "action": "query", "generator": "search", "gsrsearch": query, "gsrlimit": limit,
            "gsrnamespace": 0, "prop": "pageprops", "ppprop": "wikibase_item", "format": "json"},
            ttl=6 * 3600, timeout=15, retries=3)
        pages = (data.get("query") or {}).get("pages") or {}
        hits = []
        for p in sorted(pages.values(), key=lambda x: x.get("index", 99)):
            qid = (p.get("pageprops") or {}).get("wikibase_item")
            if qid:
                hits.append((qid, p.get("title", "")))
        return hits
