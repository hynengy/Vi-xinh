"""
Kiểm thử toàn diện kiến trúc 5 Microservices + API Gateway + JWT + OpenAPI/Swagger.
"""
import importlib
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from services.common.jwt_auth import create_access_token, decode_access_token  # noqa: E402


@pytest.fixture
def isolated_services(tmp_path, monkeypatch):
    """Khởi tạo 5 microservices + API Gateway với CSDL độc lập trong tmp_path."""
    monkeypatch.setenv("AUTH_DB_PATH", str(tmp_path / "auth.sqlite3"))
    monkeypatch.setenv("TRANSACTION_DB_PATH", str(tmp_path / "tx.sqlite3"))
    monkeypatch.setenv("BUDGET_DB_PATH", str(tmp_path / "budget.sqlite3"))
    monkeypatch.setenv("JWT_SECRET", "test-secret-key-2026")

    import services.common.jwt_auth as jwt_mod
    import services.auth_service.app as auth_mod
    import services.receipt_service.app as receipt_mod
    import services.transaction_service.app as tx_mod
    import services.budget_service.app as budget_mod
    import services.analytics_service.app as analytics_mod
    import services.gateway.app as gateway_mod

    for mod in (jwt_mod, auth_mod, receipt_mod, tx_mod, budget_mod, analytics_mod, gateway_mod):
        importlib.reload(mod)

    return {
        "auth": auth_mod.app,
        "receipt": receipt_mod.app,
        "transaction": tx_mod.app,
        "budget": budget_mod.app,
        "analytics": analytics_mod.app,
        "gateway": gateway_mod.app,
    }


def test_jwt_create_verify_and_expiry():
    token = create_access_token(user_id=42, email="sv@vixinh.vn", full_name="SV 05")
    claims = decode_access_token(token)
    assert claims["user_id"] == 42
    assert claims["sub"] == "42"
    assert claims["email"] == "sv@vixinh.vn"

    tampered = token[:-2] + ("AA" if not token.endswith("AA") else "BB")
    with pytest.raises(ValueError):
        decode_access_token(tampered)

    expired = create_access_token(user_id=42, expires_in=-10)
    with pytest.raises(ValueError):
        decode_access_token(expired)


def test_all_services_expose_health_and_openapi_swagger(isolated_services):
    for name in ("auth", "receipt", "transaction", "budget", "analytics"):
        with isolated_services[name].test_client() as c:
            h = c.get("/health")
            assert h.status_code == 200
            assert h.get_json()["status"] == "healthy"

            spec_res = c.get("/openapi.json")
            assert spec_res.status_code == 200
            spec = spec_res.get_json()
            assert spec["openapi"] == "3.0.3"
            assert "BearerAuth" in spec["components"]["securitySchemes"]
            assert len(spec["paths"]) >= 2

            docs_res = c.get("/docs")
            assert docs_res.status_code == 200
            assert "SwaggerUIBundle" in docs_res.get_data(as_text=True)


def test_protected_endpoints_reject_missing_or_invalid_jwt(isolated_services):
    protected_calls = [
        ("auth", "GET", "/api/users/me"),
        ("receipt", "POST", "/api/receipts/parse-text"),
        ("transaction", "GET", "/api/transactions"),
        ("budget", "GET", "/api/budgets"),
        ("analytics", "GET", "/api/stats"),
        ("gateway", "GET", "/api/transactions"),
    ]
    for svc, method, path in protected_calls:
        with isolated_services[svc].test_client() as c:
            r1 = c.open(path, method=method)
            assert r1.status_code == 401
            r2 = c.open(path, method=method, headers={"Authorization": "Bearer invalid.jwt.token"})
            assert r2.status_code == 401


