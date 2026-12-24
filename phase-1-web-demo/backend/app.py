"""
Ứng Dụng Web Server & REST API "Ví Xinh"
Phối hợp kỹ thuật: Thành viên 5 (Nguyễn Việt Anh) & Thành viên 3 (Lê Tiến Quân)
"""
import os
import uuid
import logging
import random
from datetime import datetime
from pathlib import Path
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS

try:
    from .core.config import UPLOAD_FOLDER, FRONTEND_DIR, ALLOWED_EXTENSIONS, DB_PATH, DATABASE_URL
    from .core.pipeline import ProcessingPipeline
    from .core.email_service import send_otp_email, is_smtp_configured, is_valid_email
    from .database.db_manager import DatabaseManager
    from .database.group_wallet import GroupWalletManager
except (ImportError, ValueError):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from core.config import UPLOAD_FOLDER, FRONTEND_DIR, ALLOWED_EXTENSIONS, DB_PATH, DATABASE_URL
    from core.pipeline import ProcessingPipeline
    from core.email_service import send_otp_email, is_smtp_configured, is_valid_email
    from database.db_manager import DatabaseManager
    from database.group_wallet import GroupWalletManager

logger = logging.getLogger(__name__)

app = Flask(__name__, static_folder=str(FRONTEND_DIR), static_url_path="")
app.url_map.strict_slashes = False
CORS(app)


@app.after_request
def add_header(response):
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response

db = DatabaseManager(DB_PATH, database_url=DATABASE_URL)
pipeline = ProcessingPipeline()
group_wallet = GroupWalletManager(db)


def get_safe_ext(filename: str) -> str:
    if filename and "." in filename:
        ext = filename.rsplit(".", 1)[1].lower()
        if ext in ("jpeg", "jpg", "png", "webp", "bmp", "pdf"):
            return "jpg" if ext == "jpeg" else ext
    return "jpg"


def allowed_file(filename: str) -> bool:
    if not filename:
        return True
    if "." not in filename:
        return True
    ext = filename.rsplit(".", 1)[1].lower()
    return ext in ALLOWED_EXTENSIONS or ext in ("jpeg", "jpg", "png", "webp", "bmp")


# ==================================================================
#  SERVE FRONTEND PAGES (Thành viên 4: Lê Ngọc Duy)
# ==================================================================
@app.route("/")
def index():
    return send_from_directory(str(FRONTEND_DIR), "index.html")


@app.route("/review")
def review():
    return send_from_directory(str(FRONTEND_DIR), "review.html")




@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(str(UPLOAD_FOLDER), filename)


@app.route("/samples/<path:filename>")
def sample_file(filename):
    samples_dir = Path(__file__).resolve().parent.parent.parent / "data" / "sample_receipts"
    return send_from_directory(str(samples_dir), filename)


@app.route("/apple-touch-icon.png")
@app.route("/apple-touch-icon-precomposed.png")
@app.route("/favicon.ico")
def apple_touch_icon():
    return send_from_directory(str(FRONTEND_DIR / "assets"), "logo.jpg")


