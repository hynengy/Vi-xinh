"""
Service 5: Analytics & AI Financial Advisor Service (Port 8005)
Phụ trách: Nguyễn Việt Anh
Chức năng: Service Composition - gọi Transaction Service & Budget Service qua HTTP để thống kê Dashboard,
vẽ dữ liệu biểu đồ theo tháng và gọi Gemini AI đưa ra lời khuyên tài chính cá nhân hóa.
"""
import os
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import requests
from flask import Flask, g, jsonify, request
from flask_cors import CORS

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from services.common import PHASE1_DIR  # noqa: E402
from services.common.jwt_auth import jwt_required  # noqa: E402
from services.common.openapi_helper import register_openapi_routes  # noqa: E402

if str(PHASE1_DIR) not in sys.path:
    sys.path.insert(0, str(PHASE1_DIR))

from backend.llm.gemini_extractor import ReceiptLLMExtractor  # noqa: E402

SERVICE_PORT = int(os.environ.get("PORT", "8005"))
TRANSACTION_SERVICE_URL = os.environ.get("TRANSACTION_SERVICE_URL", "http://127.0.0.1:8003").rstrip("/")
BUDGET_SERVICE_URL = os.environ.get("BUDGET_SERVICE_URL", "http://127.0.0.1:8004").rstrip("/")

llm_engine = ReceiptLLMExtractor()

app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}})


def _fetch_transactions(jwt_token: str) -> Optional[List[Dict]]:
    try:
        r = requests.get(
            f"{TRANSACTION_SERVICE_URL}/api/transactions",
            params={"limit": 500},
            headers={"Authorization": f"Bearer {jwt_token}"},
            timeout=5,
        )
        if r.ok and isinstance(r.json(), list):
            return r.json()
    except Exception:
        pass
    return None


def _fetch_budgets(jwt_token: str) -> List[Dict]:
    try:
        r = requests.get(
            f"{BUDGET_SERVICE_URL}/api/budgets",
            headers={"Authorization": f"Bearer {jwt_token}"},
            timeout=5,
        )
        if r.ok and isinstance(r.json(), list):
            return r.json()
    except Exception:
        pass
    return []


@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "service": "analytics-ai-service",
        "status": "healthy",
        "port": SERVICE_PORT,
        "upstream": {
            "transaction_service": TRANSACTION_SERVICE_URL,
            "budget_service": BUDGET_SERVICE_URL,
        },
        "gemini_configured": llm_engine.is_configured(),
    })


@app.route("/api/stats", methods=["GET"])
@jwt_required
def get_stats():
    txs = _fetch_transactions(g.jwt_token)
    if txs is None:
        return jsonify({
            "error": "Không thể kết nối Transaction Service để tổng hợp thống kê",
            "error_code": "upstream_unavailable",
        }), 503
    budgets = _fetch_budgets(g.jwt_token)
    total_expense = sum(float(t.get("amount", 0)) for t in txs if t.get("type") == "expense")
    total_income = sum(float(t.get("amount", 0)) for t in txs if t.get("type") == "income")

    by_category: Dict[str, float] = defaultdict(float)
    for t in txs:
        if t.get("type") == "expense":
            by_category[t.get("category", "other")] += float(t.get("amount", 0))

    current_month = datetime.now().strftime("%Y-%m")
    monthly_expense = sum(
        float(t.get("amount", 0)) for t in txs
        if t.get("type") == "expense" and str(t.get("transaction_date", "")).startswith(current_month)
    )
    monthly_income = sum(
        float(t.get("amount", 0)) for t in txs
        if t.get("type") == "income" and str(t.get("transaction_date", "")).startswith(current_month)
    )

    return jsonify({
        "total_expense": total_expense,
        "total_spent": total_expense,
        "total_income": total_income,
        "balance": total_income - total_expense,
        "monthly_expense": monthly_expense,
        "monthly_income": monthly_income,
        "transaction_count": len(txs),
        "budget_alerts_count": sum(1 for b in budgets if b.get("alert")),
        "by_category": dict(by_category),
    })


@app.route("/api/stats/chart", methods=["GET"])
@jwt_required
def get_chart():
    months = request.args.get("months", 6, type=int)
    txs = _fetch_transactions(g.jwt_token)
    if txs is None:
        return jsonify({
            "error": "Không thể kết nối Transaction Service để tổng hợp biểu đồ",
            "error_code": "upstream_unavailable",
        }), 503
    monthly: Dict[str, Dict[str, float]] = defaultdict(lambda: {"expense": 0.0, "income": 0.0})
    for t in txs:
        ym = str(t.get("transaction_date") or datetime.now().strftime("%Y-%m"))[:7]
        kind = "income" if t.get("type") == "income" else "expense"
        monthly[ym][kind] += float(t.get("amount", 0))

    sorted_keys = sorted(monthly.keys())[-months:]
    return jsonify([
        {"month": k, "expense": monthly[k]["expense"], "income": monthly[k]["income"]}
        for k in sorted_keys
    ])


