"""Local user reference helper for Database-per-Service microservices."""
from typing import Any, Dict


def ensure_user_shadow(db: Any, claims: Dict[str, Any]) -> int:
    """Ensure local user reference row exists for FK integrity in isolated service DBs."""
    uid = int(claims["user_id"])
    full_name = claims.get("full_name") or f"User {uid}"
    username = f"uid_{uid}"
    with db.get_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            "INSERT OR IGNORE INTO users (id, username, full_name, email) VALUES (?, ?, ?, ?)",
            (uid, username, full_name, claims.get("email") or None),
        )
        conn.commit()
    return uid