def test_auth_transaction_receipt_and_ownership(isolated_services):
    # 1. Auth Service: Register -> Login -> Verify JWT
    with isolated_services["auth"].test_client() as ac:
        reg = ac.post("/api/auth/register", json={
            "full_name": "Nguyễn Văn A",
            "email": "usera@vixinh.test",
            "password": "secret123",
        })
        assert reg.status_code == 201
        token_a = reg.get_json()["access_token"]
        assert token_a

        login = ac.post("/api/auth/login", json={
            "identifier": "usera@vixinh.test",
            "password": "secret123",
        })
        assert login.status_code == 200
        assert login.get_json()["access_token"]

        me = ac.get("/api/users/me", headers={"Authorization": f"Bearer {token_a}"})
        assert me.status_code == 200
        assert me.get_json()["email"] == "usera@vixinh.test"
        assert "password_hash" not in me.get_json()

        # User B
        reg_b = ac.post("/api/auth/register", json={
            "full_name": "Nguyễn Văn B",
            "email": "userb@vixinh.test",
            "password": "secret123",
        })
        token_b = reg_b.get_json()["access_token"]

    # 2. Receipt Service: Parse receipt text with JWT
    with isolated_services["receipt"].test_client() as rc:
        parsed = rc.post(
            "/api/receipts/parse-text",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"raw_text": "WINMART\nNgay 15/12/2026\nTong thanh toan: 120.000 d"},
        )
        assert parsed.status_code == 200
        assert parsed.get_json()["amount"] == 120000.0

    # 3. Transaction Service: Create, List, Ownership check (403)
    with isolated_services["transaction"].test_client() as tc:
        created = tc.post(
            "/api/transactions",
            headers={"Authorization": f"Bearer {token_a}"},
            json={
                "merchant_name": "WinMart",
                "amount": 850000,
                "type": "expense",
                "category": "food",
                "transaction_date": "2026-12-15",
            },
        )
        assert created.status_code == 201
        tx_id = created.get_json()["transaction_id"]

        # User B cannot delete User A's transaction
        forbidden = tc.delete(f"/api/transactions/{tx_id}", headers={"Authorization": f"Bearer {token_b}"})
        assert forbidden.status_code == 403

        lst = tc.get("/api/transactions", headers={"Authorization": f"Bearer {token_a}"})
        assert lst.status_code == 200
        assert len(lst.get_json()) == 1


def test_interservice_budget_alerts_and_analytics_composition(isolated_services):
    with isolated_services["auth"].test_client() as ac:
        token = ac.post("/api/auth/register", json={
            "full_name": "Tester",
            "email": "compose@vixinh.test",
            "password": "secret123",
        }).get_json()["access_token"]

    sample_txs = [
        {
            "id": 1,
            "merchant_name": "Cơm Tấm",
            "amount": 900000,
            "type": "expense",
            "category": "food",
            "transaction_date": __import__("datetime").date.today().isoformat(),
        },
        {
            "id": 2,
            "merchant_name": "Lương",
            "amount": 5000000,
            "type": "income",
            "category": "salary",
            "transaction_date": __import__("datetime").date.today().isoformat(),
        },
    ]

    # Budget Service calls Transaction Service over HTTP -> mock _fetch_user_transactions
    with isolated_services["budget"].test_client() as bc:
        bc.post(
            "/api/budgets",
            headers={"Authorization": f"Bearer {token}"},
            json={"category": "food", "limit_amount": 1000000},
        )
        with patch("services.budget_service.app._fetch_user_transactions", return_value=sample_txs):
            alerts_res = bc.get("/api/budgets/alerts", headers={"Authorization": f"Bearer {token}"})
            assert alerts_res.status_code == 200
            alerts_data = alerts_res.get_json()
            assert alerts_data["count"] == 1
            assert alerts_data["alerts"][0]["percent_used"] == 90.0

    # Analytics Service composes Transaction + Budget Services
    sample_budgets = [{"category": "food", "limit_amount": 1000000, "spent": 900000, "alert": True}]
    with isolated_services["analytics"].test_client() as anc:
        with patch("services.analytics_service.app._fetch_transactions", return_value=sample_txs), \
             patch("services.analytics_service.app._fetch_budgets", return_value=sample_budgets):
            stats = anc.get("/api/stats", headers={"Authorization": f"Bearer {token}"})
            assert stats.status_code == 200
            sd = stats.get_json()
            assert sd["total_expense"] == 900000
            assert sd["total_income"] == 5000000
            assert sd["balance"] == 4100000
            assert sd["budget_alerts_count"] == 1


def test_api_gateway_routing_and_unified_swagger(isolated_services):
    with isolated_services["auth"].test_client() as ac:
        token = ac.post("/api/auth/register", json={
            "full_name": "GW User",
            "email": "gw@vixinh.test",
            "password": "secret123",
        }).get_json()["access_token"]

    class _FakeResp:
        def __init__(self, status_code, json_data):
            self.status_code = status_code
            self._json = json_data
            self.ok = 200 <= status_code < 400
            import json as _json
            self.content = _json.dumps(json_data).encode("utf-8")
            self.headers = {"Content-Type": "application/json"}

        def json(self):
            return self._json

    with isolated_services["gateway"].test_client() as gw:
        # Missing JWT blocked at Gateway before upstream
        blocked = gw.get("/api/budgets")
        assert blocked.status_code == 401

        # Route via Gateway to Transaction Service
        with patch("services.gateway.app.requests.request", return_value=_FakeResp(200, [{"id": 1}])) as mock_req:
            ok_res = gw.get("/api/transactions", headers={"Authorization": f"Bearer {token}"})
            assert ok_res.status_code == 200
            assert mock_req.called
            assert ":8003/api/transactions" in mock_req.call_args.kwargs["url"]

        # Unified Swagger UI renders
        docs = gw.get("/docs")
        assert docs.status_code == 200
        assert "SwaggerUIBundle" in docs.get_data(as_text=True)


