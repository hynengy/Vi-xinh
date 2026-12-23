"""
Service 3: Transaction & Sync Service (Port 8003)
Phụ trách: Lê Tiến Quân
Chức năng: Quản lý CRUD giao dịch thu/chi, lọc theo khoảng ngày, danh mục chi tiêu và đồng bộ dữ liệu đa thiết bị.
"""
import os
import sys
from datetime import datetime
from pathlib import Path

from flask import Flask, g, jsonify, request
from flask_cors import CORS

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from services.common import PHASE1_DIR  # noqa: E402
from services.common.jwt_auth import jwt_required  # noqa: E402
from services.common.openapi_helper import register_openapi_routes  # noqa: E402
from services.common.user_shadow import ensure_user_shadow  # noqa: E402

if str(PHASE1_DIR) not in sys.path:
    sys.path.insert(0, str(PHASE1_DIR))

from backend.database.db_manager import DatabaseManager  # noqa: E402

SERVICE_PORT = int(os.environ.get("PORT", "8003"))
DEFAULT_DB_PATH = ROOT_DIR / "data" / "services" / "transaction_service.sqlite3"
DEFAULT_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
TX_DB_PATH = Path(os.environ.get("TRANSACTION_DB_PATH", str(DEFAULT_DB_PATH)))
TX_DATABASE_URL = os.environ.get("TRANSACTION_DATABASE_URL", "")

db = DatabaseManager(TX_DB_PATH, seed_demo=False, database_url=TX_DATABASE_URL or None)

app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}})


@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "service": "transaction-service",
        "status": "healthy",
        "port": SERVICE_PORT,
        "database": "postgresql" if db.is_postgres else str(TX_DB_PATH.name),
    })


@app.route("/api/transactions", methods=["GET", "POST"])
@jwt_required
def handle_transactions():
    uid = int(g.current_user["user_id"])
    if request.method == "POST":
        ensure_user_shadow(db, g.current_user)
        data = dict(request.json or {})
        data["user_id"] = uid
        try:
            amount = float(data.get("amount"))
        except (TypeError, ValueError):
            return jsonify({"error": "Số tiền không hợp lệ"}), 400
        if amount <= 0:
            return jsonify({"error": "Số tiền phải lớn hơn 0"}), 400
        data["amount"] = amount
        tx_id = db.add_transaction(data)
        return jsonify({"success": True, "transaction_id": tx_id}), 201

    limit = request.args.get("limit", 100, type=int)
    txs = db.get_recent_transactions(user_id=uid, limit=limit)
    return jsonify(txs)


@app.route("/api/transactions/<int:tx_id>", methods=["DELETE"])
@jwt_required
def delete_transaction(tx_id):
    uid = int(g.current_user["user_id"])
    with db.get_connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT user_id FROM transactions WHERE id = ?", (tx_id,))
        row = cur.fetchone()
    if not row:
        return jsonify({"error": "Không tìm thấy giao dịch"}), 404
    owner_id = row["user_id"] if isinstance(row, dict) else row[0]
    if int(owner_id) != uid:
        return jsonify({"error": "Không có quyền xóa giao dịch của người dùng khác"}), 403

    db.delete_transaction(tx_id)
    return jsonify({"success": True})


@app.route("/api/transactions/range", methods=["GET"])
@jwt_required
def transactions_by_range():
    uid = int(g.current_user["user_id"])
    start_date = request.args.get("start_date", "2020-01-01")
    end_date = request.args.get("end_date", "2099-12-31")
    return jsonify(db.get_transactions_by_date_range(uid, start_date, end_date))


@app.route("/api/sync", methods=["POST"])
@jwt_required
def sync_transactions():
    uid = ensure_user_shadow(db, g.current_user)
    data = request.json or {}
    client_txs = data.get("transactions", [])
    synced_count = 0
    for tx in client_txs:
        amount = float(tx.get("amount", 0))
        if amount <= 0:
            continue
        db.add_transaction({
            "user_id": uid,
            "merchant_name": tx.get("merchant_name") or tx.get("merchantName", "Giao dịch"),
            "amount": amount,
            "type": tx.get("type", "expense"),
            "transaction_date": tx.get("transaction_date") or tx.get("transactionDate", datetime.now().strftime("%Y-%m-%d")),
            "category": tx.get("category", "other"),
            "notes": tx.get("notes", ""),
            "receipt_image_path": tx.get("receipt_image") or tx.get("receiptImagePath", ""),
        })
        synced_count += 1
    return jsonify({
        "success": True,
        "synced_count": synced_count,
        "transactions": db.get_recent_transactions(user_id=uid, limit=50),
    })