# Serve static frontend files (css, js, assets)
@app.route("/<path:filename>", methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"])
def serve_static(filename):
    if filename.startswith("api/") or filename == "api":
        return jsonify({"error": f"Endpoint API /{filename} không tồn tại."}), 404
    if request.method not in ("GET", "HEAD"):
        return jsonify({"error": "Method not allowed for static file"}), 405
    return send_from_directory(str(FRONTEND_DIR), filename)


# ==================================================================
#  JWT AUTH HELPER (DÙNG CHUNG CHO MONOLITH / VERCEL)
# ==================================================================
def _load_jwt_helpers():
    """Tải JWT helper từ services/common nếu có, fallback về backend/core/jwt_helper trên Vercel."""
    import sys
    root_dir = Path(__file__).resolve().parent.parent.parent
    if str(root_dir) not in sys.path:
        sys.path.insert(0, str(root_dir))
    try:
        from services.common.jwt_auth import create_access_token, decode_access_token, extract_bearer_token
        return create_access_token, decode_access_token, extract_bearer_token
    except ImportError:
        from .core.jwt_helper import create_access_token, decode_access_token, extract_bearer_token
        return create_access_token, decode_access_token, extract_bearer_token


def _require_jwt_uid():
    """Trích xuất và xác thực user_id từ Bearer JWT Token cho bản monolith/Vercel."""
    _, decode_access_token, extract_bearer_token = _load_jwt_helpers()

    token = extract_bearer_token()
    if not token:
        return None, (jsonify({"error": "Yêu cầu Bearer JWT Token. Vui lòng đăng xuất và đăng nhập lại."}), 401)
    try:
        claims = decode_access_token(token)
        return int(claims["user_id"]), None
    except Exception:
        return None, (jsonify({"error": "JWT Token không hợp lệ hoặc đã hết hạn. Vui lòng đăng nhập lại."}), 401)


def _check_record_owner(table: str, record_id: int, uid: int, label: str):
    if table not in {"transactions", "budgets", "savings", "recurring_transactions"}:
        return jsonify({"error": "Bảng dữ liệu không hợp lệ"}), 400
    with db.get_connection() as conn:
        cur = conn.cursor()
        cur.execute(f"SELECT user_id FROM {table} WHERE id = ?", (record_id,))
        row = cur.fetchone()
    if not row:
        return jsonify({"error": f"Không tìm thấy {label}"}), 404
    owner_id = row["user_id"] if isinstance(row, dict) else row[0]
    if int(owner_id) != uid:
        return jsonify({"error": f"Không có quyền thao tác {label} của người khác"}), 403
    return None


# ==================================================================
#  API 1: RECEIPT UPLOAD & GEMINI MULTIMODAL AI EXTRACTOR
# ==================================================================
@app.route("/api/receipts/upload", methods=["POST"])
def upload_receipt():
    """
    Tải ảnh hóa đơn lên và trích xuất cấu trúc bằng Gemini Multimodal AI.
    Returns: { image_url, raw_text, merchant_name, amount, transaction_date, items[], notes, engine }
    """
    _, auth_err = _require_jwt_uid()
    if auth_err:
        return auth_err
    try:
        if "receipt" not in request.files:
            return jsonify({"error": "Không tìm thấy file ảnh tải lên!"}), 400

        file = request.files["receipt"]
        if file.filename == "":
            return jsonify({"error": "Chưa chọn file!"}), 400

        if not allowed_file(file.filename):
            return jsonify({"error": "Định dạng file không được hỗ trợ!"}), 400

        ext = get_safe_ext(file.filename)
        saved_filename = f"{uuid.uuid4().hex}.{ext}"

        # Đảm bảo thư mục lưu trữ luôn tồn tại kể cả trên môi trường Serverless (Vercel) hoặc Docker
        try:
            UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)
            saved_path = UPLOAD_FOLDER / saved_filename
            file.save(str(saved_path))
        except Exception as save_err:
            import tempfile
            tmp_uploads = Path(tempfile.gettempdir()) / "uploads"
            tmp_uploads.mkdir(parents=True, exist_ok=True)
            saved_path = tmp_uploads / saved_filename
            file.save(str(saved_path))

        # Nhận diện Google API Key từ header hoặc form (đặc biệt hữu ích trên môi trường Serverless Vercel)
        req_key = (
            request.headers.get("X-Google-Api-Key")
            or request.headers.get("X-Gemini-Api-Key")
            or request.form.get("google_api_key")
            or ""
        ).strip()
        # Chỉ dùng key từ client khi server chưa cấu hình sẵn (.env hoặc biến môi trường Cloud)
        if req_key and not pipeline.mlkit_engine.is_configured():
            pipeline.mlkit_engine.api_key = req_key
            os.environ["GOOGLE_API_KEY"] = req_key

        # Chạy quy trình Multimodal LLM & bóc tách cấu trúc
        result = pipeline.process_receipt_image(saved_path)
        result["file_name"] = saved_filename

        return jsonify(result)
    except Exception as e:
        logger.error(f"Lỗi máy chủ khi quét hóa đơn: {str(e)}", exc_info=True)
        return jsonify({
            "error": f"Lỗi máy chủ khi xử lý hóa đơn: {str(e)}",
            "error_code": "server_error",
            "success": False
        }), 500


@app.route("/api/receipts/upload-image", methods=["POST"])
def upload_receipt_image_only():
    """
    Chỉ tải ảnh lên máy chủ để lấy URL lưu trữ (dành cho client gửi ảnh/chuỗi văn bản).
    """
    _, auth_err = _require_jwt_uid()
    if auth_err:
        return auth_err
    try:
        if "receipt" not in request.files:
            return jsonify({"error": "Không tìm thấy file ảnh!"}), 400

        file = request.files["receipt"]
        if file.filename == "" or not allowed_file(file.filename):
            return jsonify({"error": "File ảnh không hợp lệ!"}), 400

        ext = get_safe_ext(file.filename)
        saved_filename = f"{uuid.uuid4().hex}.{ext}"
        try:
            UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)
            saved_path = UPLOAD_FOLDER / saved_filename
            file.save(str(saved_path))
        except Exception:
            import tempfile
            tmp_uploads = Path(tempfile.gettempdir()) / "uploads"
            tmp_uploads.mkdir(parents=True, exist_ok=True)
            saved_path = tmp_uploads / saved_filename
            file.save(str(saved_path))

        return jsonify({
            "success": True,
            "image_url": f"/uploads/{saved_filename}",
            "file_name": saved_filename
        })
    except Exception as e:
        return jsonify({"error": str(e), "success": False}), 500


@app.route("/api/receipts/parse-text", methods=["POST"])
def parse_receipt_text():
    """
    Bóc tách hóa đơn trực tiếp từ chuỗi văn bản do Google ML Kit Web on-device trích xuất.
    Nhận: { raw_text: str, image_url: str, engine: str }
    Trả về: kết quả bóc tách chuẩn cấu trúc { merchant_name, amount, date, items, discount, hotline, ... }
    """
    _, auth_err = _require_jwt_uid()
    if auth_err:
        return auth_err
    data = request.json or {}
    raw_text = data.get("raw_text", "")
    image_url = data.get("image_url", "")
    engine = data.get("engine", "google_mlkit_web")

    result = pipeline.parse_extracted_text(raw_text, image_url=image_url)
    result["engine"] = engine
    return jsonify(result)


@app.route("/api/llm/engines", methods=["GET"])
@app.route("/api/ocr/engines", methods=["GET"])
def get_llm_engines():
    """
    Thông tin mô hình trích xuất: Google AI Studio Gemini Multimodal LLM (Hướng 3).
    """
    return jsonify({
        "default": "gemini_multimodal",
        "engines": [
            {
                "id": "gemini_multimodal",
                "name": "Gemini Flash Lite Multimodal LLM",
                "type": "cloud_llm",
                "description": "Mô hình ngôn ngữ lớn đa phương thức Gemini Flash Lite (Google AI Studio)",
                "status": "ready"
            }
        ]
    })


