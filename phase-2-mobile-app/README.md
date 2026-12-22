# GIAI ĐOẠN 2: ỨNG DỤNG DI ĐỘNG HOÀN CHỈNH "VÍ XINH" (FLUTTER & GOOGLE ML KIT)

> Phụ trách: **Cả 5 thành viên chuyển đổi từ Web sang Mobile theo phân công đồ án.**

---

## 1. Tổng Quan Kiến Trúc Ứng Dụng Mobile

Ứng dụng di động **Ví Xinh** được phát triển trên nền tảng **Flutter 3.x** dành cho **Android**, kết hợp:
- **WebShellScreen (`webview_flutter` + `webview_flutter_android`):** đồng bộ giao diện Cloud Production (`https://vi-xinh.vercel.app`), hỗ trợ **Chụp ảnh / Tải ảnh** qua `setOnShowFileSelector`, **Đăng nhập Google** qua chế độ `redirect` + User-Agent Chrome Mobile, và **OTP Gmail SMTP thật**.
- **Module Native Flutter:** **Google ML Kit Text Recognition on-device** + `DartReceiptExtractor` + SQLite (`sqflite`) + đồng bộ API Gateway cổng `:8000` kèm JWT Bearer Token.

```mermaid
graph TD
    A[Camera Mobile Scanner] -->|Chụp ảnh on-device| B[Google ML Kit Text Recognition]
    B -->|Văn bản trích xuất| C[Dart Receipt Extractor Engine]
    C -->|Bóc tách Tên quán, Ngày, Tổng tiền, Dịch vụ trọ| D[Màn Hình Review & Điều Chỉnh]
    D -->|Lưu giao dịch| E[(SQLite Local Database - sqflite)]
    E -->|Cập nhật số dư & công nợ| F[Dashboard & Ví Nhóm Phòng Trọ]
    F -->|Chia tiền tự động| G[VietQR & Zalo Messenger Alert]
```

---

## 2. Cấu Trúc Mã Nguồn Mobile (`phase-2-mobile-app`)

```
phase-2-mobile-app/
├── pubspec.yaml                 # Cấu hình dependencies: camera, google_mlkit, sqflite, provider
├── README.md                    # Tài liệu kỹ thuật giai đoạn 2
├── android/                     # Cấu hình Android native (AndroidManifest, permissions, ML Kit)
└── lib/
    ├── main.dart                # Điểm khởi chạy Flutter App & MultiProvider
    ├── core/
    │   ├── constants/
    │   │   └── app_colors.dart  # Bảng màu Rose Gold & Gradients chuẩn thiết kế Ví Xinh
    │   └── utils/
    │       └── currency_formatter.dart # Định dạng tiền tệ VNĐ chuẩn xác
    ├── models/
    │   ├── transaction_model.dart # Cấu trúc giao dịch & LineItem dịch vụ phòng trọ
    │   ├── user_model.dart        # Thông tin tài khoản người dùng
    │   └── group_model.dart       # Cấu trúc ví nhóm, quỹ phòng & công nợ thành viên
    ├── services/
    │   ├── mlkit_ocr_service.dart # Trích xuất nhận diện hóa đơn On-Device
    │   └── database_helper.dart   # [Thành viên 2 - Thị Dịu] SQLite sqflite local persistence
    ├── extractor/
    │   └── dart_receipt_extractor.dart # [Thành viên 3 - Tiến Quân] Porting thuật toán Regex sang Dart
    ├── providers/
    │   ├── wallet_provider.dart   # Quản lý số dư ví cá nhân, thu chi & giao dịch
    │   └── group_provider.dart    # Quản lý số dư quỹ chi tiêu nhóm & nộp quỹ
    └── screens/
        ├── camera/
        │   └── receipt_scanner_screen.dart # Camera scanner có khung định vị hóa đơn
        ├── review/
        │   └── review_receipt_screen.dart  # Màn hình review hóa đơn, chia nhanh N người / ví nhóm
        ├── group/
        │   └── group_wallet_screen.dart    # Quỹ phòng trọ, danh sách nợ & VietQR nhắc nợ
        ├── profile/
        │   └── profile_screen.dart         # Thông tin cá nhân, STK VietQR, bảo mật sinh trắc học
        └── home/
            └── dashboard_screen.dart       # Trang chủ Siêu Ứng Dụng Ví Xinh
```

---

## 3. Phân Công Trách Nhiệm Thành Viên Giai Đoạn 2

| Thành Viên | Phụ Trách Kỹ Thuật | Module Hoàn Thành |
|:---|:---|:---|
| **Thành viên 1** | Model Trích Xuất AI On-Device & Camera Scan | `services/mlkit_ocr_service.dart`, `screens/camera/receipt_scanner_screen.dart` |
| **Lê Thị Dịu** | CSDL SQLite Local & Logic Quỹ Nhóm | `services/database_helper.dart`, `models/group_model.dart`, logic tính nợ phòng trọ |
| **Lê Tiến Quân** | Thiết Kế Giao Diện UI/UX Flutter | `screens/home/dashboard_screen.dart`, `screens/review/review_receipt_screen.dart`, `core/constants/app_colors.dart` |
| **Lê Ngọc Duy** | Regex Extractor Porting sang Dart | `extractor/dart_receipt_extractor.dart` (xử lý chuỗi cửa hàng, ngày tháng & mục tiền trọ) |
| **Nguyễn Việt Anh** | Cấu hình Build, Providers & Pipeline | `pubspec.yaml`, `providers/wallet_provider.dart`, `main.dart`, xử lý dependencies |

---

## 4. Hướng Dẫn Cài Đặt & Chạy Thử Trên Android

*(Dự án đã lược bỏ thư mục `ios/` để tập trung hoàn thiện cho nền tảng **Android** & **Web**).*

### Yêu cầu môi trường:
- **Flutter SDK**: Phiên bản 3.10 trở lên.
- **Dành cho Android**: Android Studio, Android SDK (compileSdk/targetSdk 36), JDK 17, Gradle 9.5.0, AGP 8.11.1, Kotlin 2.2.20.

---

### A. Khởi chạy & Đóng gói trên Android

```bash
# 1. Di chuyển vào thư mục Mobile
cd phase-2-mobile-app

# 2. Cài đặt các thư viện Dart
flutter pub get

# 3. Chạy kiểm thử tự động (31/31 tests)
flutter test

# 4. Chạy thử trên máy ảo Android hoặc điện thoại Android (cắm USB bật USB Debugging)
flutter run -d android

# 5. Xuất file cài đặt APK (để gửi và cài trực tiếp trên mọi máy Android)
flutter build apk --release
# File APK xuất ra tại: build/app/outputs/flutter-apk/app-release.apk

# Hoặc xuất file Android App Bundle (.aab) để đẩy lên Google Play Store
flutter build appbundle --release
```

---

### B. Dùng ngay không cần cài máy ảo (PWA - Cài màn hình chính cho Android)

Bên cạnh file `Vi-Xinh-Android.apk`, bản Web (`https://vi-xinh.vercel.app`) cũng đã tích hợp **PWA (Progressive Web App)**:
- **Trên Android (Chrome):** Truy cập `https://vi-xinh.vercel.app` -> Bấm menu 3 chấm -> Chọn **"Cài đặt ứng dụng" (Install App)**.
- Ứng dụng xuất hiện ngoài màn hình điện thoại và hoạt động độc lập như app native.
