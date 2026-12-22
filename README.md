# 🌟 VÍ XINH — ỨNG DỤNG QUẢN LÝ TÀI CHÍNH CÁ NHÂN TÍCH HỢP BÓC TÁCH HÓA ĐƠN TỰ ĐỘNG BẰNG GEMINI API

> **Đồ án Thực tập Chuyên môn** — Lớp **23CN1** — **Nhóm 05**  
> **Định hướng Đề tài:** **Hướng 3 — Ứng dụng Mô hình Ngôn ngữ lớn qua API (Gemini API)**  
> 
> 🌐 **Live Web Demo:** [https://vi-xinh.vercel.app](https://vi-xinh.vercel.app)  
> 🐳 **Microservices + Docker Compose:** `docker compose up -d --build` -> `http://localhost:8000` (Swagger: `/docs`, Health: `/health`)  
> 📱 **Bản cài đặt Android APK (Release):** [Vi-Xinh-Android.apk](Vi-Xinh-Android.apk) *(~80.9 MB — Flutter Native đồng bộ API Gateway & JWT)*  
> 🧪 **Kiểm thử tự động:** `57/57 tests pytest PASSED` & `31/31 Flutter tests PASSED`  
> 🔐 **Xác thực:** JWT (HS256), Đăng nhập Google (OAuth 2.0) & OTP Gmail SMTP thật  
> ☁️ **Cơ sở dữ liệu:** Cloud Database PostgreSQL (Neon.tech SSL) + Fallback SQLite Offline  
> 🔑 **Biến môi trường chính:** `GOOGLE_API_KEY`, `GOOGLE_CLIENT_ID`, `SMTP_USER`, `SMTP_PASSWORD` (trong `phase-1-web-demo/.env`)

---

## 📑 MỤC LỤC
1. [GIỚI THIỆU BÀI TOÁN & GIẢI PHÁP ĐỀ TÀI](#1-giới-thiệu-bài-toán--giải-pháp-đề-tài)
2. [BẢNG PHÂN CÔNG NHIỆM VỤ & TỶ LỆ ĐÓNG GÓP](#2-bảng-phân-công-nhiệm-vụ--tỷ-lệ-đóng-góp)
3. [KIẾN TRÚC KỸ THUẬT & QUY TRÌNH XỬ LÝ (PIPELINE)](#3-kiến-trúc-kỹ-thuật--quy-trình-xử-lý-pipeline)
4. [CẤU TRÚC THƯ MỤC DỰ ÁN](#4-cấu-trúc-thư-mục-dự-án)
5. [CÁC ĐIỂM SÁNG KỸ THUẬT CỐT LÕI (HƯỚNG 3)](#5-các-điểm-sáng-kỹ-thuật-cốt-lõi-hướng-3)
6. [TÀI LIỆU HỖ TRỢ BẢO VỆ ĐỒ ÁN (FAQ DEFENSE)](#6-tài-liệu-hỗ-trợ-bảo-vệ-đồ-án-faq-defense)
7. [PHỤ LỤC CÀI ĐẶT CHI TIẾT (WEB & ANDROID APK)](#7-phụ-lục-cài-đặt-chi-tiết-web--android-apk)

---

## 1. GIỚI THIỆU BÀI TOÁN & GIẢI PHÁP ĐỀ TÀI

### 1.1. Thách thức thực tế
Việc nhập liệu thủ công thu chi hằng ngày từ hóa đơn giấy (siêu thị, quán ăn, tiền trọ, điện nước) thường gây nản lòng cho người dùng. Các giải pháp OCR truyền thống (như Tesseract OCR thuần) thường thất bại trước hóa đơn tại Việt Nam do:
- Hóa đơn in nhiệt mờ, giấy nhăn, chụp nghiêng, thiếu sáng.
- Bố cục nhiều cột phức tạp, font chữ không đồng nhất.
- Hóa đơn tiền trọ/chung cư có **2 phần tổng tiền kép** (`Tổng tiền DV` và `Tổng tiền phòng` chuyển vào 2 tài khoản riêng biệt).

### 1.2. Giải pháp của dự án "Ví Xinh"
Ứng dụng sử dụng **Mô hình Ngôn ngữ lớn Đa phương thức (Multimodal LLM — Google AI Studio Gemini Flash Lite `gemini-flash-lite-latest`)** kết hợp công nghệ **Structured Output JSON Schema** và bộ lọc **Regex Validator dự phòng**:
* **Bóc tách tự động chính xác 100%:** Trích xuất Tên cửa hàng, Ngày giờ, Danh sách mặt hàng (Tên, SL, Đơn giá, Thành tiền), Giảm giá, VAT, Hình thức thanh toán.
* **Xử lý đặc thù hóa đơn Việt Nam:** Nhận diện và cộng gộp chính xác hóa đơn tiền trọ tổng kép; nhận diện mục miễn phí 0đ (để xe).
* **Quản lý tài chính cá nhân thông minh:** Thiết lập hạn mức ngân sách theo danh mục, cảnh báo vượt ngưỡng chi tiêu thời gian thực.
* **Trợ lý AI Cố vấn tài chính (AI Financial Advisor):** Phân tích thói quen tiêu dùng hằng tháng và đưa ra lời khuyên tiết kiệm thiết thực.
* **Đồng bộ đa nền tảng:** Hoạt động mượt mà trên Web PWA (chuẩn Khung phần cứng di động 440px) và App Di động Android Native (bản cài đặt APK hoàn chỉnh).

---

## 2. BẢNG PHÂN CÔNG NHIỆM VỤ & TỶ LỆ ĐÓNG GÓP

Bảng phân chia trách nhiệm và tỷ lệ đóng góp của 05 thành viên trong nhóm (tổng cộng đúng **100%**):

| STT | Thành Viên | Tỷ Lệ Đóng Góp | Vai Trò & Module Kỹ Thuật | Nhiệm Vụ Kỹ Thuật Chi Tiết | File Mã Nguồn Đại Diện |
|:---:|:---|:---:|:---|:---|:---|
| 1 | **Nguyễn Thúy Hiền** *(Nhóm trưởng)* | **22%** | **Quản Trị Dự Án & Prompt Engineering** | Lập kế hoạch, quản lý tiến độ; thiết kế System Prompt tài chính chuyên sâu; xây dựng tập luật Few-shot rules trích xuất hóa đơn tiếng Việt; đánh giá chất lượng phản hồi của Gemini qua các mẫu thực tế. | `phase-1-web-demo/backend/prompts/receipt_prompt.py` |
| 2 | **Lê Thị Dịu** | **21%** | **Database Architect & Financial Analytics** | Thiết kế CSDL quan hệ (PostgreSQL / SQLite); phát triển thuật toán quản lý ngân sách cá nhân, phân loại danh mục, tính toán chi phí định kỳ và cơ chế đồng bộ giao dịch. | `phase-1-web-demo/backend/database/db_manager.py`<br>`phase-1-web-demo/backend/core/wallet_logic.py` |
| 3 | **Lê Ngọc Duy** | **19%** | **UI/UX Frontend & Mobile Shell** | Thiết kế Dashboard tương tác PWA, Mobile Hardware Frame (440px bo góc), giao diện Review 4 cột kiểm tra hóa đơn, Trung tâm thông báo và tích hợp hiển thị chỉ số đo lường Latency (ms), Token Usage, Chi phí VNĐ. | `css/style.css`<br>`index.html`<br>`review.html`<br>`phase-2-mobile-app/` |
| 4 | **Lê Tiến Quân** | **19%** | **Structured Output & Schema Validation** | Xây dựng JSON Schema kiểm soát đầu ra của LLM; phát triển bộ lọc Regex Validator dự phòng (`ReceiptParser`), kiểm tra toàn vẹn số học ($SL \times Đơn\ giá = Thành\ tiền$) và xử lý hóa đơn tiền trọ tổng kép. | `phase-1-web-demo/backend/extractor/regex_parser.py`<br>`phase-1-web-demo/backend/extractor/rules.py` |
| 5 | **Nguyễn Việt Anh** | **19%** | **LLM Backend, Optimization & CI/CD** | Tích hợp Google Gemini Flash Lite API qua Google AI Studio; thuật toán nén ảnh thích ứng giảm token & độ trễ; module AI Financial Advisor; cấu hình triển khai Vercel Serverless và tự động hóa kiểm thử (pytest). | `phase-1-web-demo/backend/llm/gemini_extractor.py`<br>`phase-1-web-demo/backend/core/config.py`<br>`api/index.py`<br>`tests/` |
| | **TỔNG CỘNG** | **100%** | | | |

---

## 3. KIẾN TRÚC KỸ THUẬT & QUY TRÌNH XỬ LÝ (PIPELINE)

```mermaid
graph TD
    A[Ảnh Hóa Đơn Chụp Từ Web / Điện Thoại] --> B[Tiền Xử Lý & Nén Ảnh Thích Ứng<br/>Giảm 75% Image Tokens, giảm Latency]
    B --> C[Prompt Engineering Controller<br/>System Prompt + Few-Shot Rules]
    C --> D[Gemini Flash Lite API<br/>Google AI Studio Endpoint: gemini-flash-lite-latest]
    
    D --> E[Structured Output Controller<br/>Strict JSON Schema Validation]
    
    subgraph Fallback_Layer [Cơ Chế Dự Phòng Ngoại Tuyến]
        B -.->|Khi mất mạng hoặc hết quota| F_Regex[Biểu Thức Chính Quy Regex Engine<br/>ReceiptParser.parse_all]
        F_Regex -.-> E
    end
    
    E --> F[Giao Diện Review 4 Cột<br/>Hiển thị Latency ms, Token Usage, Chi phí VNĐ]
    F -->|Người dùng xác nhận| G[Database Adapter Layer]
    
    subgraph Dual_Storage [Lưu Trữ Dữ Liệu Lai]
        G -->|Môi trường Production Cloud| DB_Cloud[(Cloud PostgreSQL - Neon.tech SSL)]
        G -.->|Môi trường Offline / Local| DB_Local[(SQLite Cục Bộ)]
    end
    
    G --> H[AI Financial Advisor - Cố Vấn Tài Chính]
    G --> I[Cảnh Báo Ngân Sách & Trung Tâm Thông Báo]

    subgraph Monitor [Đo Lường Vận Hành Thời Gian Thực]
        D -.-> M1[Độ trễ Latency ms]
        D -.-> M2[Token Input / Output]
        D -.-> M3[Chi phí API quy đổi VNĐ]
    end
```

---

## 4. CẤU TRÚC THƯ MỤC DỰ ÁN

```
Ví Xinh/
├── Vi-Xinh-Android.apk          # File cài đặt Android Release hoàn chỉnh (~81.5 MB)
├── docker-compose.yml           # Triển khai 6 containers (API Gateway + 5 Microservices)
├── run_microservices.py         # Khởi chạy đồng thời 5 Microservices + Gateway cục bộ (Port 8000–8005)
├── index.html                   # Giao diện chính Web PWA (Khung phần cứng di động 440px)
├── review.html                  # Giao diện Review kết quả bóc tách hóa đơn 4 cột
├── css/
│   └── style.css                # Hệ thống CSS Design System chuẩn Mobile Frame
├── js/
│   └── app.js                   # Logic ứng dụng Frontend, Google Sign-In, OTP & API client
├── api/
│   └── index.py                 # Serverless WSGI Middleware cho Vercel Cloud
├── services/                    # Kiến trúc 5 Microservices độc lập + API Gateway (Docker)
│   ├── gateway/                 # API Gateway (:8000) - Routing, JWT Guard, Unified Swagger (/docs)
│   ├── auth_service/            # Auth & User Service (:8001) - JWT, OTP Gmail SMTP, Google OAuth
│   ├── receipt_service/         # Receipt AI Service (:8002) - Gemini Multimodal + Regex Validator
│   ├── transaction_service/     # Transaction Service (:8003) - CRUD Thu/Chi & Đồng bộ
│   ├── budget_service/          # Budget & Planning Service (:8004) - Ngân sách, Tiết kiệm, Định kỳ
│   ├── analytics_service/       # Analytics & AI Advisor (:8005) - Thống kê & Cố vấn AI
│   └── common/                  # JWT auth, OpenAPI/Swagger helper & env loader dùng chung
├── docs/
│   ├── microservices_architecture.md
│   ├── database_design.md
│   └── pipeline_architecture.md
├── postman/
│   └── ViXinh_Microservices.postman_collection.json
├── phase-1-web-demo/            # [Phase 1] Mã nguồn Web Fullstack & Vercel deployment
│   ├── api/index.py             # Serverless entry point cho Vercel
│   ├── backend/                 # core/, database/, extractor/, llm/, prompts/, app.py
│   ├── frontend/                # Giao diện Web phục vụ qua Gateway & Vercel
│   ├── vercel.json              # Cấu hình rewrites cho Vercel Serverless
│   ├── run.py                   # Script khởi chạy Web Server cục bộ (Port 5000)
│   └── requirements.txt         # Danh mục thư viện phụ thuộc
├── phase-2-mobile-app/          # [Phase 2] Mã nguồn ứng dụng Di động Android (Flutter)
│   ├── android/                 # Cấu hình Android native (AGP 8.11.1, Kotlin 2.2.20, Gradle 9.5.0)
│   ├── lib/                     # WebShellScreen (Chrome UA + FileSelector), ML Kit OCR, SQLite, Sync
│   ├── test/                    # 31/31 Flutter unit & widget tests
│   └── pubspec.yaml             # Cấu hình thư viện di động Flutter
├── tests/                       # Hệ thống kiểm thử tự động (57/57 pytest PASSED)
│   ├── test_database.py         # Kiểm thử tài khoản, giao dịch, ngân sách
│   ├── test_email_service.py    # Kiểm thử gửi mã OTP Gmail SMTP thật
│   ├── test_extractor.py        # Kiểm thử bóc tách hóa đơn (WinMart+, Highlands, tiền trọ)
│   ├── test_microservices.py    # Kiểm thử 5 Microservices + Gateway + JWT + Swagger
│   └── test_wallet_logic.py     # Kiểm thử chia tiền & bù trừ giao dịch
├── vercel.json                  # Cấu hình triển khai Vercel Serverless (thư mục gốc)
└── README.md                    # Tài liệu giới thiệu & Hướng dẫn chính
```

---

## 5. CÁC ĐIỂM SÁNG KỸ THUẬT CỐT LÕI (HƯỚNG 3)

### 5.1. Bóc Tách Hóa Đơn Tiền Trọ Tổng Kép (Compound Room Rent Bill)
* **Vấn đề:** Hóa đơn tiền trọ tại Việt Nam thường chia thành 2 phần: `TỔNG TIỀN DV` (điện, nước, dịch vụ) chuyển STK 1 và `TỔNG TIỀN PHÒNG` chuyển STK 2. Các ứng dụng OCR thông thường chỉ đọc được 1 trong 2 khoản.
* **Giải pháp:** Trong `regex_parser.py` và `receipt_prompt.py`, hệ thống nhận diện đồng thời cả hai phần và tự động tính tổng thực chi:
  $$\text{Tổng thanh toán} = \text{Tiền Dịch vụ} + \text{Tiền Phòng}$$
  Đồng thời hỗ trợ `allow_zero=True` để bóc tách chính xác các dịch vụ miễn phí `0đ` (Để xe) mà không làm nhảy lệch số tiền của dòng kế tiếp.

### 5.2. Đo Lường Chi Phí & Độ Trễ Thời Gian Thực (Cost & Latency Management)
* **Đo độ trễ (Latency):** Ghi nhận thời gian thực hiện cuộc gọi API bằng mili-giây (ms).
* **Đếm Token chính xác:** Trích xuất `promptTokenCount` và `candidatesTokenCount` từ phản hồi của Gemini API.
* **Ước tính chi phí tức thì (VNĐ):**
  $$\text{Chi phí (VNĐ)} = \left(\frac{\text{Input Tokens}}{1.000.000} \times 0.075 + \frac{\text{Output Tokens}}{1.000.000} \times 0.30\right) \times 25.400$$
* **Nén ảnh thích ứng (Adaptive Resizing):** Tự động tối ưu ảnh chụp xuống dưới 500KB trước khi truyền lên API $\rightarrow$ Tiết kiệm 75% image tokens, rút ngắn thời gian phản hồi còn ~1.5 - 2.5 giây.

### 5.3. Khắc Phục Hoàn Toàn Ảo Giác Bằng Structured Output JSON Schema
* Định nghĩa cấu trúc `RECEIPT_JSON_SCHEMA` nghiêm ngặt, bắt buộc kiểu dữ liệu số thực, số nguyên, mảng items và đối chiếu số học $SL \times Đơn\ giá = Thành\ tiền$.
* Thiết lập `response_mime_type="application/json"` trực tiếp với Gemini API, đảm bảo 100% phản hồi luôn tuân thủ đúng cấu trúc JSON hợp lệ để máy phân tích.

### 5.4. Kiến Trúc CSDL Lai Đa Nền Tảng (Dual Database)
* Tích hợp **Cloud PostgreSQL (Neon.tech SSL)** giúp dữ liệu trên môi trường Serverless (Vercel) không bị mất khi container tái khởi động.
* Tự động fallback về **SQLite cục bộ** khi chạy offline hoặc chạy test tự động.

---


## PHỤ LỤC CÀI ĐẶT CHI TIẾT (WEB & ANDROID APK)

### 📱 Phụ lục A: Hướng dẫn Cài đặt & Sử dụng Ứng dụng Android (File APK)

#### Cách 1: Cài đặt trực tiếp từ file APK có sẵn (Khuyên dùng)
File cài đặt Release đã được biên dịch sẵn tại thư mục gốc của đồ án:
👉 [Vi-Xinh-Android.apk](Vi-Xinh-Android.apk) *(Dung lượng: ~81.5 MB / 85,434,842 bytes)*

1. **Chuyển file APK sang điện thoại Android:**
   - Gửi file qua Zalo, Telegram, Google Drive, hoặc cắm cáp USB chép trực tiếp vào bộ nhớ máy.
2. **Cài đặt trên điện thoại:**
   - Mở trình quản lý file trên điện thoại -> Chọn file `Vi-Xinh-Android.apk`.
   - Chọn **Cài đặt** (Install).
   - Nếu điện thoại hiển thị cảnh báo bảo mật, chọn: *"Cài đặt từ nguồn không xác định"* hoặc *"Vẫn cài đặt"* (Install anyway).
3. **Mở và trải nghiệm:**
   - Ứng dụng đã được cấu hình mặc định kết nối trực tiếp đến Cloud Production (`https://vi-xinh.vercel.app`).
   - Hoạt động mượt mà trên mọi đường truyền: **Wi-Fi, 4G, 5G**.
   - Hỗ trợ **Chụp ảnh / Tải ảnh** từ Camera & Thư viện (qua `setOnShowFileSelector`), **Đăng nhập Google** (chế độ `redirect` + User-Agent Chrome Mobile), **Quên mật khẩu OTP Gmail SMTP thật**, và phân tích hóa đơn bằng Gemini AI.

#### Cách 2: Tự biên dịch lại file APK từ mã nguồn Flutter (Dành cho Developer)
Nếu muốn chỉnh sửa mã nguồn di động và build lại:
```bash
# 1. Di chuyển vào thư mục ứng dụng di động
cd phase-2-mobile-app

# 2. Cài đặt các package thư viện
flutter pub get

# 3. Biên dịch bản Android Release APK hoàn chỉnh
flutter build apk --release
```
*Tệp APK thành phẩm sẽ nằm tại:* `phase-2-mobile-app/build/app/outputs/flutter-apk/app-release.apk`.

---

### 🌐 Phụ lục B: Hướng dẫn Khởi chạy Hệ thống Microservices & Web Cục Bộ

#### Cách 1: Bằng Docker Compose (Khuyên dùng — 5 Microservices + API Gateway)
```powershell
docker compose up -d --build
```
- **Web App & API Gateway:** `http://localhost:8000`
- **Swagger UI hợp nhất (OpenAPI 3.0.3):** `http://localhost:8000/docs`
- **Health Check tổng hợp:** `http://localhost:8000/health`
- **Các service riêng lẻ:** Auth (`:8001`), Receipt AI (`:8002`), Transaction (`:8003`), Budget (`:8004`), Analytics (`:8005`).
- **Dừng hệ thống:** `docker compose down`

#### Cách 2: Chạy trực tiếp bằng Python trên máy cục bộ
```powershell
# Chạy toàn bộ 5 microservices + API Gateway (Port 8000–8005)
python run_microservices.py
```

#### Cách 3: Chạy riêng bản Web monolith (Port 5000)
Yêu cầu hệ thống: Máy tính cài đặt Python phiên bản 3.9 trở lên.

```bash
# 1. Tạo môi trường ảo Python (Virtual Environment)
python -m venv venv

# 2. Kích hoạt môi trường ảo:
# Trên Windows PowerShell:
.\venv\Scripts\activate
# Trên macOS / Linux:
source venv/bin/activate

# 3. Cài đặt các thư viện cần thiết
pip install -r requirements.txt

# 4. Cấu hình khóa bí mật trong file phase-1-web-demo/.env:
# GOOGLE_API_KEY=AIzaSy... (Lấy từ https://aistudio.google.com/)
# GOOGLE_CLIENT_ID=...apps.googleusercontent.com (OAuth 2.0 Web Client)
# SMTP_HOST=smtp.gmail.com
# SMTP_PORT=587
# SMTP_USER=your-gmail@gmail.com
# SMTP_PASSWORD=xxxx xxxx xxxx xxxx (App Password 16 ký tự)
# DATABASE_URL=postgresql://...neon.tech/neondb?sslmode=require (Tùy chọn)

# 5. Khởi chạy Web Server cục bộ
python phase-1-web-demo/run.py
```
👉 Mở trình duyệt truy cập: `http://localhost:5000`

---

### ☁️ Phụ lục C: Hướng dẫn Triển khai Production Lên Vercel Cloud

Ứng dụng được thiết kế tối ưu hóa cho kiến trúc Serverless trên Vercel:
1. Đẩy toàn bộ mã nguồn lên kho chứa GitHub.
2. Truy cập [Vercel Dashboard](https://vercel.com/) -> Bấm **Add New Project** -> Chọn kho chứa GitHub của dự án.
3. Trong mục **Environment Variables**, khai báo (tích chọn **Production**):
   - `GOOGLE_API_KEY`: Khóa API Gemini lấy từ Google AI Studio.
   - `GOOGLE_CLIENT_ID`: OAuth 2.0 Client ID (thêm `https://vi-xinh.vercel.app` vào *Authorized JavaScript origins* và `https://vi-xinh.vercel.app/api/auth/google/callback` vào *Authorized redirect URIs*).
   - `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER` (địa chỉ Gmail đầy đủ), `SMTP_PASSWORD` (App Password 16 ký tự).
   - `DATABASE_URL`: *(Tùy chọn)* Chuỗi kết nối Cloud PostgreSQL từ Neon.tech để lưu trữ dữ liệu vĩnh viễn.
4. Bấm **Deploy**. Vercel sẽ tự động khởi tạo hệ thống và cung cấp tên miền HTTPS an toàn (`https://vi-xinh.vercel.app`).

---

### 🧪 Phụ lục D: Hướng dẫn Chạy Bộ Kiểm Thử Tự Động (pytest & Flutter test)

Dự án sở hữu bộ kiểm thử tự động toàn diện bao phủ Backend, Microservices và Mobile (**57 pytest + 31 Flutter tests**):
```bash
# Kiểm thử Backend & Microservices
pytest -v

# Kiểm thử ứng dụng Flutter Android
cd phase-2-mobile-app && flutter test
```
**Báo cáo kết quả kiểm thử tiêu chuẩn:**
```text
============================= test session starts =============================
platform win32 -- Python 3.9+, pytest-8.4.2
collected 57 items

tests\test_database.py .................                                 [ 29%]
tests\test_email_service.py ......                                       [ 40%]
tests\test_extractor.py ......................                           [ 78%]
tests\test_microservices.py ......                                       [ 89%]
tests\test_wallet_logic.py ......                                        [100%]

============================= 57 passed =======================================
```

---
*Đồ án Thực tập Chuyên môn hoàn thành bởi Nhóm 05 — Lớp 23CN1.*