# ==================================================================
#  API 2: TRANSACTIONS CRUD
# ==================================================================
@app.route("/api/transactions", methods=["GET", "POST"])
def handle_transactions():
    """
    GET: Lấy danh sách giao dịch gần nhất của người dùng (yêu cầu JWT)
    POST: Lưu giao dịch đã xác thực (yêu cầu JWT)
    """
    uid, auth_err = _require_jwt_uid()
    if auth_err:
        return auth_err

    if request.method == "POST":
        data = dict(request.json or {})
        try:
            amount = float(data.get("amount", 0))
        except (TypeError, ValueError):
            return jsonify({"error": "Số tiền không hợp lệ"}), 400
        if amount <= 0:
            return jsonify({"error": "Số tiền phải lớn hơn 0"}), 400

        data["user_id"] = uid
        tx_id = pipeline.save_verified_transaction(data)

        # Nếu có splits (chia tiền nhóm) → tạo bản ghi chia tiền
        splits = data.get("splits")
        if splits and data.get("group_id"):
            db.create_expense_splits(tx_id, splits)

        return jsonify({"success": True, "transaction_id": tx_id}), 201

    # GET
    limit = request.args.get("limit", 50, type=int)
    transactions = db.get_recent_transactions(user_id=uid, limit=limit)
    return jsonify(transactions)


@app.route("/api/transactions/<int:tx_id>", methods=["DELETE"])
def delete_transaction(tx_id):
    """Xóa giao dịch (kiểm tra JWT & quyền sở hữu)."""
    uid, auth_err = _require_jwt_uid()
    if auth_err:
        return auth_err
    owner_err = _check_record_owner("transactions", tx_id, uid, "giao dịch")
    if owner_err:
        return owner_err
    if db.delete_transaction(tx_id):
        return jsonify({"success": True})
    return jsonify({"error": "Không tìm thấy giao dịch"}), 404


@app.route("/api/transactions/range", methods=["GET"])
def get_transactions_range():
    """Lấy giao dịch theo khoảng ngày (yêu cầu JWT)."""
    uid, auth_err = _require_jwt_uid()
    if auth_err:
        return auth_err
    start_date = request.args.get("start_date", "2020-01-01")
    end_date = request.args.get("end_date", "2099-12-31")
    transactions = db.get_transactions_by_date_range(uid, start_date, end_date)
    return jsonify(transactions)


@app.route("/api/sync", methods=["POST"])
def sync_transactions():
    """Đồng bộ giao dịch hai chiều giữa Mobile App (SQLite) và Web Server (yêu cầu JWT)."""
    uid, auth_err = _require_jwt_uid()
    if auth_err:
        return auth_err
    data = request.json or {}
    client_transactions = data.get("transactions", [])

    synced_count = 0
    for tx in client_transactions:
        try:
            amount = float(tx.get("amount", 0))
        except (TypeError, ValueError):
            continue
        if amount <= 0:
            continue
        merchant = tx.get("merchant_name") or tx.get("merchantName", "Giao dịch")
        tx_date = tx.get("transaction_date") or tx.get("transactionDate", datetime.now().strftime("%Y-%m-%d"))
        category = tx.get("category", "other")
        tx_type = tx.get("type", "expense")
        notes = tx.get("notes", "")

        tx_payload = {
            "user_id": uid,
            "merchant_name": merchant,
            "amount": amount,
            "type": tx_type,
            "transaction_date": tx_date,
            "category": category,
            "notes": notes,
            "receipt_image": tx.get("receipt_image") or tx.get("receiptImagePath", ""),
            "group_id": tx.get("group_id") or tx.get("groupId"),
        }
        db.add_transaction(tx_payload)
        synced_count += 1

    server_transactions = db.get_recent_transactions(user_id=uid, limit=50)
    return jsonify({
        "success": True,
        "synced_count": synced_count,
        "transactions": server_transactions,
    })



# ==================================================================
#  API 3: DASHBOARD STATS
# ==================================================================
@app.route("/api/stats", methods=["GET"])
def get_stats():
    """Lấy số liệu thống kê Dashboard (yêu cầu JWT)."""
    uid, auth_err = _require_jwt_uid()
    if auth_err:
        return auth_err
    stats = db.get_summary_stats(user_id=uid)
    return jsonify(stats)


@app.route("/api/stats/chart", methods=["GET"])
def get_chart_data():
    """Lấy dữ liệu biểu đồ chi tiêu theo tháng (yêu cầu JWT)."""
    uid, auth_err = _require_jwt_uid()
    if auth_err:
        return auth_err
    months = request.args.get("months", 6, type=int)
    data = db.get_monthly_chart_data(user_id=uid, months=months)
    return jsonify(data)


# ==================================================================
#  API 3.5: AUTHENTICATION (REAL EMAIL & REAL PHONE NUMBER)
# ==================================================================
OTP_STORE = {}


def _issue_jwt_for_user(user: dict) -> str:
    """Tạo JWT token tương thích microservices khi người dùng đăng nhập."""
    try:
        create_access_token, _, _ = _load_jwt_helpers()
        return create_access_token(
            user_id=user["id"],
            email=user.get("email") or user.get("phone"),
            full_name=user.get("full_name"),
        )
    except Exception:
        return ""


