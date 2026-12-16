"""Accounts and access log. scrypt password hashes, SQLite storage, login throttling, no default
credentials. The admin account comes from environment variables:
    ADMIN_EMAIL, ADMIN_PASSWORD_HASH   (generate with:  python -m kgaudit.auth "your password")
NOTE: on Render's free tier the disk is wiped on every deploy/spin-down. Point DATA_DIR at a
persistent disk, or swap this class for a hosted Postgres (Neon/Supabase), if you need users to survive."""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
from datetime import datetime, timedelta, timezone

import pandas as pd

from . import config

log = logging.getLogger("kgaudit.auth")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PW = 8


def hash_password(pw: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${dk.hex()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        scheme, salt, dk = stored.split("$")
        calc = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1, dklen=32)
        return scheme == "scrypt" and hmac.compare_digest(calc.hex(), dk)
    except Exception:
        return False


def now_eat() -> str:
    return datetime.now(timezone(timedelta(hours=3))).strftime("%Y-%m-%d %H:%M:%S EAT")


class AuthStore:
    MAX_FAILS, WINDOW = 5, 600

    def __init__(self, path: str | None = None):
        path = path or config.DB_PATH
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()
        self._fails: dict[str, list[float]] = {}
        with self._lock:
            self._db.execute("CREATE TABLE IF NOT EXISTS users (email TEXT PRIMARY KEY, name TEXT, pw TEXT, admin INT DEFAULT 0)")
            self._db.execute("CREATE TABLE IF NOT EXISTS access_log (ts TEXT, event TEXT, name TEXT, email TEXT)")
            admin, ph = os.environ.get("ADMIN_EMAIL", "").strip().lower(), os.environ.get("ADMIN_PASSWORD_HASH", "").strip()
            if admin and ph:
                self._db.execute("REPLACE INTO users VALUES (?,?,?,1)", (admin, "Administrator", ph))
            self._db.commit()

    def _log(self, event, name, email):
        with self._lock:
            self._db.execute("INSERT INTO access_log VALUES (?,?,?,?)", (now_eat(), event, name, email))
            self._db.commit()

    def _locked(self, email: str) -> bool:
        cutoff = time.time() - self.WINDOW
        fails = [t for t in self._fails.get(email, []) if t > cutoff]
        self._fails[email] = fails
        return len(fails) >= self.MAX_FAILS

    def signup(self, name, email, pw, confirm):
        name, email = str(name).strip(), str(email).strip().lower()
        if not name or not EMAIL_RE.match(email):
            return False, "Enter a valid name and email address.", None
        if len(pw or "") < MIN_PW:
            return False, f"Password must be at least {MIN_PW} characters.", None
        if pw != confirm:
            return False, "Passwords do not match.", None
        with self._lock:
            if self._db.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
                return False, "Account already exists - use Sign In.", None
            self._db.execute("INSERT INTO users VALUES (?,?,?,0)", (email, name, hash_password(pw)))
            self._db.commit()
        self._log("SIGN_UP", name, email)
        return True, "", {"email": email, "name": name, "admin": False}

    def login(self, email, pw):
        email = str(email).strip().lower()
        with self._lock:
            if self._locked(email):
                return False, "Too many failed attempts. Try again in 10 minutes.", None
            row = self._db.execute("SELECT name, pw, admin FROM users WHERE email=?", (email,)).fetchone()
        if row and verify_password(pw or "", row[1]):
            self._log("LOGIN", row[0], email)
            return True, "", {"email": email, "name": row[0], "admin": bool(row[2])}
        with self._lock:
            self._fails.setdefault(email, []).append(time.time())
        hash_password("x")     # keep timing similar for unknown emails
        return False, "Invalid email or password.", None

    def guest(self):
        self._log("GUEST_PASS", "Guest", "guest@preview")
        return {"email": "guest@preview", "name": "Guest", "admin": False}

    def logs(self, session) -> pd.DataFrame:
        if not session or not session.get("admin"):
            raise PermissionError("admin only")
        with self._lock:
            rows = self._db.execute("SELECT ts, event, name, email FROM access_log ORDER BY rowid DESC LIMIT 1000").fetchall()
        return pd.DataFrame(rows, columns=["Timestamp", "Event", "Name", "Email"])


if __name__ == "__main__":
    pw = sys.argv[1] if len(sys.argv) > 1 else secrets.token_urlsafe(12)
    print("Password :", pw)
    print("ADMIN_PASSWORD_HASH =", hash_password(pw))
