"""
Service 1: Auth & User Service (Port 8001)
Phụ trách: Lê Ngọc Duy
Chức năng: Đăng ký, Đăng nhập, OTP Email SMTP, Đổi mật khẩu, Cấp & xác thực JWT Token, Quản lý hồ sơ người dùng.
"""
import os
import random
import sys
import time
from pathlib import Path

import requests
from flask import Flask, g, jsonify, request
from flask_cors import CORS

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from services.common import PHASE1_DIR  # noqa: E402
from services.common.jwt_auth import (  # noqa: E402
    create_access_token,
    decode_access_token,
    extract_bearer_token,
    hash_password,
    jwt_required,
    verify_password,
)
from services.common.openapi_helper import register_openapi_routes  # noqa: E402

if str(PHASE1_DIR) not in sys.path:
    sys.path.insert(0, str(PHASE1_DIR))

from backend.core.email_service import is_smtp_configured, is_valid_email, send_otp_email  # noqa: E402
from backend.database.db_manager import DatabaseManager  # noqa: E402

SERVICE_PORT = int(os.environ.get("PORT", "8001"))
DEFAULT_DB_PATH = ROOT_DIR / "data" / "services" / "auth_service.sqlite3"
DEFAULT_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
AUTH_DB_PATH = Path(os.environ.get("AUTH_DB_PATH", str(DEFAULT_DB_PATH)))
AUTH_DATABASE_URL = os.environ.get("AUTH_DATABASE_URL", "")
OTP_TTL_SECONDS = 300

db = DatabaseManager(AUTH_DB_PATH, seed_demo=False, database_url=AUTH_DATABASE_URL or None)
OTP_STORE = {}

app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}})


def _normalize_contact(c: str) -> str:
    raw = c.strip().lower()
    if "@" in raw:
        return raw
    return raw.replace(" ", "").replace("-", "").replace(".", "")


def _sanitize_user(user: dict) -> dict:
    if not user:
        return {}
    clean = dict(user)
    clean.pop("password_hash", None)
    return clean


def _issue_auth_payload(user: dict, message: str) -> dict:
    safe_user = _sanitize_user(user)
    token = create_access_token(
        user_id=safe_user["id"],
        email=safe_user.get("email") or safe_user.get("phone"),
        full_name=safe_user.get("full_name"),
    )
    return {
        "success": True,
        "access_token": token,
        "token_type": "Bearer",
        "user": safe_user,
        "message": message,
    }


@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "service": "auth-service",
        "status": "healthy",
        "port": SERVICE_PORT,
        "smtp_configured": is_smtp_configured(),
        "database": "postgresql" if db.is_postgres else str(AUTH_DB_PATH.name),
    })


@app.route("/api/auth/register", methods=["POST"])
def register():
    data = request.json or {}
    full_name = data.get("full_name", "").strip()
    email = data.get("email", "").strip() or None
    phone = data.get("phone", "").strip() or None
    password = data.get("password", "").strip()

    if not full_name:
        return jsonify({"error": "Vui lòng nhập họ và tên"}), 400
    if not email and not phone:
        return jsonify({"error": "Vui lòng cung cấp ít nhất Email hoặc Số điện thoại"}), 400
    if not password or len(password) < 6:
        return jsonify({"error": "Mật khẩu phải có ít nhất 6 ký tự"}), 400

    if email and db.get_user_by_contact(email):
        return jsonify({"error": "Email này đã được đăng ký. Vui lòng Đăng nhập."}), 409
    if phone and db.get_user_by_contact(phone):
        return jsonify({"error": "Số điện thoại này đã được đăng ký. Vui lòng Đăng nhập."}), 409

    user = db.register_user(
        full_name=full_name,
        email=email,
        phone=phone,
        password=hash_password(password),
    )
    return jsonify(_issue_auth_payload(user, "Đăng ký tài khoản thành công!")), 201