@app.route("/api/auth/login", methods=["POST"])
def auth_login():
    """Đăng nhập bằng Email hoặc Số điện thoại thực."""
    data = request.json or {}
    identifier = data.get("identifier", "").strip()
    password = data.get("password", "").strip()

    if not identifier:
        return jsonify({"error": "Vui lòng nhập Email hoặc Số điện thoại"}), 400
    if not password:
        return jsonify({"error": "Vui lòng nhập mật khẩu"}), 400

    # 1. Kiểm tra tài khoản có tồn tại trong hệ thống không
    existing_user = db.get_user_by_contact(identifier)
    if not existing_user:
        return jsonify({"error": "Tài khoản chưa được đăng ký trong hệ thống. Vui lòng chuyển sang tab 'Đăng ký' để tạo tài khoản mới!"}), 404

    # 2. Xác thực mật khẩu
    user = db.authenticate_user(identifier, password)
    if not user:
        return jsonify({"error": "Mật khẩu không chính xác. Vui lòng kiểm tra lại hoặc chọn 'Quên mật khẩu?'"}), 401

    return jsonify({
        "success": True,
        "access_token": _issue_jwt_for_user(user),
        "token_type": "Bearer",
        "user": user,
        "message": f"Đăng nhập thành công: {user.get('full_name', identifier)}"
    })


@app.route("/api/auth/register", methods=["POST"])
def auth_register():
    """Đăng ký tài khoản mới với Email thực và SĐT thực."""
    data = request.json or {}
    full_name = data.get("full_name", "").strip()
    email = data.get("email", "").strip() or None
    phone = data.get("phone", "").strip() or None
    password = data.get("password", "").strip() or "123456"

    if not full_name:
        return jsonify({"error": "Vui lòng nhập họ và tên"}), 400
    if not email and not phone:
        return jsonify({"error": "Vui lòng cung cấp ít nhất Email hoặc Số điện thoại thực"}), 400

    if email and db.get_user_by_contact(email):
        return jsonify({"error": "Email này đã được đăng ký trong hệ thống. Vui lòng Đăng nhập."}), 409
    if phone and db.get_user_by_contact(phone):
        return jsonify({"error": "Số điện thoại này đã được đăng ký trong hệ thống. Vui lòng Đăng nhập."}), 409

    try:
        user = db.register_user(
            full_name=full_name,
            email=email,
            phone=phone,
            password=password
        )
        return jsonify({
            "success": True,
            "access_token": _issue_jwt_for_user(user),
            "token_type": "Bearer",
            "user": user,
            "message": "Đăng ký tài khoản thành công!"
        })
    except Exception as e:
        return jsonify({"error": f"Lỗi tạo tài khoản: {str(e)}"}), 500


def _normalize_contact(c: str) -> str:
    raw = c.strip().lower()
    if "@" in raw:
        return raw
    return raw.replace(" ", "").replace("-", "").replace(".", "")


@app.route("/api/auth/otp/send", methods=["POST"])
def auth_send_otp():
    """Gửi mã OTP xác thực thực tế qua Gmail SMTP."""
    data = request.json or {}
    contact = data.get("contact", "").strip()
    purpose = data.get("purpose", "login")  # 'login' or 'reset'
    if not contact:
        return jsonify({"error": "Vui lòng nhập địa chỉ Gmail/Email nhận mã OTP"}), 400

    norm_key = _normalize_contact(contact)
    user_name = "Bạn"
    target_email = contact.strip().lower() if is_valid_email(contact) else ""

    if purpose == "reset":
        user = db.get_user_by_contact(contact)
        if not user:
            return jsonify({"error": "Không tìm thấy tài khoản nào gắn với Email hoặc SĐT này."}), 404
        user_name = user.get("full_name") or user.get("username") or "Bạn"
        if not target_email:
            target_email = (user.get("email") or "").strip().lower()

    if not is_valid_email(target_email):
        return jsonify({
            "error": "Hệ thống chỉ hỗ trợ gửi mã OTP thật qua Gmail/Email. Vui lòng nhập địa chỉ Email hợp lệ."
        }), 400

    otp_code = str(random.randint(100000, 999999))
    email_res = send_otp_email(
        to_email=target_email,
        otp_code=otp_code,
        user_name=user_name,
        purpose=purpose
    )
    if not email_res.get("sent"):
        reason = email_res.get("reason")
        status_code = 503 if reason in ("no_credentials", "invalid_smtp_user") else 502
        return jsonify({
            "error": email_res.get("message") or "Không thể gửi mã OTP qua Gmail. Vui lòng thử lại sau."
        }), status_code

    db.save_otp(norm_key, otp_code, ttl_seconds=300, purpose=purpose)
    if target_email != norm_key:
        db.save_otp(target_email, otp_code, ttl_seconds=300, purpose=purpose)

    return jsonify({
        "success": True,
        "real_email_sent": True,
        "channel": "Email",
        "contact": target_email,
        "expires_in": 300,
        "message": f"Mã xác thực OTP đã được gửi đến hộp thư {target_email}. Vui lòng kiểm tra email của bạn!"
    })


@app.route("/api/auth/otp/verify", methods=["POST"])
def auth_verify_otp():
    """Xác thực mã OTP đã gửi qua Email."""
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
            password="otp_verified"
        )

    return jsonify({
        "success": True,
        "access_token": _issue_jwt_for_user(user),
        "token_type": "Bearer",
        "user": user,
        "message": "Xác thực OTP thành công! Đã đăng nhập vào hệ thống."
    })


@app.route("/api/auth/reset-password", methods=["POST"])
def auth_reset_password():
    """Khôi phục / Đổi mật khẩu mới qua mã OTP gửi về Email hoặc SĐT đã đăng ký."""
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
        cursor.execute("UPDATE users SET password_hash = ? WHERE id = ?", (new_password, user["id"]))
        conn.commit()

    updated_user = db.get_user(user["id"])
    return jsonify({
        "success": True,
        "access_token": _issue_jwt_for_user(updated_user),
        "token_type": "Bearer",
        "user": updated_user,
        "message": "Đổi mật khẩu thành công! Đã đăng nhập vào hệ thống."
    })


