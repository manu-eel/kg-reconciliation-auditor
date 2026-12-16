"""One shared HTTP client: session pooling, per-host rate limits, exponential backoff with jitter,
Retry-After, maxlag, a circuit breaker and a TTL cache. Failures raise LookupFailed - they are never
turned into empty results, so callers can't mistake "the server timed out" for "not found"."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import random
import sqlite3
import threading
import time
from collections import defaultdict
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter

from . import config

log = logging.getLogger("kgaudit.httpclient")


class LookupFailed(Exception):
    """A remote lookup could not be completed (timeout, 5xx, rate limit, bad payload...)."""


class TTLCache:
    def __init__(self, path: str):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("CREATE TABLE IF NOT EXISTS cache (k TEXT PRIMARY KEY, ts REAL, ttl REAL, v TEXT)")
        with self._lock:
            self._db.execute("DELETE FROM cache WHERE ts + ttl < ?", (time.time(),))
            self._db.commit()

    def get(self, key: str):
        with self._lock:
            row = self._db.execute("SELECT ts, ttl, v FROM cache WHERE k=?", (key,)).fetchone()
        if row and row[0] + row[1] >= time.time():
            return json.loads(row[2])
        return None

    def set(self, key: str, value, ttl: float):
        with self._lock:
            self._db.execute("REPLACE INTO cache VALUES (?,?,?,?)", (key, time.time(), ttl, json.dumps(value)))
            self._db.commit()


class HttpClient:
    RATE = {"www.wikidata.org": 0.10, "datacommons.org": 0.30}   # min seconds between calls per host
    DEFAULT_RATE = 0.05

    def __init__(self, user_agent: str | None = None, cache: TTLCache | None = None, sleep=time.sleep):
        self.session = requests.Session()
        adapter = HTTPAdapter(pool_connections=32, pool_maxsize=32)
        self.session.mount("https://", adapter)
        self.session.headers.update({"User-Agent": user_agent or config.USER_AGENT, "Accept": "application/json"})
        self.cache = cache
        self._sleep = sleep
        self._lock = threading.Lock()
        self._next_slot: dict[str, float] = defaultdict(float)
        self._fails: dict[str, int] = defaultdict(int)
        self._open_until: dict[str, float] = defaultdict(float)

    # -- politeness -------------------------------------------------------------------------------
    def _throttle(self, host: str):
        interval = self.RATE.get(host, self.DEFAULT_RATE)
        with self._lock:
            now = time.monotonic()
            slot = max(now, self._next_slot[host])
            self._next_slot[host] = slot + interval
        if slot > now:
            self._sleep(slot - now)

    def _check_breaker(self, host: str):
        if self._open_until[host] > time.monotonic():
            raise LookupFailed(f"{host} is temporarily unavailable (circuit open); try again shortly")

    def _record(self, host: str, ok: bool):
        with self._lock:
            if ok:
                self._fails[host] = 0
            else:
                self._fails[host] += 1
                if self._fails[host] >= 5:
                    self._open_until[host] = time.monotonic() + 45
                    self._fails[host] = 0

    # -- main entry point ----------------------------------------------------------------------------
    def request_json(self, method: str, url: str, *, params: dict | None = None, body: dict | None = None,
                     ttl: float = 0, timeout: float = 20, retries: int = 4) -> dict:
        key = None
        if ttl and self.cache:
            raw = json.dumps([method, url, params, body], sort_keys=True, default=str)
            key = hashlib.sha1(raw.encode()).hexdigest()
            hit = self.cache.get(key)
            if hit is not None:
                return hit

        host = urlparse(url).netloc
        self._check_breaker(host)
        send_params = dict(params or {})
        if method == "GET" and url.endswith("/w/api.php"):
            send_params.setdefault("maxlag", 5)
        last_err = "unknown error"
        for attempt in range(retries):
            self._throttle(host)
            try:
                if method == "POST":
                    r = self.session.post(url, json=body, params=send_params or None, timeout=timeout)
                else:
                    r = self.session.get(url, params=send_params, timeout=timeout)
            except (requests.Timeout, requests.ConnectionError) as e:
                last_err = f"{type(e).__name__}"
                self._backoff(attempt, None)
                continue
            if r.status_code == 429 or r.status_code >= 500:
                last_err = f"HTTP {r.status_code}"
                self._backoff(attempt, r.headers.get("Retry-After"))
                continue
            if r.status_code != 200:
                self._record(host, True)    # the server is fine; our request was not
                raise LookupFailed(f"{host} answered HTTP {r.status_code}")
            try:
                data = r.json()
            except ValueError:
                last_err = "non-JSON response"
                self._backoff(attempt, None)
                continue
            err = data.get("error") if isinstance(data, dict) else None
            if isinstance(err, dict):
                if err.get("code") == "maxlag":
                    last_err = "wiki database lagging (maxlag)"
                    self._backoff(attempt, r.headers.get("Retry-After"))
                    continue
                self._record(host, True)
                raise LookupFailed(f"{host} API error: {err.get('code', 'unknown')}")
            self._record(host, True)
            if key:
                self.cache.set(key, data, ttl)
            return data
        self._record(host, False)
        raise LookupFailed(f"{host} failed after {retries} attempts ({last_err})")

    def _backoff(self, attempt: int, retry_after):
        try:
            delay = min(float(retry_after), 30.0) if retry_after else 0.0
        except ValueError:
            delay = 0.0
        delay = max(delay, min(1.0 * (2 ** attempt), 12.0)) + random.uniform(0, 0.5)
        self._sleep(delay)

    def get_json(self, url, params=None, **kw):
        return self.request_json("GET", url, params=params, **kw)

    def post_json(self, url, body, **kw):
        return self.request_json("POST", url, body=body, **kw)


_client: HttpClient | None = None
_client_lock = threading.Lock()


def get_client() -> HttpClient:
    """Lazily built singleton (no network or disk work at import time)."""
    global _client
    with _client_lock:
        if _client is None:
            _client = HttpClient(cache=TTLCache(config.CACHE_PATH))
        return _client
