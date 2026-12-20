"""
OpenAPI 3.0.3 Spec & Swagger UI helper for all Ví Xinh Microservices and API Gateway.
Serves /openapi.json and /docs on every service cleanly.
"""
from typing import Any, Dict, List, Optional

from flask import Flask, Response, jsonify

SWAGGER_UI_TEMPLATE = """<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{title} - Swagger UI</title>
  <link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@5/swagger-ui.css" />
  <style>
    body {{ margin: 0; background: #f8fafc; font-family: system-ui, -apple-system, sans-serif; }}
    .vx-topbar {{
      background: #0f172a; color: #fff; padding: 10px 20px;
      display: flex; align-items: center; justify-content: space-between; font-size: 14px;
    }}
    .vx-topbar code {{ background: rgba(255,255,255,0.12); padding: 2px 8px; border-radius: 6px; }}
  </style>
</head>
<body>
  <div class="vx-topbar">
    <div><strong>Ví Xinh OpenAPI / Swagger UI</strong> &mdash; {title}</div>
    <div>Spec: <a href="{spec_url}" style="color:#38bdf8">{spec_url}</a></div>
  </div>
  <div id="swagger-ui"></div>
  <script src="https://unpkg.com/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
  <script>
    window.onload = function() {{
      if (window.SwaggerUIBundle) {{
        window.ui = SwaggerUIBundle({{
          url: "{spec_url}",
          dom_id: '#swagger-ui',
          deepLinking: true,
          persistAuthorization: true,
          presets: [SwaggerUIBundle.presets.apis]
        }});
      }} else {{
        document.getElementById('swagger-ui').innerHTML =
          '<div style="padding:24px">Không tải được CDN Swagger UI. Xem đặc tả JSON trực tiếp tại <a href="{spec_url}">{spec_url}</a>.</div>';
      }}
    }};
  </script>
</body>
</html>
"""


def build_openapi_spec(
    title: str,
    version: str,
    description: str,
    paths: Dict[str, Any],
    servers: Optional[List[Dict[str, str]]] = None,
    tags: Optional[List[Dict[str, str]]] = None,
) -> Dict[str, Any]:
    return {
        "openapi": "3.0.3",
        "info": {
            "title": title,
            "version": version,
            "description": description,
        },
        "servers": servers or [{"url": "/"}],
        "tags": tags or [],
        "components": {
            "securitySchemes": {
                "BearerAuth": {
                    "type": "http",
                    "scheme": "bearer",
                    "bearerFormat": "JWT",
                    "description": "Nhập JWT Token nhận được từ POST /api/auth/login hoặc /api/auth/register",
                }
            }
        },
        "paths": paths,
    }


def register_openapi_routes(
    app: Flask,
    title: str,
    version: str,
    description: str,
    paths: Dict[str, Any],
    tags: Optional[List[Dict[str, str]]] = None,
) -> None:
    spec = build_openapi_spec(
        title=title,
        version=version,
        description=description,
        paths=paths,
        tags=tags,
    )

    @app.route("/openapi.json", methods=["GET"])
    def openapi_json():
        return jsonify(spec)

    @app.route("/docs", methods=["GET"])
    def swagger_ui():
        html = SWAGGER_UI_TEMPLATE.format(title=title, spec_url="/openapi.json")
        return Response(html, mimetype="text/html")