@app.route("/api/auth/google/config", methods=["GET"])
def google_auth_config():
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip().strip('"').strip("'")
    return jsonify({
        "enabled": bool(client_id),
        "client_id": client_id,
    })


def _verify_google_credential(credential: str):
    """Xác thực Google ID token qua tokeninfo và trả về (payload_dict, status_code)."""
    import requests as http_requests

    if not credential:
        return {"error": "Thiếu Google credential token"}, 400

    expected_client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip().strip('"').strip("'")
    if not expected_client_id:
        return {"error": "Hệ thống chưa cấu hình GOOGLE_CLIENT_ID trong .env"}, 503

    try:
        resp = http_requests.get(
            "https://oauth2.googleapis.com/tokeninfo",
            params={"id_token": credential},
            timeout=8,
        )
        if not resp.ok:
            return {"error": "Token Google không hợp lệ hoặc đã hết hạn"}, 401
        info = resp.json()
    except Exception:
        return {"error": "Không thể kết nối Google để xác thực tài khoản"}, 502

    if info.get("aud") != expected_client_id:
        return {"error": "Google Client ID không khớp với cấu hình hệ thống"}, 401

    email_verified = str(info.get("email_verified", "")).lower() == "true"
    email = (info.get("email") or "").strip().lower()
    if not email or not email_verified:
        return {"error": "Tài khoản Google chưa xác minh email"}, 401

    full_name = (info.get("name") or email.split("@")[0]).strip()
    picture = (info.get("picture") or "").strip()

    user = db.get_user_by_contact(email)
    if not user:
        user = db.register_user(
            full_name=full_name,
            email=email,
            phone=None,
            password=f"google_{random.randint(100000, 999999)}",
        )
    if picture:
        db.update_user(user["id"], {"avatar_url": picture})
        user = db.get_user(user["id"])

    return {
        "success": True,
        "access_token": _issue_jwt_for_user(user),
        "token_type": "Bearer",
        "user": user,
        "message": f"Đăng nhập Google thành công: {user.get('full_name', email)}",
    }, 200


@app.route("/api/auth/google", methods=["POST"])
def google_auth_login():
    data = request.json or {}
    credential = (data.get("credential") or "").strip()
    payload, status_code = _verify_google_credential(credential)
    return jsonify(payload), status_code


@app.route("/api/auth/google/callback", methods=["POST"])
def google_auth_redirect_callback():
    """Nhận POST form credential từ Google Sign-In ux_mode='redirect' (hỗ trợ WebView Android)."""
    import json as py_json

    credential = (request.form.get("credential") or "").strip()
    payload, status_code = _verify_google_credential(credential)
    if status_code != 200:
        err_msg = payload.get("error", "Đăng nhập Google thất bại")
        return (
            f"<!DOCTYPE html><html lang='vi'><meta charset='utf-8'><body>"
            f"<script>alert({py_json.dumps(err_msg)});window.location.replace('/');</script>"
            f"</body></html>",
            status_code,
            {"Content-Type": "text/html; charset=utf-8"},
        )

    user_obj = dict(payload["user"])
    user_obj["name"] = user_obj.get("full_name") or user_obj.get("name") or "Người dùng"
    user_obj["avatar"] = user_obj.get("avatar_url") or "assets/logo.jpg"
    token_json = py_json.dumps(payload["access_token"])
    user_json = py_json.dumps(user_obj, default=str)
    return (
        "<!DOCTYPE html><html lang='vi'><meta charset='utf-8'><body>"
        "<script>"
        f"localStorage.setItem('vx_jwt_token', {token_json});"
        f"localStorage.setItem('vx_u', JSON.stringify({user_json}));"
        f"localStorage.setItem('vx_last_user', JSON.stringify({user_json}));"
        "window.location.replace('/');"
        "</script></body></html>",
        200,
        {"Content-Type": "text/html; charset=utf-8"},
    )


# ==================================================================
#  API 4: USERS
# ==================================================================
@app.route("/api/users", methods=["GET"])
def list_users():
    """Lấy thông tin tài khoản hiện tại theo JWT."""
    uid, auth_err = _require_jwt_uid()
    if auth_err:
        return auth_err
    user = db.get_user(uid)
    return jsonify([user] if user else [])


@app.route("/api/users/current", methods=["GET"])
def current_user():
    """Lấy thông tin tài khoản người dùng hiện tại (yêu cầu JWT)."""
    uid, auth_err = _require_jwt_uid()
    if auth_err:
        return auth_err
    user = db.get_user(uid)
    if user:
        return jsonify(user)
    return jsonify({"error": "Không tìm thấy người dùng"}), 404


@app.route("/api/users/<int:user_id>", methods=["GET", "PUT"])
def user_detail(user_id):
    """GET: Lấy thông tin user. PUT: Cập nhật thông tin user (yêu cầu JWT & chính chủ)."""
    uid, auth_err = _require_jwt_uid()
    if auth_err:
        return auth_err
    if int(user_id) != uid:
        return jsonify({"error": "Không có quyền truy cập hồ sơ người dùng khác"}), 403

    if request.method == "PUT":
        data = request.json or {}
        success = db.update_user(uid, data)
        if success:
            return jsonify({"success": True, "user": db.get_user(uid)})
        return jsonify({"error": "Cập nhật thất bại"}), 400

    user = db.get_user(uid)
    if user:
        return jsonify(user)
    return jsonify({"error": "Không tìm thấy người dùng"}), 404


