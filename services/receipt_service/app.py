"""
Service 2: Receipt AI Extraction Service (Port 8002)
Phụ trách: Nguyễn Thúy Hiền
Chức năng: Tiếp nhận ảnh hóa đơn, gọi Google Gemini Multimodal API + Regex Validator để bóc tách dữ liệu có cấu trúc.
"""
import os
import sys
import tempfile
import uuid
from pathlib import Path

from flask import Flask, jsonify, request
from flask_cors import CORS

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from services.common import PHASE1_DIR  # noqa: E402
from services.common.jwt_auth import jwt_required  # noqa: E402
from services.common.openapi_helper import register_openapi_routes  # noqa: E402

if str(PHASE1_DIR) not in sys.path:
    sys.path.insert(0, str(PHASE1_DIR))

from backend.core.config import ALLOWED_EXTENSIONS  # noqa: E402
from backend.extractor.regex_parser import ReceiptParser  # noqa: E402
from backend.llm.gemini_extractor import ReceiptLLMExtractor  # noqa: E402

SERVICE_PORT = int(os.environ.get("PORT", "8002"))
UPLOAD_DIR = Path(os.environ.get("RECEIPT_UPLOAD_DIR", str(Path(tempfile.gettempdir()) / "vixinh_receipts")))
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

llm_engine = ReceiptLLMExtractor()
parser = ReceiptParser()

app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}})


def _allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "service": "receipt-ai-service",
        "status": "healthy",
        "port": SERVICE_PORT,
        "gemini_configured": llm_engine.is_configured(),
    })


@app.route("/api/receipts/upload", methods=["POST"])
@jwt_required
def upload_and_extract():
    if "receipt" not in request.files:
        return jsonify({"error": "Không tìm thấy file ảnh tải lên!"}), 400
    file = request.files["receipt"]
    if not file.filename or not _allowed_file(file.filename):
        return jsonify({"error": "Định dạng file không hợp lệ!"}), 400

    ext = file.filename.rsplit(".", 1)[1].lower()
    saved_name = f"{uuid.uuid4().hex}.{ext}"
    saved_path = UPLOAD_DIR / saved_name
    file.save(str(saved_path))

    req_key = (
        request.headers.get("X-Google-Api-Key")
        or request.headers.get("X-Gemini-Api-Key")
        or request.form.get("google_api_key")
        or ""
    ).strip()
    if req_key and not llm_engine.is_configured():
        llm_engine.api_key = req_key

    ml_res = llm_engine.process_image(str(saved_path))
    raw_text = ml_res.get("raw_text", "")
    parsed = parser.parse_all(raw_text)

    return jsonify({
        "success": ml_res.get("success", True),
        "error": ml_res.get("error"),
        "error_code": ml_res.get("error_code"),
        "file_name": saved_name,
        "raw_text": raw_text,
        "merchant_name": parsed["merchant_name"],
        "type": parsed.get("type", "expense"),
        "suggested_category": parsed.get("suggested_category"),
        "hotline": parsed.get("hotline"),
        "address": parsed.get("address"),
        "invoice_no": parsed.get("invoice_no"),
        "transaction_date": parsed["transaction_date"],
        "transaction_time": parsed.get("transaction_time"),
        "amount": parsed["amount"],
        "subtotal": parsed.get("subtotal"),
        "discount": parsed.get("discount"),
        "vat": parsed.get("vat", 0.0),
        "payment_method": parsed.get("payment_method"),
        "items": parsed.get("items", []),
        "breakdown": parsed.get("breakdown", []),
        "notes": parsed.get("notes", ""),
        "model_name": ml_res.get("model_name", "gemini-flash-lite-latest"),
        "latency_ms": ml_res.get("latency_ms", ml_res.get("execution_time_ms", 0)),
        "token_usage": ml_res.get("token_usage", {}),
        "cost_estimate": ml_res.get("cost_estimate", {}),
        "status": "ready_for_review",
    })


