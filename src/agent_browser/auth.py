from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from typing import Any

from .database import connect, ensure_db, utc_now

KEY_PREFIX = "ab_"
DEFAULT_KEY_BYTES = 32


@dataclass(slots=True)
class ApiKeyRecord:
    id: str
    name: str
    owner: str | None
    scopes: list[str]
    created_at: str
    last_used_at: str | None


def generate_api_key() -> str:
    return KEY_PREFIX + secrets.token_urlsafe(DEFAULT_KEY_BYTES)


def hash_api_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def create_api_key(name: str, scopes: list[str], owner: str | None = None) -> dict[str, Any]:
    normalized_scopes = normalize_scopes(scopes)
    if not normalized_scopes:
        raise ValueError("api key requires at least one scope")

    api_key = generate_api_key()
    key_hash = hash_api_key(api_key)
    now = utc_now()
    key_id = secrets.token_hex(8)
    with ensure_db(connect()) as conn:
        conn.execute(
            """
            INSERT INTO api_keys(id, name, owner, key_hash, scopes_json, created_at, last_used_at, revoked_at)
            VALUES (?, ?, ?, ?, ?, ?, NULL, NULL)
            """,
            (key_id, name, owner, key_hash, json.dumps(normalized_scopes, ensure_ascii=False), now),
        )
        conn.commit()
    return {
        "id": key_id,
        "name": name,
        "owner": owner,
        "scopes": normalized_scopes,
        "api_key": api_key,
        "created_at": now,
    }


def verify_api_key(api_key: str | None, required_scope: str | None = None) -> ApiKeyRecord | None:
    if not api_key:
        return None
    candidate_hash = hash_api_key(api_key.strip())
    with ensure_db(connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM api_keys WHERE revoked_at IS NULL",
        ).fetchall()
        for row in rows:
            if not hmac.compare_digest(str(row["key_hash"]), candidate_hash):
                continue
            scopes = json.loads(row["scopes_json"] or "[]")
            if required_scope and not scope_allows(scopes, required_scope):
                return None
            now = utc_now()
            conn.execute("UPDATE api_keys SET last_used_at = ? WHERE id = ?", (now, row["id"]))
            conn.commit()
            return ApiKeyRecord(
                id=row["id"],
                name=row["name"],
                owner=row["owner"],
                scopes=scopes,
                created_at=row["created_at"],
                last_used_at=now,
            )
    return None


def list_api_keys(include_revoked: bool = False) -> list[dict[str, Any]]:
    where = "" if include_revoked else " WHERE revoked_at IS NULL"
    with ensure_db(connect()) as conn:
        rows = conn.execute(f"SELECT * FROM api_keys{where} ORDER BY created_at DESC").fetchall()
    return [api_key_from_row(row) for row in rows]


def revoke_api_key(key_id: str) -> bool:
    now = utc_now()
    with ensure_db(connect()) as conn:
        cursor = conn.execute(
            "UPDATE api_keys SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
            (now, key_id),
        )
        conn.commit()
    return cursor.rowcount > 0


def scope_allows(scopes: list[str], required_scope: str) -> bool:
    return "*" in scopes or required_scope in scopes


def normalize_scopes(scopes: list[str]) -> list[str]:
    return sorted({scope.strip().casefold() for scope in scopes if scope and scope.strip()})


def api_key_from_row(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "owner": row["owner"],
        "scopes": json.loads(row["scopes_json"] or "[]"),
        "created_at": row["created_at"],
        "last_used_at": row["last_used_at"],
        "revoked_at": row["revoked_at"],
    }