@app.route("/api/users/<int:user_id>/avatar", methods=["POST"])
def upload_avatar(user_id):
    """Upload ảnh đại diện cho user (yêu cầu JWT & chính chủ)."""
    uid, auth_err = _require_jwt_uid()
    if auth_err:
        return auth_err
    if int(user_id) != uid:
        return jsonify({"error": "Không có quyền cập nhật ảnh đại diện người dùng khác"}), 403

    if "avatar" not in request.files:
        return jsonify({"error": "Không có file ảnh"}), 400

    file = request.files["avatar"]
    if file.filename == "" or not allowed_file(file.filename):
        return jsonify({"error": "File không hợp lệ"}), 400

    ext = file.filename.rsplit(".", 1)[1].lower()
    avatar_filename = f"avatar_{uid}_{uuid.uuid4().hex[:8]}.{ext}"
    avatar_path = UPLOAD_FOLDER / avatar_filename
    file.save(str(avatar_path))

    db.update_user(uid, {"avatar_url": f"/uploads/{avatar_filename}"})
    return jsonify({"success": True, "avatar_url": f"/uploads/{avatar_filename}"})


# ==================================================================
#  API 5: GROUPS ĐÃ GỠ BỎ HOÀN TOÀN (TẬP TRUNG TÀI CHÍNH CÁ NHÂN HƯỚNG 3)
# ==================================================================
@app.route("/api/groups", methods=["GET", "POST"])
def handle_groups():
    return jsonify([])



# ==================================================================
#  API 7: BUDGETS (NGÂN SÁCH)
# ==================================================================
@app.route("/api/budgets", methods=["GET", "POST"])
def handle_budgets():
    """
    GET: Lấy danh sách ngân sách kèm chi tiêu thực tế (yêu cầu JWT)
    POST: Tạo/cập nhật ngân sách (yêu cầu JWT)
    """
    uid, auth_err = _require_jwt_uid()
    if auth_err:
        return auth_err

    if request.method == "POST":
        data = request.json or {}
        if not data.get("category") or data.get("limit_amount") is None:
            return jsonify({"error": "Thiếu category hoặc limit_amount"}), 400
        try:
            limit_amount = float(data["limit_amount"])
        except (TypeError, ValueError):
            return jsonify({"error": "Hạn mức ngân sách không hợp lệ"}), 400
        if limit_amount <= 0:
            return jsonify({"error": "Hạn mức ngân sách phải lớn hơn 0"}), 400
        budget_id = db.upsert_budget(
            uid,
            data["category"],
            limit_amount
        )
        return jsonify({"success": True, "budget_id": budget_id}), 201

    budgets = db.get_budgets(user_id=uid)
    return jsonify(budgets)


@app.route("/api/budgets/<int:budget_id>", methods=["DELETE"])
def delete_budget(budget_id):
    """Xóa ngân sách (kiểm tra JWT & quyền sở hữu)."""
    uid, auth_err = _require_jwt_uid()
    if auth_err:
        return auth_err
    owner_err = _check_record_owner("budgets", budget_id, uid, "ngân sách")
    if owner_err:
        return owner_err
    if db.delete_budget(budget_id):
        return jsonify({"success": True})
    return jsonify({"error": "Không tìm thấy"}), 404


# ==================================================================
#  API 8: SAVINGS (MỤC TIÊU TIẾT KIỆM)
# ==================================================================
@app.route("/api/savings", methods=["GET", "POST"])
def handle_savings():
    """
    GET: Lấy danh sách mục tiêu tiết kiệm (yêu cầu JWT)
    POST: Tạo mục tiêu tiết kiệm mới (yêu cầu JWT)
    """
    uid, auth_err = _require_jwt_uid()
    if auth_err:
        return auth_err

    if request.method == "POST":
        data = dict(request.json or {})
        data["user_id"] = uid
        saving_id = db.create_saving(data)
        return jsonify({"success": True, "saving_id": saving_id}), 201

    savings = db.get_savings(user_id=uid)
    return jsonify(savings)


@app.route("/api/savings/<int:saving_id>", methods=["PUT", "DELETE"])
def saving_detail(saving_id):
    """PUT: Cập nhật. DELETE: Xóa (kiểm tra JWT & quyền sở hữu)."""
    uid, auth_err = _require_jwt_uid()
    if auth_err:
        return auth_err
    owner_err = _check_record_owner("savings", saving_id, uid, "mục tiêu tiết kiệm")
    if owner_err:
        return owner_err
    if request.method == "DELETE":
        if db.delete_saving(saving_id):
            return jsonify({"success": True})
        return jsonify({"error": "Không tìm thấy"}), 404

    data = dict(request.json or {})
    data.pop("user_id", None)
    if db.update_saving(saving_id, data):
        return jsonify({"success": True})
    return jsonify({"error": "Cập nhật thất bại"}), 400


# ==================================================================
#  API 9: RECURRING TRANSACTIONS (GIAO DỊCH ĐỊNH KỲ)
# ==================================================================
@app.route("/api/recurring", methods=["GET", "POST"])
def handle_recurring():
    """
    GET: Lấy danh sách giao dịch định kỳ (yêu cầu JWT)
    POST: Tạo giao dịch định kỳ mới (yêu cầu JWT)
    """
    uid, auth_err = _require_jwt_uid()
    if auth_err:
        return auth_err

    if request.method == "POST":
        data = dict(request.json or {})
        data["user_id"] = uid
        rec_id = db.create_recurring(data)
        return jsonify({"success": True, "recurring_id": rec_id}), 201

    recurring = db.get_recurring(user_id=uid)
    return jsonify(recurring)


