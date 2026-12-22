# Kiến Trúc Hướng Dịch Vụ (Microservices) - Ví Xinh (SOSD 2026)

Hệ thống **Ví Xinh** được thiết kế theo kiến trúc **Microservices + API Gateway**, gồm **5 dịch vụ độc lập** giao tiếp qua REST JSON, bảo mật bằng **JWT (HS256)**, tài liệu hóa bằng **OpenAPI 3.0.3 / Swagger UI**, và đóng gói triển khai qua **Docker & Docker Compose**.

## 1. Sơ Đồ Kiến Trúc Tổng Thể

```mermaid
flowchart TB
    Client["Web PWA / Android APK / Postman"] -->|"HTTPS / REST + Bearer JWT"| GW["API Gateway (:8000)<br/>Routing • JWT Guard • Unified Swagger (/docs)"]

    GW -->|"/api/auth/*, /api/users/*"| S1["1. Auth & User Service (:8001)<br/>JWT Issuer • OTP • Profile"]
    GW -->|"/api/receipts/*, /api/llm/*"| S2["2. Receipt AI Service (:8002)<br/>Gemini Multimodal + Regex"]
    GW -->|"/api/transactions*, /api/sync, /api/categories"| S3["3. Transaction Service (:8003)<br/>CRUD Thu Chi & Đồng Bộ"]
    GW -->|"/api/budgets*, /api/savings*, /api/recurring*"| S4["4. Budget & Planning Service (:8004)<br/>Ngân Sách • Tiết Kiệm • Định Kỳ"]
    GW -->|"/api/stats*, /api/ai/*"| S5["5. Analytics & AI Advisor (:8005)<br/>Thống Kê & Cố Vấn Tài Chính"]

    S1 --- DB1[("auth_service.sqlite3")]
    S3 --- DB3[("transaction_service.sqlite3")]
    S4 --- DB4[("budget_service.sqlite3")]

    S1 -->|"SMTP"| SMTP["Gmail SMTP"]
    S2 -->|"HTTPS"| GEM["Google Gemini API"]
    S5 -->|"HTTPS"| GEM

    S4 -->|"HTTP GET + JWT (tính chi tiêu thực tế)"| S3
    S5 -->|"HTTP GET + JWT (Service Composition)"| S3
    S5 -->|"HTTP GET + JWT (Service Composition)"| S4
```

## 2. Phân Công 5 Dịch Vụ Độc Lập (5 Thành Viên)

| STT | Dịch vụ | Port | CSDL riêng | Thành viên phụ trách | Swagger UI |
| :-: | :--- | :---: | :--- | :--- | :--- |
| 1 | **Auth & User Service** | `8001` | `auth_service.sqlite3` | Lê Ngọc Duy | `http://localhost:8001/docs` |
| 2 | **Receipt AI Extraction Service** | `8002` | Stateless | Nguyễn Thúy Hiền | `http://localhost:8002/docs` |
| 3 | **Transaction & Sync Service** | `8003` | `transaction_service.sqlite3` | Lê Tiến Quân | `http://localhost:8003/docs` |
| 4 | **Budget, Savings & Recurring Service** | `8004` | `budget_service.sqlite3` | Lê Thị Dịu | `http://localhost:8004/docs` |
| 5 | **Analytics & AI Advisor Service** | `8005` | Stateless (Orchestrator) | Nguyễn Việt Anh | `http://localhost:8005/docs` |
| - | **API Gateway** | `8000` | - | Toàn nhóm | `http://localhost:8000/docs` |

## 3. Luồng Xác Thực JWT (Authentication & Authorization)

1. Client gọi `POST /api/auth/login`, `POST /api/auth/register` hoặc `POST /api/auth/google` (Google OAuth 2.0; thiết bị di động/WebView dùng `POST /api/auth/google/callback` ở chế độ `redirect`) qua API Gateway (`:8000`).
2. **Auth Service** kiểm tra mật khẩu (băm bằng PBKDF2/Werkzeug) hoặc xác thực Google ID Token và phát hành **JWT Token (HS256)** chứa `sub`, `user_id`, `email`, `full_name`, `role`, `iat`, `exp`.
3. Chức năng quên mật khẩu gửi mã **OTP thật qua Gmail SMTP** (`POST /api/auth/otp/send`), lưu trong bảng `otp_codes` dùng chung giữa các worker (không trả mã OTP trực tiếp về client).
4. Client đính kèm header `Authorization: Bearer <access_token>` cho mọi yêu cầu tiếp theo.
5. **API Gateway** kiểm tra chữ ký và hạn dùng JWT trước khi định tuyến; các microservice phía sau tiếp tục xác thực lại JWT (`@jwt_required`) và trích xuất `user_id` trực tiếp từ token (ngăn truy cập chéo dữ liệu người dùng khác).

## 4. Hướng Dẫn Chạy Hệ Thống

### Cách 1: Bằng Docker Compose (khuyên dùng khi nộp/demo Docker)
```bash
docker compose up --build
```
- Web App: `http://localhost:8000`
- Swagger UI hợp nhất toàn hệ thống: `http://localhost:8000/docs`
- Health Check tổng hợp: `http://localhost:8000/health`

### Cách 2: Chạy trực tiếp bằng Python trên máy cục bộ
```bash
python run_microservices.py
```

### Cách 3: Chạy kiểm thử tự động (Unit + Integration Microservices)
```bash
pytest -v
```