@app.route("/api/auth/login", methods=["POST"])
def login():
    data = request.json or {}
    identifier = data.get("identifier", "").strip()
    password = data.get("password", "").strip()

    if not identifier:
        return jsonify({"error": "Vui lòng nhập Email hoặc Số điện thoại"}), 400
    if not password:
        return jsonify({"error": "Vui lòng nhập mật khẩu"}), 400

    user = db.get_user_by_contact(identifier)
    if not user:
        return jsonify({"error": "Tài khoản chưa được đăng ký trong hệ thống."}), 404
    if not verify_password(password, user.get("password_hash")):
        return jsonify({"error": "Mật khẩu không chính xác."}), 401

    return jsonify(_issue_auth_payload(user, f"Đăng nhập thành công: {user.get('full_name', identifier)}"))


@app.route("/api/auth/otp/send", methods=["POST"])
def send_otp():
    data = request.json or {}
    contact = data.get("contact", "").strip()
    purpose = data.get("purpose", "login")
    if not contact:
        return jsonify({"error": "Vui lòng nhập địa chỉ Gmail/Email nhận mã OTP"}), 400

    norm_key = _normalize_contact(contact)
    user_name = "Bạn"
    target_email = contact.strip().lower() if is_valid_email(contact) else ""

    if purpose == "reset":
        user = db.get_user_by_contact(contact)
        if not user:
            return jsonify({"error": "Không tìm thấy tài khoản gắn với Email hoặc SĐT này."}), 404
        user_name = user.get("full_name") or user.get("username") or "Bạn"
        if not target_email:
            target_email = (user.get("email") or "").strip().lower()

    if not is_valid_email(target_email):
        return jsonify({
            "error": "Hệ thống chỉ hỗ trợ gửi mã OTP thật qua Gmail/Email. Vui lòng nhập địa chỉ Email hợp lệ."
        }), 400

    otp_code = f"{random.randint(100000, 999999)}"
    email_res = send_otp_email(to_email=target_email, otp_code=otp_code, user_name=user_name, purpose=purpose)
    if not email_res.get("sent"):
        reason = email_res.get("reason")
        status_code = 503 if reason in ("no_credentials", "invalid_smtp_user") else 502
        return jsonify({
            "error": email_res.get("message") or "Không thể gửi mã OTP qua Gmail. Vui lòng thử lại sau."
        }), status_code

    db.save_otp(norm_key, otp_code, ttl_seconds=OTP_TTL_SECONDS, purpose=purpose)
    if target_email != norm_key:
        db.save_otp(target_email, otp_code, ttl_seconds=OTP_TTL_SECONDS, purpose=purpose)

    return jsonify({
        "success": True,
        "real_email_sent": True,
        "channel": "Email",
        "contact": target_email,
        "expires_in": OTP_TTL_SECONDS,
        "message": f"Mã OTP đã được gửi đến {target_email}. Vui lòng kiểm tra hộp thư (kể cả mục Spam).",
    })


@app.route("/api/auth/otp/verify", methods=["POST"])
def verify_otp():
    data = request.json or {}
    contact = data.get("contact", "").strip()
    otp = data.get("otp", "").strip()
    full_name = data.get("full_name", "").strip()

    if not contact or not otp:
        return jsonify({"error": "Thiếu thông tin xác thực OTP"}), 400

    norm_key = _normalize_contact(contact)
    if not db.verify_and_consume_otp(norm_key, otp):
        return jsonify({"error": "Mã OTP không chính xác hoặc đã hết hạn"}), 400

    user = db.get_user_by_contact(contact)
    if not user:
        is_email = "@" in contact
        user = db.register_user(
            full_name=full_name or "Người dùng Ví Xinh",
            email=contact if is_email else None,
            phone=contact if not is_email else None,
            password=hash_password(f"otp_{random.randint(100000, 999999)}"),
        )

    return jsonify(_issue_auth_payload(user, "Xác thực OTP thành công!"))


@app.route("/api/auth/reset-password", methods=["POST"])
def reset_password():
    data = request.json or {}
    contact = data.get("contact", "").strip()
    otp = data.get("otp", "").strip()
    new_password = data.get("new_password", "").strip()

    if not contact or not otp or not new_password:
        return jsonify({"error": "Vui lòng nhập đủ thông tin và mật khẩu mới"}), 400
    if len(new_password) < 6:
        return jsonify({"error": "Mật khẩu mới phải có ít nhất 6 ký tự"}), 400

    norm_key = _normalize_contact(contact)
    if not db.verify_and_consume_otp(norm_key, otp):
        return jsonify({"error": "Mã OTP không chính xác hoặc đã hết hạn!"}), 400

    user = db.get_user_by_contact(contact)
    if not user:
        return jsonify({"error": "Không tìm thấy tài khoản với Email hoặc SĐT này!"}), 404

    with db.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(new_password), user["id"]))
        conn.commit()

    updated = db.get_user(user["id"])
    return jsonify(_issue_auth_payload(updated, "Đổi mật khẩu thành công!"))