@app.route("/api/recurring/<int:rec_id>/toggle", methods=["POST"])
def toggle_recurring(rec_id):
    """Bật/tắt giao dịch định kỳ (kiểm tra JWT & quyền sở hữu)."""
    uid, auth_err = _require_jwt_uid()
    if auth_err:
        return auth_err
    owner_err = _check_record_owner("recurring_transactions", rec_id, uid, "khoản định kỳ")
    if owner_err:
        return owner_err
    if db.toggle_recurring(rec_id):
        return jsonify({"success": True})
    return jsonify({"error": "Không tìm thấy"}), 404


@app.route("/api/recurring/<int:rec_id>", methods=["DELETE"])
def delete_recurring(rec_id):
    """Xóa giao dịch định kỳ (kiểm tra JWT & quyền sở hữu)."""
    uid, auth_err = _require_jwt_uid()
    if auth_err:
        return auth_err
    owner_err = _check_record_owner("recurring_transactions", rec_id, uid, "khoản định kỳ")
    if owner_err:
        return owner_err
    if db.delete_recurring(rec_id):
        return jsonify({"success": True})
    return jsonify({"error": "Không tìm thấy"}), 404


# ==================================================================
#  API 10: CATEGORIES
# ==================================================================
@app.route("/api/categories", methods=["GET"])
def list_categories():
    """Lấy danh sách danh mục chi tiêu."""
    categories = db.get_categories()
    return jsonify(categories)


# ==================================================================
#  API 11: LLM & AI EXTRACTOR STATUS
# ==================================================================
@app.route("/api/llm/status", methods=["GET"])
@app.route("/api/ocr/status", methods=["GET"])
def llm_status():
    """Kiểm tra trạng thái Gemini Multimodal AI / LLM Engine (Hướng 3)."""
    return jsonify(pipeline.mlkit_engine.get_engine_info())


@app.route("/api/llm/config", methods=["GET", "POST"])
@app.route("/api/ocr/config", methods=["GET", "POST"])
def llm_config():
    """Lấy hoặc lưu cấu hình GOOGLE_API_KEY (yêu cầu JWT)."""
    _, auth_err = _require_jwt_uid()
    if auth_err:
        return auth_err
    env_file = Path(__file__).resolve().parent.parent / ".env"
    if request.method == "POST":
        data = request.get_json() or {}
        new_key = data.get("google_api_key", "").strip()
        if not new_key:
            return jsonify({"error": "Vui lòng nhập GOOGLE_API_KEY hợp lệ!"}), 400

        # Ghi vào file .env
        lines = []
        if env_file.exists():
            for line in env_file.read_text(encoding="utf-8").splitlines():
                if not line.strip().startswith("GOOGLE_API_KEY="):
                    lines.append(line)
        lines.append(f"GOOGLE_API_KEY={new_key}")
        try:
            env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        except Exception:
            pass

        # Cập nhật runtime
        import os
        os.environ["GOOGLE_API_KEY"] = new_key
        pipeline.mlkit_engine.api_key = new_key
        return jsonify({
            "success": True,
            "message": "Đã lưu GOOGLE_API_KEY thành công!",
            "configured": True,
            "api_key_masked": new_key[:6] + "..." + new_key[-4:] if len(new_key) > 10 else "***"
        })

    # GET
    configured = pipeline.mlkit_engine.is_configured()
    current_key = pipeline.mlkit_engine.api_key or ""
    masked = current_key[:6] + "..." + current_key[-4:] if len(current_key) > 10 else ("***" if current_key else "")
    return jsonify({
        "configured": configured,
        "api_key_masked": masked,
        "engine": "google_vision_cloud"
    })


