"""
Service 4: Budget, Savings & Recurring Service (Port 8004)
Phụ trách: Lê Thị Dịu
Chức năng: Quản lý hạn mức ngân sách, cảnh báo vượt ngưỡng 80%, hũ tiết kiệm và chi tiêu định kỳ.
Giao tiếp liên dịch vụ: Gọi Transaction Service qua HTTP REST (truyền kèm JWT) để tính chi tiêu thực tế.
"""
import os
import sys
from datetime import date
from pathlib import Path
from typing import Dict, List

import requests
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

SERVICE_PORT = int(os.environ.get("PORT", "8004"))
TRANSACTION_SERVICE_URL = os.environ.get("TRANSACTION_SERVICE_URL", "http://127.0.0.1:8003").rstrip("/")

DEFAULT_DB_PATH = ROOT_DIR / "data" / "services" / "budget_service.sqlite3"
DEFAULT_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
BUDGET_DB_PATH = Path(os.environ.get("BUDGET_DB_PATH", str(DEFAULT_DB_PATH)))
BUDGET_DATABASE_URL = os.environ.get("BUDGET_DATABASE_URL", "")

db = DatabaseManager(BUDGET_DB_PATH, seed_demo=False, database_url=BUDGET_DATABASE_URL or None)

app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}})


def _fetch_user_transactions(jwt_token: str) -> List[Dict]:
    """Service-to-Service HTTP call to Transaction Service."""
    try:
        resp = requests.get(
            f"{TRANSACTION_SERVICE_URL}/api/transactions",
            params={"limit": 500},
            headers={"Authorization": f"Bearer {jwt_token}"},
            timeout=5,
        )
        if resp.ok:
            data = resp.json()
            return data if isinstance(data, list) else []
    except Exception:
        pass
    return []


def _enrich_budgets_with_spent(budgets: List[Dict], jwt_token: str) -> List[Dict]:
    txs = _fetch_user_transactions(jwt_token)
    current_month = date.today().strftime("%Y-%m")
    spent_by_cat: Dict[str, float] = {}
    for t in txs:
        if t.get("type") == "expense" and str(t.get("transaction_date", "")).startswith(current_month):
            cat = t.get("category", "other")
            spent_by_cat[cat] = spent_by_cat.get(cat, 0.0) + float(t.get("amount", 0))

    enriched = []
    for b in budgets:
        item = dict(b)
        spent = spent_by_cat.get(item["category"], 0.0)
        limit_amt = float(item.get("limit_amount", 0) or 0)
        pct = round((spent / limit_amt) * 100, 1) if limit_amt > 0 else 0.0
        item["spent"] = spent
        item["percent_used"] = pct
        item["alert"] = pct >= 80.0
        enriched.append(item)
    return enriched


@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "service": "budget-service",
        "status": "healthy",
        "port": SERVICE_PORT,
        "transaction_service_url": TRANSACTION_SERVICE_URL,
        "database": "postgresql" if db.is_postgres else str(BUDGET_DB_PATH.name),
    })


@app.route("/api/budgets", methods=["GET", "POST"])
@jwt_required
def handle_budgets():
    uid = int(g.current_user["user_id"])
    if request.method == "POST":
        ensure_user_shadow(db, g.current_user)
        data = request.json or {}
        if not data.get("category") or data.get("limit_amount") is None:
            return jsonify({"error": "Thiếu category hoặc limit_amount"}), 400
        try:
            limit_amount = float(data["limit_amount"])
        except (TypeError, ValueError):
            return jsonify({"error": "Hạn mức ngân sách không hợp lệ"}), 400
        if limit_amount <= 0:
            return jsonify({"error": "Hạn mức ngân sách phải lớn hơn 0"}), 400
        budget_id = db.upsert_budget(uid, data["category"], limit_amount)
        return jsonify({"success": True, "budget_id": budget_id}), 201

    raw_budgets = db.get_budgets(user_id=uid)
    return jsonify(_enrich_budgets_with_spent(raw_budgets, g.jwt_token))


@app.route("/api/budgets/alerts", methods=["GET"])
@jwt_required
def budget_alerts():
    uid = int(g.current_user["user_id"])
    budgets = _enrich_budgets_with_spent(db.get_budgets(user_id=uid), g.jwt_token)
    alerts = [b for b in budgets if b.get("alert")]
    return jsonify({"alerts": alerts, "count": len(alerts)})


def _check_ownership(table: str, record_id: int, uid: int, label: str):
    """Kiểm tra bản ghi tồn tại và thuộc sở hữu của uid (chống lỗi IDOR)."""
    allowed_tables = {"budgets", "savings", "recurring_transactions"}
    if table not in allowed_tables:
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


@app.route("/api/budgets/<int:budget_id>", methods=["DELETE"])
@jwt_required
def delete_budget(budget_id):
    uid = int(g.current_user["user_id"])
    err = _check_ownership("budgets", budget_id, uid, "ngân sách")
    if err:
        return err
    db.delete_budget(budget_id)
    return jsonify({"success": True})


@app.route("/api/savings", methods=["GET", "POST"])
@jwt_required
def handle_savings():
    uid = int(g.current_user["user_id"])
    if request.method == "POST":
        ensure_user_shadow(db, g.current_user)
        data = dict(request.json or {})
        data["user_id"] = uid
        saving_id = db.create_saving(data)
        return jsonify({"success": True, "saving_id": saving_id}), 201
    return jsonify(db.get_savings(user_id=uid))