@app.route("/api/receipts/parse-text", methods=["POST"])
@jwt_required
def parse_text():
    data = request.json or {}
    raw_text = data.get("raw_text", "")
    if not raw_text.strip():
        return jsonify({"error": "Văn bản rỗng"}), 400
    parsed = parser.parse_all(raw_text)
    parsed["raw_text"] = raw_text
    parsed["status"] = "ready_for_review"
    return jsonify(parsed)


@app.route("/api/llm/status", methods=["GET"])
@app.route("/api/ocr/status", methods=["GET"])
def llm_status():
    return jsonify(llm_engine.get_engine_info())


@app.route("/api/llm/config", methods=["GET", "POST"])
@app.route("/api/ocr/config", methods=["GET", "POST"])
@jwt_required
def llm_config():
    if request.method == "POST":
        data = request.json or {}
        new_key = data.get("google_api_key", "").strip()
        if not new_key:
            return jsonify({"error": "Thiếu google_api_key"}), 400
        llm_engine.api_key = new_key
        os.environ["GOOGLE_API_KEY"] = new_key
        return jsonify({"success": True, "configured": True})
    key = llm_engine.api_key or ""
    masked = key[:6] + "..." + key[-4:] if len(key) > 10 else ("***" if key else "")
    return jsonify({"configured": llm_engine.is_configured(), "api_key_masked": masked})


RECEIPT_OPENAPI_PATHS = {
    "/health": {"get": {"tags": ["Receipt AI"], "summary": "Kiểm tra trạng thái Receipt AI Service", "responses": {"200": {"description": "OK"}}}},
    "/api/receipts/upload": {
        "post": {
            "tags": ["Receipt AI"],
            "summary": "Upload ảnh hóa đơn để Gemini AI + Regex bóc tách cấu trúc",
            "security": [{"BearerAuth": []}],
            "requestBody": {
                "required": True,
                "content": {"multipart/form-data": {"schema": {"type": "object", "properties": {"receipt": {"type": "string", "format": "binary"}}}}},
            },
            "responses": {"200": {"description": "Kết quả bóc tách hóa đơn"}, "401": {"description": "Chưa có JWT Token"}},
        }
    },
    "/api/receipts/parse-text": {
        "post": {
            "tags": ["Receipt AI"],
            "summary": "Bóc tách văn bản hóa đơn bằng Regex Parser",
            "security": [{"BearerAuth": []}],
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": {"type": "object", "required": ["raw_text"], "properties": {"raw_text": {"type": "string"}}}}},
            },
            "responses": {"200": {"description": "JSON cấu trúc hóa đơn"}, "401": {"description": "Chưa có JWT Token"}},
        }
    },
    "/api/llm/status": {"get": {"tags": ["LLM Config"], "summary": "Trạng thái Gemini AI Engine", "responses": {"200": {"description": "OK"}}}},
    "/api/llm/config": {
        "get": {
            "tags": ["LLM Config"],
            "summary": "Xem cấu hình API Key (masked, yêu cầu JWT)",
            "security": [{"BearerAuth": []}],
            "responses": {"200": {"description": "OK"}, "401": {"description": "Chưa có JWT Token"}},
        },
        "post": {
            "tags": ["LLM Config"],
            "summary": "Cập nhật GOOGLE_API_KEY runtime (yêu cầu JWT)",
            "security": [{"BearerAuth": []}],
            "requestBody": {"content": {"application/json": {"schema": {"type": "object", "properties": {"google_api_key": {"type": "string"}}}}}},
            "responses": {"200": {"description": "Đã lưu"}, "401": {"description": "Chưa có JWT Token"}},
        },
    },
}

register_openapi_routes(
    app,
    title="Ví Xinh - Receipt AI Extraction Service",
    version="1.0.0",
    description="Microservice 2: Bóc tách hóa đơn đa phương thức (Google Gemini Flash Lite + Regex Validator).",
    paths=RECEIPT_OPENAPI_PATHS,
    tags=[{"name": "Receipt AI"}, {"name": "LLM Config"}],
)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=SERVICE_PORT, debug=False)
