"""
RFC 7519 HS256 JWT Authentication & Password Hashing helpers for Ví Xinh Microservices.
Zero external JWT dependencies required — standard HMAC-SHA256 compatible with jwt.io & Postman.
"""
import base64
import hashlib
import hmac
import json
import os
import time
from functools import wraps
from typing import Any, Dict, Optional

from flask import g, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

JWT_SECRET = os.environ.get("JWT_SECRET", "vixinh-sosd-2026-super-secret-key-change-in-prod")
JWT_EXP_SECONDS = int(os.environ.get("JWT_EXP_SECONDS", "86400"))  # 24 hours


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def hash_password(password: str) -> str:
    return generate_password_hash(password)


def verify_password(password: str, stored_hash: Optional[str]) -> bool:
    if not stored_hash:
        return False
    # Support both werkzeug hashed passwords and legacy seeded plain-text passwords
    if stored_hash.startswith(("pbkdf2:", "scrypt:")):
        return check_password_hash(stored_hash, password)
    return hmac.compare_digest(stored_hash, password)


def create_access_token(
    user_id: int,
    email: Optional[str] = None,
    full_name: Optional[str] = None,
    role: str = "user",
    expires_in: Optional[int] = None,
) -> str:
    now = int(time.time())
    exp = now + (expires_in if expires_in is not None else JWT_EXP_SECONDS)
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": str(user_id),
        "user_id": int(user_id),
        "email": email or "",
        "full_name": full_name or "",
        "role": role,
        "iat": now,
        "exp": exp,
        "iss": "vixinh-auth-service",
    }
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(JWT_SECRET.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> Dict[str, Any]:
    parts = token.strip().split(".")
    if len(parts) != 3:
        raise ValueError("Invalid JWT structure")
    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(JWT_SECRET.encode("utf-8"), signing_input, hashlib.sha256).digest()
    actual_sig = _b64url_decode(sig_b64)
    if not hmac.compare_digest(expected_sig, actual_sig):
        raise ValueError("Invalid JWT signature")

    payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    exp = payload.get("exp")
    if exp is not None and int(time.time()) > int(exp):
        raise ValueError("JWT token has expired")
    return payload


def extract_bearer_token() -> Optional[str]:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return None


def jwt_required(fn):
    """Flask route decorator enforcing valid Bearer JWT."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        token = extract_bearer_token()
        if not token:
            return jsonify({
                "error": "Thiếu Bearer JWT Token trong header Authorization",
                "error_code": "missing_token",
            }), 401
        try:
            claims = decode_access_token(token)
        except ValueError as exc:
            return jsonify({
                "error": f"Token không hợp lệ hoặc đã hết hạn: {exc}",
                "error_code": "invalid_token",
            }), 401
        g.current_user = claims
        g.jwt_token = token
        return fn(*args, **kwargs)
    return wrapper
