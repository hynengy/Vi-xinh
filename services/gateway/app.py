"""
API Gateway (Port 8000) - Cổng vào duy nhất cho hệ thống 5 Microservices Ví Xinh.
Chức năng:
1. Reverse Proxy / Routing request từ Web & Mobile APK tới đúng 5 Microservices độc lập.
2. Kiểm tra tập trung Bearer JWT Token ở lớp Gateway cho các route bảo vệ.
3. Tổng hợp /health của toàn bộ 5 dịch vụ.
4. Hợp nhất đặc tả OpenAPI 3.0.3 từ cả 5 dịch vụ thành Swagger UI tập trung tại /docs.
5. Phục vụ giao diện Web Frontend (index.html, review.html, js/, css/).
"""
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import requests
from flask import Flask, Response, jsonify, request, send_from_directory
from flask_cors import CORS

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from services.common import PHASE1_DIR  # noqa: E402
from services.common.jwt_auth import decode_access_token, extract_bearer_token  # noqa: E402
from services.common.openapi_helper import SWAGGER_UI_TEMPLATE, build_openapi_spec  # noqa: E402

GATEWAY_PORT = int(os.environ.get("PORT", "8000"))
FRONTEND_DIR = PHASE1_DIR / "frontend"

SERVICE_URLS = {
    "auth": os.environ.get("AUTH_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/"),
    "receipt": os.environ.get("RECEIPT_SERVICE_URL", "http://127.0.0.1:8002").rstrip("/"),
    "transaction": os.environ.get("TRANSACTION_SERVICE_URL", "http://127.0.0.1:8003").rstrip("/"),
    "budget": os.environ.get("BUDGET_SERVICE_URL", "http://127.0.0.1:8004").rstrip("/"),
    "analytics": os.environ.get("ANALYTICS_SERVICE_URL", "http://127.0.0.1:8005").rstrip("/"),
}

PUBLIC_PREFIXES = (
    "/api/auth/login",
    "/api/auth/register",
    "/api/auth/otp/",
    "/api/auth/reset-password",
    "/api/auth/google",
    "/api/categories",
    "/api/llm/status",
    "/api/ocr/status",
)

ROUTE_TABLE: Tuple[Tuple[str, str], ...] = (
    ("/api/auth/", "auth"),
    ("/api/users", "auth"),
    ("/api/receipts", "receipt"),
    ("/api/llm", "receipt"),
    ("/api/ocr", "receipt"),
    ("/api/transactions", "transaction"),
    ("/api/sync", "transaction"),
    ("/api/categories", "transaction"),
    ("/api/budgets", "budget"),
    ("/api/savings", "budget"),
    ("/api/recurring", "budget"),
    ("/api/stats", "analytics"),
    ("/api/ai/", "analytics"),
)

HOP_BY_HOP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "host",
    "content-length",
}

app = Flask(__name__, static_folder=str(FRONTEND_DIR), static_url_path="")
CORS(app, resources={r"/*": {"origins": "*"}})


def _resolve_target_service(path: str) -> Optional[str]:
    for prefix, service_key in ROUTE_TABLE:
        if path.startswith(prefix):
            return service_key
    return None


def _is_public_api(path: str) -> bool:
    return any(path.startswith(p) for p in PUBLIC_PREFIXES)


@app.route("/health", methods=["GET"])
def gateway_health():
    services_health: Dict[str, Any] = {}
    all_ok = True
    for name, base_url in SERVICE_URLS.items():
        try:
            r = requests.get(f"{base_url}/health", timeout=2)
            services_health[name] = r.json() if r.ok else {"status": "unhealthy", "code": r.status_code}
            if not r.ok:
                all_ok = False
        except Exception as exc:
            services_health[name] = {"status": "unreachable", "error": str(exc)}
            all_ok = False

    return jsonify({
        "gateway": "vixinh-api-gateway",
        "status": "healthy" if all_ok else "degraded",
        "port": GATEWAY_PORT,
        "services": services_health,
    }), (200 if all_ok else 503)