@app.route("/api/savings/<int:saving_id>", methods=["PUT", "DELETE"])
@jwt_required
def saving_detail(saving_id):
    uid = int(g.current_user["user_id"])
    err = _check_ownership("savings", saving_id, uid, "mục tiêu tiết kiệm")
    if err:
        return err
    if request.method == "DELETE":
        if db.delete_saving(saving_id):
            return jsonify({"success": True})
        return jsonify({"error": "Không tìm thấy"}), 404
    payload = dict(request.json or {})
    payload.pop("user_id", None)
    if db.update_saving(saving_id, payload):
        return jsonify({"success": True})
    return jsonify({"error": "Cập nhật thất bại"}), 400


@app.route("/api/recurring", methods=["GET", "POST"])
@jwt_required
def handle_recurring():
    uid = int(g.current_user["user_id"])
    if request.method == "POST":
        ensure_user_shadow(db, g.current_user)
        data = dict(request.json or {})
        data["user_id"] = uid
        rec_id = db.create_recurring(data)
        return jsonify({"success": True, "recurring_id": rec_id}), 201
    return jsonify(db.get_recurring(user_id=uid))


@app.route("/api/recurring/<int:rec_id>/toggle", methods=["POST"])
@jwt_required
def toggle_recurring(rec_id):
    uid = int(g.current_user["user_id"])
    err = _check_ownership("recurring_transactions", rec_id, uid, "khoản định kỳ")
    if err:
        return err
    if db.toggle_recurring(rec_id):
        return jsonify({"success": True})
    return jsonify({"error": "Không tìm thấy"}), 404


@app.route("/api/recurring/<int:rec_id>", methods=["DELETE"])
@jwt_required
def delete_recurring(rec_id):
    uid = int(g.current_user["user_id"])
    err = _check_ownership("recurring_transactions", rec_id, uid, "khoản định kỳ")
    if err:
        return err
    if db.delete_recurring(rec_id):
        return jsonify({"success": True})
    return jsonify({"error": "Không tìm thấy"}), 404


BUDGET_OPENAPI_PATHS = {
    "/health": {"get": {"tags": ["Budget Service"], "summary": "Kiểm tra trạng thái Budget Service", "responses": {"200": {"description": "OK"}}}},
    "/api/budgets": {
        "get": {"tags": ["Budgets"], "summary": "Lấy danh sách ngân sách kèm chi tiêu thực tế từ Transaction Service", "security": [{"BearerAuth": []}], "responses": {"200": {"description": "OK"}}},
        "post": {
            "tags": ["Budgets"],
            "summary": "Thiết lập/cập nhật hạn mức ngân sách theo danh mục",
            "security": [{"BearerAuth": []}],
            "requestBody": {"content": {"application/json": {"schema": {"type": "object", "required": ["category", "limit_amount"], "properties": {"category": {"type": "string", "example": "food"}, "limit_amount": {"type": "number", "example": 2000000}}}}}},
            "responses": {"201": {"description": "Đã lưu"}},
        },
    },
    "/api/budgets/alerts": {"get": {"tags": ["Budgets"], "summary": "Cảnh báo ngân sách đã dùng >= 80%", "security": [{"BearerAuth": []}], "responses": {"200": {"description": "Danh sách cảnh báo"}}}},
    "/api/budgets/{budget_id}": {
        "delete": {
            "tags": ["Budgets"],
            "summary": "Xóa ngân sách",
            "security": [{"BearerAuth": []}],
            "parameters": [{"name": "budget_id", "in": "path", "required": True, "schema": {"type": "integer"}}],
            "responses": {"200": {"description": "Đã xóa"}},
        }
    },
    "/api/savings": {
        "get": {"tags": ["Savings"], "summary": "Danh sách mục tiêu tiết kiệm", "security": [{"BearerAuth": []}], "responses": {"200": {"description": "OK"}}},
        "post": {
            "tags": ["Savings"],
            "summary": "Tạo mục tiêu tiết kiệm",
            "security": [{"BearerAuth": []}],
            "requestBody": {"content": {"application/json": {"schema": {"type": "object", "required": ["name", "target_amount"], "properties": {"name": {"type": "string"}, "target_amount": {"type": "number"}, "saved_amount": {"type": "number"}}}}}},
            "responses": {"201": {"description": "Đã tạo"}},
        },
    },
    "/api/recurring": {
        "get": {"tags": ["Recurring"], "summary": "Danh sách chi tiêu định kỳ", "security": [{"BearerAuth": []}], "responses": {"200": {"description": "OK"}}},
        "post": {
            "tags": ["Recurring"],
            "summary": "Tạo khoản chi định kỳ",
            "security": [{"BearerAuth": []}],
            "requestBody": {"content": {"application/json": {"schema": {"type": "object", "required": ["name", "amount"], "properties": {"name": {"type": "string"}, "amount": {"type": "number"}, "frequency": {"type": "string", "example": "monthly"}}}}}},
            "responses": {"201": {"description": "Đã tạo"}},
        },
    },
}

register_openapi_routes(
    app,
    title="Ví Xinh - Budget, Savings & Recurring Service",
    version="1.0.0",
    description="Microservice 4: Quản lý ngân sách (liên kết Transaction Service tính cảnh báo 80%), tiết kiệm và định kỳ.",
    paths=BUDGET_OPENAPI_PATHS,
    tags=[{"name": "Budgets"}, {"name": "Savings"}, {"name": "Recurring"}],
)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=SERVICE_PORT, debug=False)
