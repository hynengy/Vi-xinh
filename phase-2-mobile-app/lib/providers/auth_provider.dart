import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';
import '../models/user_model.dart';
import '../services/database_helper.dart';
import '../services/sync_service.dart';

class AuthProvider with ChangeNotifier {
  final DatabaseHelper _db = DatabaseHelper.instance;
  final SyncService _api = SyncService();

  UserModel? _user;
  String? _jwtToken;
  bool _loading = true;
  bool _unlocked = true;
  bool _biometricEnabled = false;
  bool _reminderEnabled = true;

  UserModel? get user => _user;
  String? get jwtToken => _jwtToken;
  bool get isLoggedIn => _user != null;
  bool get isLoading => _loading;
  bool get isUnlocked => _unlocked;
  bool get biometricEnabled => _biometricEnabled;
  bool get reminderEnabled => _reminderEnabled;
  int get userId => _user?.id ?? 0;

  Future<void> bootstrap() async {
    _loading = true;
    notifyListeners();
    final prefs = await SharedPreferences.getInstance();
    _reminderEnabled = prefs.getBool('vx_reminder') ?? true;
    _jwtToken = prefs.getString('vx_jwt_token');
    final uid = prefs.getInt('vx_user_id');
    if (uid != null) {
      _user = await _db.getUserById(uid);
      _biometricEnabled = prefs.getBool('vx_biometric_$uid') ?? false;
      _unlocked = !_biometricEnabled;
    }
    _loading = false;
    notifyListeners();
  }

  Future<void> register({
    required String fullName,
    required String email,
    required String phone,
    required String password,
  }) async {
    final created = await _db.registerUser(
      fullName: fullName,
      email: email,
      phone: phone,
      password: password,
    );
    await _persistSession(created);
  }

  Future<bool> login(String identity, String password) async {
    try {
      final res = await http
          .post(
            Uri.parse('${_api.baseUrl}/api/auth/login'),
            headers: {'Content-Type': 'application/json'},
            body: jsonEncode({'identifier': identity.trim(), 'password': password}),
          )
          .timeout(const Duration(seconds: 6));
      if (res.statusCode == 200) {
        final data = jsonDecode(res.body) as Map<String, dynamic>;
        final token = data['access_token'] as String?;
        if (token != null && token.isNotEmpty) {
          final prefs = await SharedPreferences.getInstance();
          await prefs.setString('vx_jwt_token', token);
          _jwtToken = token;
        }
      }
    } catch (_) {}

    final found = await _db.loginUser(identity, password);
    if (found == null) return false;
    await _persistSession(found);
    return true;
  }

  Future<Map<String, dynamic>> sendOtpToGmail(String email) async {
    return _api.sendOtp(email, purpose: 'reset');
  }

  Future<Map<String, dynamic>> resetPasswordWithOtp({
    required String email,
    required String otp,
    required String newPassword,
  }) async {
    return _api.resetPassword(email: email, otp: otp, newPassword: newPassword);
  }

  Future<bool> loginDemo() async {
    final found = await _db.getUserById(1);
    if (found == null) return false;
    await _persistSession(found);
    return true;
  }

  Future<bool> loginWithGoogle() async {
    final found = await _db.loginUser('hynengy@gmail.com', '123456') ??
        await _db.registerUser(
          fullName: 'hyne.ngy',
          email: 'hynengy@gmail.com',
          phone: '0342396910',
          password: '123456',
        );
    await _persistSession(found);
    return true;
  }

  Future<bool> verifyPassword(String password) async {
    if (_user == null) return false;
    return _user!.password == password;
  }

  Future<void> unlock() async {
    _unlocked = true;
    notifyListeners();
  }

  Future<void> logout() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove('vx_user_id');
    await prefs.remove('vx_jwt_token');
    _jwtToken = null;
    _user = null;
    _unlocked = true;
    notifyListeners();
  }

  Future<void> updateProfile(UserModel updated) async {
    await _db.updateUser(updated);
    _user = updated;
    notifyListeners();
  }

  Future<void> setBiometricEnabled(bool value) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool('vx_biometric_${_user?.id ?? 0}', value);
    _biometricEnabled = value;
    notifyListeners();
  }

  Future<void> setReminderEnabled(bool value) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool('vx_reminder', value);
    _reminderEnabled = value;
    notifyListeners();
  }

  Future<void> _persistSession(UserModel user) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setInt('vx_user_id', user.id);
    _user = user;
    _biometricEnabled = prefs.getBool('vx_biometric_${user.id}') ?? false;
    _unlocked = !_biometricEnabled;
    notifyListeners();
  }
}