@app.route("/api/categories", methods=["GET"])
def list_categories():
    return jsonify(db.get_categories())


TRANSACTION_OPENAPI_PATHS = {
    "/health": {"get": {"tags": ["Transaction Service"], "summary": "Kiểm tra trạng thái Transaction Service", "responses": {"200": {"description": "OK"}}}},
    "/api/transactions": {
        "get": {
            "tags": ["Transactions"],
            "summary": "Lấy danh sách giao dịch của người dùng đang đăng nhập (JWT)",
            "security": [{"BearerAuth": []}],
            "parameters": [{"name": "limit", "in": "query", "schema": {"type": "integer", "default": 100}}],
            "responses": {"200": {"description": "Danh sách giao dịch"}, "401": {"description": "Chưa có JWT"}},
        },
        "post": {
            "tags": ["Transactions"],
            "summary": "Tạo mới giao dịch thu/chi (JWT)",
            "security": [{"BearerAuth": []}],
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {
                            "type": "object",
                            "required": ["merchant_name", "amount"],
                            "properties": {
                                "merchant_name": {"type": "string", "example": "WinMart"},
                                "amount": {"type": "number", "example": 125000},
                                "type": {"type": "string", "enum": ["expense", "income"], "default": "expense"},
                                "category": {"type": "string", "example": "food"},
                                "transaction_date": {"type": "string", "example": "2026-10-28"},
                                "notes": {"type": "string"},
                            },
                        }
                    }
                },
            },
            "responses": {"201": {"description": "Đã lưu giao dịch"}, "401": {"description": "Chưa có JWT"}},
        },
    },
    "/api/transactions/{tx_id}": {
        "delete": {
            "tags": ["Transactions"],
            "summary": "Xóa giao dịch thuộc quyền sở hữu của user (JWT)",
            "security": [{"BearerAuth": []}],
            "parameters": [{"name": "tx_id", "in": "path", "required": True, "schema": {"type": "integer"}}],
            "responses": {"200": {"description": "Đã xóa"}, "403": {"description": "Không phải chủ sở hữu"}, "404": {"description": "Không tìm thấy"}},
        }
    },
    "/api/transactions/range": {
        "get": {
            "tags": ["Transactions"],
            "summary": "Lọc giao dịch theo khoảng ngày (JWT)",
            "security": [{"BearerAuth": []}],
            "parameters": [
                {"name": "start_date", "in": "query", "schema": {"type": "string", "example": "2026-01-01"}},
                {"name": "end_date", "in": "query", "schema": {"type": "string", "example": "2026-12-31"}},
            ],
            "responses": {"200": {"description": "Danh sách giao dịch"}},
        }
    },
    "/api/sync": {
        "post": {
            "tags": ["Transactions"],
            "summary": "Đồng bộ giao dịch offline từ mobile/PWA",
            "security": [{"BearerAuth": []}],
            "requestBody": {"content": {"application/json": {"schema": {"type": "object", "properties": {"transactions": {"type": "array", "items": {"type": "object"}}}}}}},
            "responses": {"200": {"description": "Đồng bộ thành công"}},
        }
    },
    "/api/categories": {"get": {"tags": ["Categories"], "summary": "Danh sách danh mục chi tiêu", "responses": {"200": {"description": "OK"}}}},
}

register_openapi_routes(
    app,
    title="Ví Xinh - Transaction & Sync Service",
    version="1.0.0",
    description="Microservice 3: Quản lý giao dịch thu chi, danh mục và đồng bộ hóa dữ liệu.",
    paths=TRANSACTION_OPENAPI_PATHS,
    tags=[{"name": "Transactions"}, {"name": "Categories"}],
)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=SERVICE_PORT, debug=False)
