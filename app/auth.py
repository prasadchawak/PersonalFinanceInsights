"""Sign-in for server mode. Standard library only.

* One password for the server, stored as a scrypt hash in data/server.db (never the password itself).
  Set or change it on the server with:  python -m app password
* Signing in creates a session: a random 256-bit token in an HttpOnly cookie; only its SHA-256 is
  stored. Sessions expire after IDLE_DAYS without use, or MAX_DAYS in all, and can be signed out
  from the Signed-in devices page.
* Failed sign-ins are limited per address: after MAX_FAILS within FAIL_WINDOW, that address must wait.

data/server.db holds only this: the password hash, sessions and recent failed attempts. No finances.
"""
import hashlib
import hmac
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

COOKIE = "pfi_session"
IDLE_DAYS = 14
MAX_DAYS = 90
MAX_FAILS = 5
FAIL_WINDOW = timedelta(minutes=15)
MIN_LENGTH = 10
_SCRYPT = {"n": 2 ** 15, "r": 8, "p": 1}

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    ip TEXT,
    user_agent TEXT
);
CREATE TABLE IF NOT EXISTS failed_logins (ip TEXT NOT NULL, at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_failed ON failed_logins(ip, at);
"""


def _path() -> Path:
    from . import db
    return db.DATA_DIR / "server.db"


def connect() -> sqlite3.Connection:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(p, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------- password

def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, maxmem=64 * 1024 * 1024, dklen=32, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${salt.hex()}${h.hex()}"


def _check(pw: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, h = stored.split("$")
        if algo != "scrypt":
            return False
        got = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p),
                             maxmem=64 * 1024 * 1024, dklen=len(h) // 2)
        return hmac.compare_digest(got.hex(), h)
    except (ValueError, TypeError):
        return False


def password_set() -> bool:
    with connect() as c:
        return c.execute("SELECT 1 FROM settings WHERE key = 'password'").fetchone() is not None


def set_password(pw: str) -> None:
    if len(pw) < MIN_LENGTH:
        raise ValueError(f"Use at least {MIN_LENGTH} characters.")
    c = connect()
    try:
        c.execute("INSERT INTO settings(key, value) VALUES ('password', ?) "
                  "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (hash_password(pw),))
        c.execute("DELETE FROM sessions")          # changing the password signs everyone out
    finally:
        c.close()


def verify_password(pw: str) -> bool:
    c = connect()
    try:
        r = c.execute("SELECT value FROM settings WHERE key = 'password'").fetchone()
    finally:
        c.close()
    if not r:
        return False
    return _check(pw, r[0])


# ---------------------------------------------------------------- rate limiting

def locked_out(ip: str) -> int:
    """Seconds this address must wait before trying again (0 = may try)."""
    c = connect()
    try:
        since = _iso(_now() - FAIL_WINDOW)
        c.execute("DELETE FROM failed_logins WHERE at < ?", (since,))
        rows = c.execute("SELECT at FROM failed_logins WHERE ip = ? ORDER BY at", (ip,)).fetchall()
    finally:
        c.close()
    if len(rows) < MAX_FAILS:
        return 0
    wait = (_parse(rows[-MAX_FAILS]["at"]) + FAIL_WINDOW - _now()).total_seconds()
    return max(1, int(wait))


def record_failure(ip: str) -> None:
    c = connect()
    try:
        c.execute("INSERT INTO failed_logins(ip, at) VALUES (?, ?)", (ip, _iso(_now())))
    finally:
        c.close()


def clear_failures(ip: str) -> None:
    c = connect()
    try:
        c.execute("DELETE FROM failed_logins WHERE ip = ?", (ip,))
    finally:
        c.close()


# ---------------------------------------------------------------- sessions

def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(ip: str, user_agent: str) -> str:
    token = secrets.token_urlsafe(32)
    now = _iso(_now())
    c = connect()
    try:
        c.execute("INSERT INTO sessions(token_hash, created_at, last_seen, ip, user_agent) VALUES (?,?,?,?,?)",
                  (_h(token), now, now, ip, (user_agent or "")[:300]))
    finally:
        c.close()
    return token


def check_session(token: str | None, ip: str) -> int | None:
    """Session id if the token is valid (and refreshes last_seen), else None."""
    if not token:
        return None
    c = connect()
    try:
        r = c.execute("SELECT id, created_at, last_seen FROM sessions WHERE token_hash = ?", (_h(token),)).fetchone()
        if not r:
            return None
        now = _now()
        if now - _parse(r["last_seen"]) > timedelta(days=IDLE_DAYS) or \
                now - _parse(r["created_at"]) > timedelta(days=MAX_DAYS):
            c.execute("DELETE FROM sessions WHERE id = ?", (r["id"],))
            return None
        if now - _parse(r["last_seen"]) > timedelta(minutes=5):   # don't write on every request
            c.execute("UPDATE sessions SET last_seen = ?, ip = ? WHERE id = ?", (_iso(now), ip, r["id"]))
        return r["id"]
    finally:
        c.close()


def end_session(session_id: int) -> None:
    c = connect()
    try:
        c.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
    finally:
        c.close()


def end_other_sessions(keep_id: int) -> int:
    c = connect()
    try:
        return c.execute("DELETE FROM sessions WHERE id != ?", (keep_id,)).rowcount
    finally:
        c.close()


def sessions() -> list[dict]:
    c = connect()
    try:
        return [dict(r) for r in c.execute("SELECT id, created_at, last_seen, ip, user_agent FROM sessions"
                                           " ORDER BY last_seen DESC")]
    finally:
        c.close()


def describe_agent(ua: str) -> str:
    """'Safari on iPhone' style label from a User-Agent, for the devices list."""
    ua = ua or ""
    device = next((d for k, d in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"),
                                  ("Windows", "Windows"), ("Macintosh", "Mac"), ("Linux", "Linux")) if k in ua), "")
    browser = next((b for k, b in (("Edg/", "Edge"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"),
                                   ("Safari/", "Safari")) if k in ua), "Browser")
    return f"{browser} on {device}" if device else (browser if ua else "Unknown")