@app.route("/api/auth/google/config", methods=["GET"])
def google_auth_config():
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip().strip('"').strip("'")
    return jsonify({
        "enabled": bool(client_id),
        "client_id": client_id,
    })


@app.route("/api/auth/google", methods=["POST"])
def google_auth_login():
    data = request.json or {}
    credential = (data.get("credential") or "").strip()
    if not credential:
        return jsonify({"error": "Thiếu Google credential token"}), 400

    expected_client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip().strip('"').strip("'")
    if not expected_client_id:
        return jsonify({"error": "Hệ thống chưa cấu hình GOOGLE_CLIENT_ID trong .env"}), 503

    try:
        resp = requests.get(
            "https://oauth2.googleapis.com/tokeninfo",
            params={"id_token": credential},
            timeout=8,
        )
        if not resp.ok:
            return jsonify({"error": "Token Google không hợp lệ hoặc đã hết hạn"}), 401
        info = resp.json()
    except Exception:
        return jsonify({"error": "Không thể kết nối Google để xác thực tài khoản"}), 502

    if info.get("aud") != expected_client_id:
        return jsonify({"error": "Google Client ID không khớp với cấu hình hệ thống"}), 401

    email_verified = str(info.get("email_verified", "")).lower() == "true"
    email = (info.get("email") or "").strip().lower()
    if not email or not email_verified:
        return jsonify({"error": "Tài khoản Google chưa xác minh email"}), 401

    full_name = (info.get("name") or email.split("@")[0]).strip()
    picture = (info.get("picture") or "").strip()

    user = db.get_user_by_contact(email)
    if not user:
        user = db.register_user(
            full_name=full_name,
            email=email,
            phone=None,
            password=hash_password(f"google_{random.randint(100000, 999999)}"),
        )
    if picture:
        db.update_user(user["id"], {"avatar_url": picture})
        user = db.get_user(user["id"])

    return jsonify(_issue_auth_payload(user, f"Đăng nhập Google thành công: {user.get('full_name', email)}"))


@app.route("/api/auth/verify", methods=["GET"])
def verify_jwt_endpoint():
    token = extract_bearer_token()
    if not token:
        return jsonify({"valid": False, "error": "Missing Bearer token"}), 401
    try:
        claims = decode_access_token(token)
        return jsonify({"valid": True, "claims": claims})
    except ValueError as exc:
        return jsonify({"valid": False, "error": str(exc)}), 401


@app.route("/api/users/me", methods=["GET", "PUT"])
@jwt_required
def current_user_profile():
    uid = int(g.current_user["user_id"])
    if request.method == "PUT":
        data = request.json or {}
        db.update_user(uid, data)
    user = db.get_user(uid)
    if not user:
        return jsonify({"error": "Không tìm thấy người dùng"}), 404
    return jsonify(_sanitize_user(user))


@app.route("/api/users/<int:user_id>", methods=["GET", "PUT"])
@jwt_required
def user_detail(user_id):
    if int(g.current_user["user_id"]) != user_id:
        return jsonify({"error": "Không có quyền truy cập hồ sơ người dùng khác"}), 403
    if request.method == "PUT":
        db.update_user(user_id, request.json or {})
    user = db.get_user(user_id)
    if not user:
        return jsonify({"error": "Không tìm thấy người dùng"}), 404
    return jsonify(_sanitize_user(user))