def test_budget_ownership_and_llm_config_auth(isolated_services):
    """Kiểm thử chặn lỗi IDOR trên savings/recurring và chặn truy cập ẩn danh /api/llm/config."""
    with isolated_services["auth"].test_client() as ac:
        token_a = ac.post("/api/auth/register", json={
            "full_name": "Owner A",
            "email": "ownera@vixinh.test",
            "password": "secret123",
        }).get_json()["access_token"]
        token_b = ac.post("/api/auth/register", json={
            "full_name": "Attacker B",
            "email": "attackerb@vixinh.test",
            "password": "secret123",
        }).get_json()["access_token"]

    hdr_a = {"Authorization": f"Bearer {token_a}"}
    hdr_b = {"Authorization": f"Bearer {token_b}"}

    with isolated_services["budget"].test_client() as bc:
        # User A creates saving & recurring
        sav_res = bc.post("/api/savings", headers=hdr_a, json={
            "name": "Mua laptop",
            "target_amount": 15000000,
        })
        assert sav_res.status_code == 201
        sav_id = sav_res.get_json()["saving_id"]

        rec_res = bc.post("/api/recurring", headers=hdr_a, json={
            "name": "Netflix",
            "amount": 180000,
            "frequency": "monthly",
        })
        assert rec_res.status_code == 201
        rec_id = rec_res.get_json()["recurring_id"]

        # User B MUST be blocked with 403 on User A's saving & recurring
        assert bc.put(f"/api/savings/{sav_id}", headers=hdr_b, json={"saved_amount": 0}).status_code == 403
        assert bc.delete(f"/api/savings/{sav_id}", headers=hdr_b).status_code == 403
        assert bc.post(f"/api/recurring/{rec_id}/toggle", headers=hdr_b).status_code == 403
        assert bc.delete(f"/api/recurring/{rec_id}", headers=hdr_b).status_code == 403

        # User A can manage their own records
        assert bc.put(f"/api/savings/{sav_id}", headers=hdr_a, json={"saved_amount": 500000}).status_code == 200
        assert bc.post(f"/api/recurring/{rec_id}/toggle", headers=hdr_a).status_code == 200
        assert bc.delete(f"/api/savings/{sav_id}", headers=hdr_a).status_code == 200
        assert bc.delete(f"/api/recurring/{rec_id}", headers=hdr_a).status_code == 200

    # /api/llm/config and /api/ocr/config MUST reject unauthenticated requests
    with isolated_services["receipt"].test_client() as rc:
        assert rc.get("/api/llm/config").status_code == 401
        assert rc.post("/api/llm/config", json={"google_api_key": "fake-key"}).status_code == 401
        assert rc.post("/api/ocr/config", json={"google_api_key": "fake-key"}).status_code == 401
        assert rc.get("/api/llm/config", headers=hdr_a).status_code == 200

    with isolated_services["gateway"].test_client() as gw:
        assert gw.get("/api/llm/config").status_code == 401
        assert gw.post("/api/llm/config", json={"google_api_key": "fake-key"}).status_code == 401
        assert gw.post("/api/ocr/config", json={"google_api_key": "fake-key"}).status_code == 401


def test_validation_and_upstream_failure_handling(isolated_services):
    """Kiểm thử GD04, GD05 (amount <= 0 / không phải số), KH04 (limit âm) và TH06 (upstream lỗi -> 503)."""
    import requests as _req

    with isolated_services["auth"].test_client() as ac:
        token = ac.post("/api/auth/register", json={
            "full_name": "Validator",
            "email": "validator@vixinh.test",
            "password": "secret123",
        }).get_json()["access_token"]
    hdr = {"Authorization": f"Bearer {token}"}

    with isolated_services["transaction"].test_client() as tc:
        assert tc.post("/api/transactions", headers=hdr, json={"merchant_name": "Zero", "amount": 0}).status_code == 400
        assert tc.post("/api/transactions", headers=hdr, json={"merchant_name": "Bad", "amount": "abc"}).status_code == 400
        assert tc.post("/api/transactions", headers=hdr, json={"merchant_name": "Neg", "amount": -500}).status_code == 400

    with isolated_services["budget"].test_client() as bc:
        assert bc.post("/api/budgets", headers=hdr, json={"category": "food", "limit_amount": -5000}).status_code == 400
        assert bc.post("/api/budgets", headers=hdr, json={"category": "food", "limit_amount": 0}).status_code == 400
        assert bc.post("/api/budgets", headers=hdr, json={"category": "food", "limit_amount": "xyz"}).status_code == 400

    with isolated_services["analytics"].test_client() as anc:
        with patch("services.analytics_service.app.requests.get", side_effect=_req.ConnectionError("down")):
            for path in ("/api/stats", "/api/stats/chart", "/api/ai/spending-summary"):
                r = anc.get(path, headers=hdr)
                assert r.status_code == 503
                assert r.get_json()["error_code"] == "upstream_unavailable"
