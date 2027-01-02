"""User authentication: per-user API keys, encrypted Coop cookies, session isolation.

AAA + CIA design:
- Authentication: MCP-API-Key header looked up against hashed per-user keys (PBKDF2).
- Authorization: each authenticated user gets their own CoopAsyncClient with their own
  decrypted session cookie — User A can never send User B's cookie to Coop.
- Accounting: audit log of register/login actions per user.
- Confidentiality: Coop cookies are Fernet-encrypted at rest (COOP_ENCRYPTION_KEY from env,
  never stored in the DB). Plaintext cookie exists only in memory during a single request.
- Integrity: secrets.compare_digest for all key/cookie comparisons.
- Availability: /healthz and /ui remain exempt from auth.
"""

from __future__ import annotations

import base64
import contextvars
import hashlib
import json
import os
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from cryptography.fernet import Fernet

from .config import ENCRYPTION_KEY, USERS_DB_PATH

if TYPE_CHECKING:
    from .coop_api import CoopAsyncClient


# ---------------------------------------------------------------------------
# ContextVars — per-request user/client isolation (async-safe, no cross-talk)
# ---------------------------------------------------------------------------

_current_user: contextvars.ContextVar[dict | None] = contextvars.ContextVar("current_user", default=None)
_current_client: contextvars.ContextVar["CoopAsyncClient | None"] = contextvars.ContextVar("current_client", default=None)


def get_current_user() -> dict | None:
    """Return the authenticated user for the current async context (request)."""
    return _current_user.get()


def set_current_user(user: dict | None):
    """Bind a user to the current async context. Returns a reset token."""
    return _current_user.set(user)


def reset_current_user(token) -> None:
    _current_user.reset(token)


def get_current_client() -> "CoopAsyncClient | None":
    return _current_client.get()


def set_current_client(client: "CoopAsyncClient | None"):
    return _current_client.set(client)


def reset_current_client(token) -> None:
    _current_client.reset(token)


# ---------------------------------------------------------------------------
# User model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class User:
    id: str
    username: str
    api_key_hash: str
    coop_cookie_encrypted: str | None
    created_at: str


# ---------------------------------------------------------------------------
# Database (SQLite, stdlib)
# ---------------------------------------------------------------------------


def _db_path() -> Path:
    return Path(os.environ.get("COOP_USERS_DB", USERS_DB_PATH))