AUTH_OPENAPI_PATHS = {
    "/health": {
        "get": {"tags": ["Auth Service"], "summary": "Kiểm tra trạng thái Auth Service", "responses": {"200": {"description": "OK"}}}
    },
    "/api/auth/register": {
        "post": {
            "tags": ["Auth"],
            "summary": "Đăng ký tài khoản mới và nhận JWT Token",
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {
                            "type": "object",
                            "required": ["full_name", "password"],
                            "properties": {
                                "full_name": {"type": "string", "example": "Nguyễn Văn A"},
                                "email": {"type": "string", "example": "user@example.com"},
                                "phone": {"type": "string", "example": "0912345678"},
                                "password": {"type": "string", "example": "123456"},
                            },
                        }
                    }
                },
            },
            "responses": {"201": {"description": "Đăng ký thành công, trả về access_token JWT"}, "409": {"description": "Email/SĐT đã tồn tại"}},
        }
    },
    "/api/auth/login": {
        "post": {
            "tags": ["Auth"],
            "summary": "Đăng nhập bằng Email/SĐT để nhận JWT Access Token",
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {
                            "type": "object",
                            "required": ["identifier", "password"],
                            "properties": {
                                "identifier": {"type": "string", "example": "user@example.com"},
                                "password": {"type": "string", "example": "123456"},
                            },
                        }
                    }
                },
            },
            "responses": {"200": {"description": "Đăng nhập thành công, trả về access_token JWT"}, "401": {"description": "Sai mật khẩu"}},
        }
    },
    "/api/auth/otp/send": {
        "post": {
            "tags": ["OTP"],
            "summary": "Gửi mã OTP 6 số qua Gmail SMTP",
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {
                            "type": "object",
                            "required": ["contact"],
                            "properties": {
                                "contact": {"type": "string", "example": "user@example.com"},
                                "purpose": {"type": "string", "enum": ["login", "reset"]},
                            },
                        }
                    }
                },
            },
            "responses": {"200": {"description": "Đã gửi OTP"}},
        }
    },
    "/api/auth/otp/verify": {
        "post": {
            "tags": ["OTP"],
            "summary": "Xác thực OTP và nhận JWT Token",
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {
                            "type": "object",
                            "required": ["contact", "otp"],
                            "properties": {
                                "contact": {"type": "string"},
                                "otp": {"type": "string"},
                                "full_name": {"type": "string"},
                            },
                        }
                    }
                },
            },
            "responses": {"200": {"description": "Xác thực thành công"}},
        }
    },
    "/api/auth/reset-password": {
        "post": {
            "tags": ["OTP"],
            "summary": "Đặt lại mật khẩu mới bằng OTP",
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {
                            "type": "object",
                            "required": ["contact", "otp", "new_password"],
                            "properties": {
                                "contact": {"type": "string"},
                                "otp": {"type": "string"},
                                "new_password": {"type": "string"},
                            },
                        }
                    }
                },
            },
            "responses": {"200": {"description": "Đổi mật khẩu thành công"}},
        }
    },
    "/api/auth/verify": {
        "get": {
            "tags": ["Auth"],
            "summary": "Kiểm tra tính hợp lệ của JWT Bearer Token",
            "security": [{"BearerAuth": []}],
            "responses": {"200": {"description": "Token hợp lệ"}, "401": {"description": "Token thiếu hoặc hết hạn"}},
        }
    },
    "/api/users/me": {
        "get": {"tags": ["Users"], "summary": "Lấy hồ sơ người dùng hiện tại (JWT)", "security": [{"BearerAuth": []}], "responses": {"200": {"description": "Thông tin user"}, "401": {"description": "Chưa xác thực"}}},
        "put": {
            "tags": ["Users"],
            "summary": "Cập nhật hồ sơ người dùng hiện tại (JWT)",
            "security": [{"BearerAuth": []}],
            "requestBody": {"content": {"application/json": {"schema": {"type": "object", "properties": {"full_name": {"type": "string"}, "phone": {"type": "string"}}}}}},
            "responses": {"200": {"description": "Đã cập nhật"}},
        },
    },
}

register_openapi_routes(
    app,
    title="Ví Xinh - Auth & User Service",
    version="1.0.0",
    description="Microservice 1: Xác thực tài khoản, gửi OTP Gmail SMTP, phát hành & kiểm định JWT Token.",
    paths=AUTH_OPENAPI_PATHS,
    tags=[{"name": "Auth"}, {"name": "OTP"}, {"name": "Users"}],
)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=SERVICE_PORT, debug=False)
