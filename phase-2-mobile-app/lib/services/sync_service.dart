import 'dart:convert';
import 'dart:io' show Platform;
import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import '../models/transaction_model.dart';

class SyncResult {
  final bool success;
  final int syncedCount;
  final String message;
  final List<dynamic>? serverTransactions;

  SyncResult({
    required this.success,
    this.syncedCount = 0,
    required this.message,
    this.serverTransactions,
  });
}

class SyncService {
  String _baseUrl;

  SyncService({String? baseUrl})
      : _baseUrl = baseUrl ?? _detectDefaultUrl();

  static String _detectDefaultUrl() {
    if (kIsWeb) {
      return 'http://127.0.0.1:8000';
    }
    try {
      if (Platform.isAndroid) {
        return 'http://10.0.2.2:8000';
      }
    } catch (_) {}
    return 'http://127.0.0.1:8000';
  }

  String get baseUrl => _baseUrl;
  set baseUrl(String url) => _baseUrl = url;

  Map<String, String> _headers({String? jwtToken}) {
    final headers = <String, String>{'Content-Type': 'application/json'};
    if (jwtToken != null && jwtToken.isNotEmpty) {
      headers['Authorization'] = 'Bearer $jwtToken';
    }
    return headers;
  }

  /// Kiểm tra kết nối tới API Gateway (:8000)
  Future<bool> checkConnection() async {
    try {
      final res = await http
          .get(Uri.parse('$_baseUrl/health'))
          .timeout(const Duration(seconds: 3));
      return res.statusCode == 200;
    } catch (_) {
      return false;
    }
  }

  /// Gửi mã OTP thật qua Gmail SMTP
  Future<Map<String, dynamic>> sendOtp(String email, {String purpose = 'reset'}) async {
    final response = await http
        .post(
          Uri.parse('$_baseUrl/api/auth/otp/send'),
          headers: _headers(),
          body: jsonEncode({'contact': email.trim(), 'purpose': purpose}),
        )
        .timeout(const Duration(seconds: 12));
    final data = jsonDecode(response.body) as Map<String, dynamic>;
    return {'statusCode': response.statusCode, ...data};
  }

  /// Đặt lại mật khẩu bằng mã OTP đã nhận từ Gmail
  Future<Map<String, dynamic>> resetPassword({
    required String email,
    required String otp,
    required String newPassword,
  }) async {
    final response = await http
        .post(
          Uri.parse('$_baseUrl/api/auth/reset-password'),
          headers: _headers(),
          body: jsonEncode({
            'contact': email.trim(),
            'otp': otp.trim(),
            'new_password': newPassword,
          }),
        )
        .timeout(const Duration(seconds: 10));
    final data = jsonDecode(response.body) as Map<String, dynamic>;
    return {'statusCode': response.statusCode, ...data};
  }

  /// Gửi ảnh hóa đơn lên API Gateway (/api/receipts/upload) để Gemini Multimodal bóc tách
  Future<Map<String, dynamic>?> uploadReceiptToServer(
    String imagePath, {
    String? jwtToken,
  }) async {
    try {
      final request = http.MultipartRequest(
        'POST',
        Uri.parse('$_baseUrl/api/receipts/upload'),
      );
      if (jwtToken != null && jwtToken.isNotEmpty) {
        request.headers['Authorization'] = 'Bearer $jwtToken';
      }
      request.files.add(await http.MultipartFile.fromPath('receipt', imagePath));
      final streamed = await request.send().timeout(const Duration(seconds: 20));
      final body = await streamed.stream.bytesToString();
      if (streamed.statusCode == 200) {
        return jsonDecode(body) as Map<String, dynamic>;
      }
    } catch (_) {}
    return null;
  }

  /// Đồng bộ danh sách giao dịch cục bộ lên Web Server
  Future<SyncResult> syncTransactions({
    required int userId,
    required List<TransactionModel> transactions,
    String? jwtToken,
  }) async {
    try {
      final payload = {
        'user_id': userId,
        'transactions': transactions.map((t) => t.toMap()).toList(),
      };

      final response = await http
          .post(
            Uri.parse('$_baseUrl/api/sync'),
            headers: _headers(jwtToken: jwtToken),
            body: jsonEncode(payload),
          )
          .timeout(const Duration(seconds: 8));

      if (response.statusCode == 200) {
        final data = jsonDecode(response.body);
        final syncedCount = data['synced_count'] as int? ?? 0;
        final serverTxs = data['transactions'] as List<dynamic>?;
        return SyncResult(
          success: true,
          syncedCount: syncedCount,
          message: 'Đồng bộ thành công $syncedCount giao dịch',
          serverTransactions: serverTxs,
        );
      } else {
        return SyncResult(
          success: false,
          message: 'Máy chủ phản hồi mã ${response.statusCode}',
        );
      }
    } catch (e) {
      return SyncResult(
        success: false,
        message: 'Không thể kết nối máy chủ ($e)',
      );
    }
  }
}