def _get_db() -> sqlite3.Connection:
    db_path = _db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Create tables if they don't exist (idempotent)."""
    conn = _get_db()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                api_key_hash TEXT NOT NULL,
                coop_cookie_encrypted TEXT,
                created_at TEXT NOT NULL,
                revoked_at TEXT
            );
            CREATE TABLE IF NOT EXISTS audit_log (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                action TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                details TEXT
            );
            """
        )
        # Migration: add revoked_at column to existing databases that lack it.
        cols = [row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()]
        if "revoked_at" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN revoked_at TEXT")
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Crypto helpers
# ---------------------------------------------------------------------------


def _hash_api_key(key: str) -> str:
    """Hash an API key with PBKDF2-HMAC-SHA256 (stdlib, no extra dependency)."""
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", key.encode("utf-8"), salt, 100_000)
    return base64.b64encode(salt + dk).decode("ascii")


def _verify_api_key(key: str, expected_hash: str) -> bool:
    """Verify a plaintext API key against a stored hash (constant-time)."""
    try:
        raw = base64.b64decode(expected_hash.encode("ascii"))
        salt, dk = raw[:16], raw[16:]
        candidate = hashlib.pbkdf2_hmac("sha256", key.encode("utf-8"), salt, 100_000)
        return secrets.compare_digest(candidate, dk)
    except Exception:
        return False


def _fernet() -> Fernet:
    if not ENCRYPTION_KEY:
        raise RuntimeError('COOP_ENCRYPTION_KEY is not set — required for encrypted cookie storage. Generate one: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"')
    key = ENCRYPTION_KEY.encode("ascii") if isinstance(ENCRYPTION_KEY, str) else ENCRYPTION_KEY
    return Fernet(key)


def encrypt_cookie(cookie: str) -> str:
    """Encrypt a Coop session cookie at rest (Confidentiality). Empty -> empty."""
    if not cookie:
        return ""
    return _fernet().encrypt(cookie.encode("utf-8")).decode("ascii")


def decrypt_cookie(encrypted: str | None) -> str:
    """Decrypt a stored cookie. Returns '' when missing or undecryptable."""
    if not encrypted:
        return ""
    try:
        return _fernet().decrypt(encrypted.encode("ascii")).decode("utf-8")
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# User lifecycle
# ---------------------------------------------------------------------------


def create_user(username: str, coop_cookie: str = "") -> tuple[str, str]:
    """Create a new user. Returns (user_id, plaintext_api_key).

    The plaintext API key is shown to the user once at registration and never
    stored in recoverable form — only its PBKDF2 hash is kept.
    """
    init_db()
    api_key = f"sk_coop_{secrets.token_urlsafe(32)}"
    api_key_hash = _hash_api_key(api_key)
    cookie_enc = encrypt_cookie(coop_cookie) if coop_cookie else None
    user_id = secrets.token_hex(16)
    now = datetime.now(timezone.utc).isoformat()

    conn = _get_db()
    try:
        conn.execute(
            "INSERT INTO users (id, username, api_key_hash, coop_cookie_encrypted, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, username, api_key_hash, cookie_enc, now),
        )
        conn.commit()
        _audit(conn, user_id, "register", {"username": username})
    finally:
        conn.close()

    return user_id, api_key


def find_user_by_oauth_sub(sub: str) -> dict | None:
    """Look up a user by OAuth subject identifier (matched against username).

    Returns user dict or None. Used when authenticating via OAuth Bearer
    token — the introspection response's username/sub must match a registered
    user's username.
    """
    init_db()
    conn = _get_db()
    try:
        row = conn.execute(
            "SELECT id, username, api_key_hash, coop_cookie_encrypted, created_at, revoked_at FROM users WHERE username = ? AND revoked_at IS NULL",
            (sub,),
        ).fetchone()
        if not row:
            return None
        return {
            "id": row["id"],
            "username": row["username"],
            "api_key_hash": row["api_key_hash"],
            "coop_cookie_encrypted": row["coop_cookie_encrypted"],
            "created_at": row["created_at"],
        }
    finally:
        conn.close()


def find_user_by_api_key(api_key: str) -> dict | None:
    """Look up a user by API key. Returns user dict or None (Authentication)."""
    init_db()
    conn = _get_db()
    try:
        rows = conn.execute("SELECT id, username, api_key_hash, coop_cookie_encrypted, created_at, revoked_at FROM users WHERE revoked_at IS NULL").fetchall()
        for row in rows:
            if _verify_api_key(api_key, row["api_key_hash"]):
                return {
                    "id": row["id"],
                    "username": row["username"],
                    "api_key_hash": row["api_key_hash"],
                    "coop_cookie_encrypted": row["coop_cookie_encrypted"],
                    "created_at": row["created_at"],
                }
        return None
    finally:
        conn.close()


def get_user_cookie(user_id: str) -> str:
    """Return the decrypted Coop cookie for a user (only within that user's request)."""
    conn = _get_db()
    try:
        row = conn.execute("SELECT coop_cookie_encrypted FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            return ""
        return decrypt_cookie(row["coop_cookie_encrypted"])
    finally:
        conn.close()


def update_user_cookie(user_id: str, new_cookie: str) -> bool:
    """Update a user's encrypted Coop cookie (e.g. after expiry/rotation).

    Returns True on success, False if the user does not exist.
    """
    conn = _get_db()
    try:
        cur = conn.execute(
            "UPDATE users SET coop_cookie_encrypted = ? WHERE id = ?",
            (encrypt_cookie(new_cookie), user_id),
        )
        conn.commit()
        if cur.rowcount == 0:
            return False
        _audit(conn, user_id, "cookie_update", {})
        conn.commit()
        return True
    finally:
        conn.close()


def revoke_user_api_key(user_id: str) -> bool:
    """Revoke a user's API key.

    Sets ``revoked_at`` on the user row so the key can no longer authenticate.
    Returns True on success, False if the user does not exist or is already
    revoked.
    """
    init_db()
    conn = _get_db()
    try:
        cur = conn.execute(
            "UPDATE users SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
            (datetime.now(timezone.utc).isoformat(), user_id),
        )
        conn.commit()
        if cur.rowcount == 0:
            return False
        _audit(conn, user_id, "api_key_revoked", {})
        conn.commit()
        return True
    finally:
        conn.close()


def _audit(conn: sqlite3.Connection, user_id: str, action: str, details: dict[str, Any] | None = None) -> None:
    conn.execute(
        "INSERT INTO audit_log (id, user_id, action, timestamp, details) VALUES (?, ?, ?, ?, ?)",
        (
            secrets.token_hex(16),
            user_id,
            action,
            datetime.now(timezone.utc).isoformat(),
            json.dumps(details or {}),
        ),
    )


# ---------------------------------------------------------------------------
# Admin helpers (hidden admin page)
# ---------------------------------------------------------------------------


def list_users() -> list[dict[str, Any]]:
    """Return all users without sensitive fields (api_key_hash, cookie)."""
    init_db()
    conn = _get_db()
    try:
        rows = conn.execute("SELECT id, username, created_at, revoked_at FROM users ORDER BY created_at").fetchall()
        return [
            {
                "id": row["id"],
                "username": row["username"],
                "created_at": row["created_at"],
                "revoked_at": row["revoked_at"],
            }
            for row in rows
        ]
    finally:
        conn.close()


def remove_user(user_id: str) -> bool:
    """Remove a user and their audit log. Returns True if deleted."""
    conn = _get_db()
    try:
        cur = conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def create_new_api_key(user_id: str) -> str | None:
    """Generate a new API key for a user (revokes the old one).

    Returns the plaintext key (shown once) or None if the user does not exist.
    """
    api_key = f"sk_coop_{secrets.token_urlsafe(32)}"
    api_key_hash = _hash_api_key(api_key)
    conn = _get_db()
    try:
        cur = conn.execute(
            "UPDATE users SET api_key_hash = ?, revoked_at = NULL WHERE id = ?",
            (api_key_hash, user_id),
        )
        conn.commit()
        if cur.rowcount == 0:
            return None
        _audit(conn, user_id, "admin_key_reset", {})
        conn.commit()
        return api_key
    finally:
        conn.close()