@app.route("/api/ai/spending-summary", methods=["POST", "GET"])
@jwt_required
def ai_spending_summary():
    data = request.json if request.is_json else {}
    client_txs = data.get("transactions")
    if client_txs and isinstance(client_txs, list):
        txs = [
            {
                "type": t.get("type", "expense"),
                "amount": float(t.get("amt") or t.get("amount") or 0),
                "category": t.get("cat") or t.get("category") or "other",
                "merchant_name": t.get("name") or t.get("merchant_name") or "Chi tiêu",
            }
            for t in client_txs
        ]
    else:
        txs = _fetch_transactions(g.jwt_token)
        if txs is None:
            return jsonify({
                "error": "Không thể kết nối Transaction Service để phân tích chi tiêu",
                "error_code": "upstream_unavailable",
            }), 503

    budgets = _fetch_budgets(g.jwt_token)
    user_name = data.get("user_name") or g.current_user.get("full_name") or "Bạn"

    expense_txs = [t for t in txs if t.get("type") == "expense"]
    income_txs = [t for t in txs if t.get("type") == "income"]
    total_expense = sum(float(t.get("amount", 0)) for t in expense_txs)
    total_income = sum(float(t.get("amount", 0)) for t in income_txs)

    cat_map: Dict[str, float] = {}
    for t in expense_txs:
        c = t.get("category", "other")
        cat_map[c] = cat_map.get(c, 0.0) + float(t.get("amount", 0))

    sorted_cats = sorted(cat_map.items(), key=lambda x: x[1], reverse=True)
    top_cat = sorted_cats[0][0] if sorted_cats else "food"
    top_cat_amt = sorted_cats[0][1] if sorted_cats else 0.0

    top_txs = sorted(expense_txs, key=lambda x: float(x.get("amount", 0)), reverse=True)[:5]
    top_str = "; ".join(f"{t.get('merchant_name', 'Chi tiêu')}: {int(float(t.get('amount', 0))):,} ₫" for t in top_txs)
    cat_str = "; ".join(
        f"{k}: {int(v):,} ₫ ({(v / total_expense * 100):.1f}%)" for k, v in cat_map.items()
    ) if total_expense > 0 else "Chưa có chi tiêu"

    alert_cats = [b["category"] for b in budgets if b.get("alert")]
    summary_input = (
        f"Người dùng: {user_name}.\n"
        f"Tổng thu nhập: {int(total_income):,} VNĐ.\n"
        f"Tổng chi tiêu ({len(expense_txs)} giao dịch): {int(total_expense):,} VNĐ.\n"
        f"Cơ cấu danh mục: {cat_str}.\n"
        f"Ngân sách sắp vượt ngưỡng (>=80%): {', '.join(alert_cats) if alert_cats else 'Không có'}.\n"
        f"Top chi tiêu: {top_str or 'Chưa có'}.\n"
    )

    req_key = (request.headers.get("X-Google-Api-Key") or request.headers.get("X-Gemini-Api-Key") or "").strip()
    if req_key and not llm_engine.is_configured():
        llm_engine.api_key = req_key

    res = llm_engine.generate_ai_financial_advice(summary_input)
    res["total_expense"] = total_expense
    res["total_income"] = total_income
    res["transaction_count"] = len(expense_txs)
    res["categories"] = cat_map
    res["budget_alerts"] = alert_cats
    res["suggested_budget_limit"] = max(500000, int(round(top_cat_amt * 0.85, -5))) if top_cat_amt > 0 else 2000000
    res["top_category"] = top_cat
    return jsonify(res)


ANALYTICS_OPENAPI_PATHS = {
    "/health": {"get": {"tags": ["Analytics Service"], "summary": "Kiểm tra trạng thái Analytics Service", "responses": {"200": {"description": "OK"}}}},
    "/api/stats": {"get": {"tags": ["Analytics"], "summary": "Tổng hợp thu chi & cảnh báo ngân sách (Service Composition)", "security": [{"BearerAuth": []}], "responses": {"200": {"description": "Số liệu Dashboard"}}}},
    "/api/stats/chart": {
        "get": {
            "tags": ["Analytics"],
            "summary": "Dữ liệu biểu đồ thu/chi theo tháng",
            "security": [{"BearerAuth": []}],
            "parameters": [{"name": "months", "in": "query", "schema": {"type": "integer", "default": 6}}],
            "responses": {"200": {"description": "Mảng dữ liệu theo tháng"}},
        }
    },
    "/api/ai/spending-summary": {
        "get": {"tags": ["AI Advisor"], "summary": "Phân tích chi tiêu & đề xuất tiết kiệm bằng Gemini AI", "security": [{"BearerAuth": []}], "responses": {"200": {"description": "Lời khuyên AI"}}},
        "post": {"tags": ["AI Advisor"], "summary": "Phân tích danh sách giao dịch bằng Gemini AI", "security": [{"BearerAuth": []}], "responses": {"200": {"description": "Lời khuyên AI"}}},
    },
}

register_openapi_routes(
    app,
    title="Ví Xinh - Analytics & AI Financial Advisor Service",
    version="1.0.0",
    description="Microservice 5: Tổng hợp dữ liệu liên dịch vụ (Transaction + Budget) và phân tích tài chính bằng Gemini AI.",
    paths=ANALYTICS_OPENAPI_PATHS,
    tags=[{"name": "Analytics"}, {"name": "AI Advisor"}],
)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=SERVICE_PORT, debug=False)