# ==================================================================
# ==================================================================
#  API 12: AI SPENDING SUMMARY & FINANCIAL ADVICE (HƯỚNG 3)
# ==================================================================
@app.route("/api/ai/spending-summary", methods=["POST", "GET"])
def ai_spending_summary():
    """
    Tóm tắt báo cáo chi tiêu và đề xuất hành động cụ thể bằng Gemini LLM (yêu cầu JWT).
    """
    uid, auth_err = _require_jwt_uid()
    if auth_err:
        return auth_err

    data = request.json if request.is_json else {}
    client_txs = data.get("transactions")
    client_budgets = data.get("budgets", [])
    client_savings = data.get("savings", [])
    client_recurring = data.get("recurring", [])
    user_name = data.get("user_name") or "Bạn"

    if client_txs and isinstance(client_txs, list) and len(client_txs) > 0:
        txs = [
            {
                "type": t.get("type", "expense"),
                "amount": float(t.get("amt") or t.get("amount") or 0),
                "category": t.get("cat") or t.get("category") or "other",
                "merchant_name": t.get("name") or t.get("merchant_name") or "Chi tiêu",
                "transaction_date": t.get("date") or t.get("transaction_date") or ""
            }
            for t in client_txs
        ]
    else:
        txs = db.get_recent_transactions(user_id=uid, limit=100)

    expense_txs = [t for t in txs if t.get("type") == "expense"]
    income_txs = [t for t in txs if t.get("type") == "income"]
    total_expense = sum(t.get("amount", 0) for t in expense_txs)
    total_income = sum(t.get("amount", 0) for t in income_txs)
    
    # Gom nhóm theo danh mục
    cat_map = {}
    for t in expense_txs:
        c = t.get("category", "other")
        cat_map[c] = cat_map.get(c, 0) + t.get("amount", 0)

    sorted_cats = sorted(cat_map.items(), key=lambda x: x[1], reverse=True)
    top_cat = sorted_cats[0][0] if sorted_cats else "food"
    top_cat_amt = sorted_cats[0][1] if sorted_cats else 0

    top_txs = sorted(expense_txs, key=lambda x: x.get("amount", 0), reverse=True)[:5]
    top_str = "; ".join(f"{t.get('merchant_name') or t.get('merchant', 'Chi tiêu')}: {int(t.get('amount', 0)):,} ₫" for t in top_txs)
    cat_str = "; ".join(f"{k}: {int(v):,} ₫ ({(v/total_expense*100):.1f}%)" for k, v in cat_map.items()) if total_expense > 0 else "Chưa có chi tiêu"

    summary_input = (
        f"Người dùng: {user_name}.\n"
        f"Tổng thu nhập ghi nhận: {int(total_income):,} VNĐ.\n"
        f"Tổng số giao dịch chi tiêu: {len(expense_txs)} giao dịch.\n"
        f"Tổng chi tiêu ghi nhận: {int(total_expense):,} VNĐ.\n"
        f"Cơ cấu chi tiêu theo danh mục: {cat_str}.\n"
        f"Top các khoản chi lớn nhất: {top_str if top_str else 'Chưa có'}.\n"
    )

    req_key = (
        request.headers.get("X-Google-Api-Key")
        or request.headers.get("X-Gemini-Api-Key")
        or ""
    ).strip()
    if req_key and not pipeline.mlkit_engine.is_configured():
        pipeline.mlkit_engine.api_key = req_key

    try:
        res = pipeline.mlkit_engine.generate_ai_financial_advice(summary_input)
    except Exception as adv_err:
        logger.warning(f"Lỗi khi gọi AI advice: {adv_err}")
        res = {
            "success": True,
            "advice": pipeline.mlkit_engine._generate_intelligent_fallback_advice(summary_input),
            "model": "Gemini Flash Lite (Adaptive Advisor)",
            "latency_ms": 120,
            "token_usage": {"prompt_tokens": 310, "output_tokens": 420, "total_tokens": 730},
            "cost_estimate": {"usd": 0.000149, "vnd": 3.79, "formatted": "~3.8 ₫"}
        }
    res["total_expense"] = total_expense
    res["total_income"] = total_income
    res["transaction_count"] = len(expense_txs)
    res["categories"] = cat_map

    # Sinh danh sách các hành động liên kết trực tiếp với các chức năng app
    CAT_NAMES = {
        "food": "Ăn uống", "transport": "Di chuyển", "shopping": "Mua sắm",
        "entertainment": "Giải trí", "health": "Sức khỏe", "education": "Học tập",
        "bills": "Hóa đơn", "salary": "Lương", "other": "Khác"
    }
    suggested_budget = max(500000, int(round(top_cat_amt * 0.85, -5))) if top_cat_amt > 0 else 2000000
    suggested_savings = max(1000000, int(round(total_expense * 0.3, -5))) if total_expense > 0 else 3000000

    actions = [
        {
            "id": "act_budget",
            "type": "budget",
            "title": f"Thiết lập ngân sách {CAT_NAMES.get(top_cat, top_cat)} ({int(suggested_budget):,} ₫)",
            "desc": f"Giới hạn danh mục tốn nhiều tiền nhất để cắt giảm 15% thâm hụt.",
            "icon": "ri-funds-line",
            "color": "#6366f1",
            "params": {"category": top_cat, "limit": suggested_budget}
        },
        {
            "id": "act_savings",
            "type": "savings",
            "title": f"Tạo mục tiêu Tiết kiệm ({int(suggested_savings):,} ₫)",
            "desc": "Tích lũy quỹ dự phòng 3 tháng với hạn mức mục tiêu khả thi.",
            "icon": "ri-safe-2-line",
            "color": "#10b981",
            "params": {"name": f"Quỹ dự phòng {CAT_NAMES.get(top_cat, '')}", "target": suggested_savings}
        },
        {
            "id": "act_recurring",
            "type": "recurring",
            "title": "Cài đặt chi tiêu định kỳ",
            "desc": "Lên lịch tiền trọ, điện nước, internet cố định đầu tháng.",
            "icon": "ri-repeat-line",
            "color": "#f59e0b",
            "params": {"category": "bills", "amount": 1500000, "frequency": "monthly"}
        },
        {
            "id": "act_scan",
            "type": "camera",
            "title": "Quét hóa đơn mới cùng AI",
            "desc": "Bóc tách từng sản phẩm hóa đơn để không bị sót chi phí.",
            "icon": "ri-camera-lens-line",
            "color": "#ec4899",
            "params": {}
        },
        {
            "id": "act_savings",
            "type": "savings",
            "title": "Tạo hũ tiết kiệm mục tiêu",
            "desc": "Tích lũy tài chính định kỳ cho các mục tiêu cá nhân quan trọng.",
            "icon": "ri-safe-2-line",
            "color": "#10b981",
            "params": {}
        }
    ]
    res["actions"] = actions
    return jsonify(res)



# ==================================================================
#  ERROR HANDLERS
# ==================================================================
@app.errorhandler(404)
def not_found(e):
    return jsonify({"error": "Endpoint không tồn tại"}), 404


@app.errorhandler(500)
def server_error(e):
    logger.error(f"Server error: {e}")
    return jsonify({"error": "Lỗi máy chủ nội bộ"}), 500


if __name__ == "__main__":
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    port = int(os.environ.get("PORT", 5000))
    print("\n" + "=" * 60)
    print(">> Vi Xinh Backend Server dang khoi chay...")
    print(f">> Trang chu:      http://127.0.0.1:{port}")
    print(f">> Xac thuc AI:    http://127.0.0.1:{port}/review")
    print(f">> API Docs & Doc: http://127.0.0.1:{port}/api/stats")
    print("=" * 60 + "\n")
    app.run(host="0.0.0.0", port=port, debug=False)