@app.route("/openapi.json", methods=["GET"])
def unified_openapi():
    merged_paths: Dict[str, Any] = {
        "/health": {
            "get": {
                "tags": ["API Gateway"],
                "summary": "Tổng hợp trạng thái API Gateway và 5 Microservices",
                "responses": {"200": {"description": "Toàn bộ hệ thống khỏe mạnh"}},
            }
        }
    }
    merged_tags = [{"name": "API Gateway"}]
    seen_tags = {"API Gateway"}

    for base_url in SERVICE_URLS.values():
        try:
            r = requests.get(f"{base_url}/openapi.json", timeout=2)
            if not r.ok:
                continue
            sub_spec = r.json()
            for p, methods in sub_spec.get("paths", {}).items():
                if p == "/health":
                    continue
                merged_paths[p] = methods
            for tag in sub_spec.get("tags", []):
                tname = tag.get("name")
                if tname and tname not in seen_tags:
                    seen_tags.add(tname)
                    merged_tags.append(tag)
        except Exception:
            continue

    spec = build_openapi_spec(
        title="Ví Xinh - Unified API Gateway (5 Microservices)",
        version="1.0.0",
        description="Cổng API Gateway hợp nhất tài liệu OpenAPI của 5 Microservices: Auth, Receipt AI, Transaction, Budget, Analytics.",
        paths=merged_paths,
        tags=merged_tags,
    )
    return jsonify(spec)


@app.route("/docs", methods=["GET"])
def unified_swagger():
    html = SWAGGER_UI_TEMPLATE.format(
        title="Ví Xinh - API Gateway (5 Microservices)",
        spec_url="/openapi.json",
    )
    return Response(html, mimetype="text/html")


@app.route("/api/<path:subpath>", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"])
def proxy_api(subpath: str):
    if request.method == "OPTIONS":
        return ("", 204)

    full_path = f"/api/{subpath}"
    service_key = _resolve_target_service(full_path)
    if not service_key:
        return jsonify({"error": f"Không tìm thấy dịch vụ cho đường dẫn {full_path}"}), 404

    if not _is_public_api(full_path):
        token = extract_bearer_token()
        if not token:
            return jsonify({
                "error": "API Gateway: Thiếu Bearer JWT Token trong header Authorization",
                "error_code": "missing_token",
            }), 401
        try:
            decode_access_token(token)
        except ValueError as exc:
            return jsonify({
                "error": f"API Gateway: JWT Token không hợp lệ ({exc})",
                "error_code": "invalid_token",
            }), 401

    target_url = f"{SERVICE_URLS[service_key]}{full_path}"
    fwd_headers = {
        k: v for k, v in request.headers.items() if k.lower() not in HOP_BY_HOP_HEADERS
    }
    fwd_headers["X-Forwarded-By"] = "vixinh-api-gateway"

    upstream_timeout = 120 if service_key == "receipt" else 60
    try:
        upstream = requests.request(
            method=request.method,
            url=target_url,
            params=request.args,
            headers=fwd_headers,
            data=request.get_data(),
            timeout=upstream_timeout,
        )
    except requests.RequestException as exc:
        return jsonify({
            "error": f"Không thể kết nối tới {service_key}-service: {exc}",
            "error_code": "service_unavailable",
        }), 502

    resp_headers = [
        (k, v) for k, v in upstream.headers.items() if k.lower() not in HOP_BY_HOP_HEADERS
    ]
    return Response(upstream.content, status=upstream.status_code, headers=resp_headers)


@app.route("/", methods=["GET"])
def index():
    return send_from_directory(str(FRONTEND_DIR), "index.html")


@app.route("/review", methods=["GET"])
def review():
    return send_from_directory(str(FRONTEND_DIR), "review.html")


@app.route("/<path:filename>", methods=["GET"])
def serve_static(filename: str):
    target = FRONTEND_DIR / filename
    if target.is_file():
        return send_from_directory(str(FRONTEND_DIR), filename)
    return jsonify({"error": "Not found"}), 404


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=GATEWAY_PORT, debug=False)
