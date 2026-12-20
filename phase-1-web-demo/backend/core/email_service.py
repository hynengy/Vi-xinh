"""
Module gửi Email OTP thực tế cho hệ thống Ví Xinh qua SMTP (Gmail / Custom SMTP).
Phụ trách: Thành viên 5 (Nguyễn Việt Anh)
"""
import html
import logging
import os
import re
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any, Dict

logger = logging.getLogger(__name__)

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _clean_env_val(val: str) -> str:
    return val.strip().strip('"').strip("'")


def is_valid_email(email: str) -> bool:
    """Kiểm tra định dạng địa chỉ email hợp lệ."""
    return bool(email and EMAIL_REGEX.match(email.strip()))


def is_smtp_configured() -> bool:
    """Kiểm tra xem hệ thống đã được cấu hình tài khoản gửi email SMTP chưa."""
    user = _clean_env_val(os.environ.get("SMTP_USER") or os.environ.get("SMTP_EMAIL") or os.environ.get("GMAIL_USER") or "")
    pwd = _clean_env_val(os.environ.get("SMTP_PASSWORD") or os.environ.get("GMAIL_APP_PASSWORD") or "")
    return bool(user and pwd)


def send_otp_email(
    to_email: str,
    otp_code: str,
    user_name: str = "Bạn",
    purpose: str = "reset"
) -> Dict[str, Any]:
    """
    Gửi email chứa mã OTP xác thực thực tế đến địa chỉ hộp thư của người dùng.
    
    Tham số:
    - to_email: Địa chỉ email người nhận (VD: user@gmail.com)
    - otp_code: Mã số OTP (6 chữ số)
    - user_name: Họ tên người nhận
    - purpose: Mục đích ('reset' khôi phục mật khẩu hoặc 'login' đăng nhập)
    """
    if not is_valid_email(to_email):
        return {
            "sent": False,
            "provider": "smtp",
            "message": "Địa chỉ email người nhận không hợp lệ.",
            "reason": "invalid_recipient",
        }

    smtp_host = _clean_env_val(os.environ.get("SMTP_HOST", "smtp.gmail.com")) or "smtp.gmail.com"
    smtp_port = int(_clean_env_val(os.environ.get("SMTP_PORT", "587")) or "587")
    smtp_user = _clean_env_val(os.environ.get("SMTP_USER") or os.environ.get("SMTP_EMAIL") or os.environ.get("GMAIL_USER") or "")
    smtp_pwd = _clean_env_val(os.environ.get("SMTP_PASSWORD") or os.environ.get("GMAIL_APP_PASSWORD") or "")
    if smtp_host.lower() == "smtp.gmail.com":
        smtp_pwd = smtp_pwd.replace(" ", "")
    from_name = _clean_env_val(os.environ.get("SMTP_FROM_NAME", "Ví Xinh - Quản Lý Tài Chính")) or "Ví Xinh - Quản Lý Tài Chính"

    if not smtp_user or not smtp_pwd:
        logger.warning("[EmailService] Chưa cấu hình tài khoản SMTP gửi email OTP.")
        return {
            "sent": False,
            "provider": "mock",
            "message": "Chưa cấu hình tài khoản SMTP gửi mail. Vui lòng thiết lập SMTP_USER và SMTP_PASSWORD.",
            "reason": "no_credentials"
        }

    if smtp_host.lower() == "smtp.gmail.com" and not is_valid_email(smtp_user):
        logger.error(f"[EmailService] SMTP_USER '{smtp_user}' không phải địa chỉ Gmail hợp lệ.")
        return {
            "sent": False,
            "provider": "smtp",
            "message": "Cấu hình SMTP_USER chưa phải địa chỉ Gmail hợp lệ (VD: ten@gmail.com).",
            "reason": "invalid_smtp_user",
        }

    safe_user_name = html.escape(user_name or "Bạn")
    title_text = "Khôi phục mật khẩu" if purpose == "reset" else "Xác thực đăng nhập"

    html_content = f"""
    <!DOCTYPE html>
    <html lang="vi">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <style>
            body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #F8FAFC; margin: 0; padding: 24px; color: #1E293B; }}
            .container {{ max-width: 520px; margin: 0 auto; background: #FFFFFF; border-radius: 16px; border: 1px solid #E2E8F0; overflow: hidden; box-shadow: 0 4px 16px rgba(0,0,0,0.05); }}
            .header {{ background: linear-gradient(135deg, #5286E8 0%, #3B82F6 100%); padding: 32px 24px; text-align: center; color: #FFFFFF; }}
            .header h1 {{ margin: 0; font-size: 24px; font-weight: 800; letter-spacing: -0.5px; }}
            .header p {{ margin: 6px 0 0 0; opacity: 0.9; font-size: 14px; }}
            .body-wrap {{ padding: 32px 28px; line-height: 1.6; font-size: 15px; }}
            .greeting {{ font-size: 16px; font-weight: 600; margin-bottom: 12px; color: #0F172A; }}
            .otp-box {{ background: #EFF6FF; border: 2px dashed #3B82F6; border-radius: 14px; text-align: center; padding: 20px; margin: 24px 0; }}
            .otp-code {{ font-size: 34px; font-weight: 800; letter-spacing: 8px; color: #1D4ED8; font-family: monospace; }}
            .otp-hint {{ font-size: 13px; color: #64748B; margin-top: 8px; }}
            .warning {{ background: #FEF2F2; border-left: 4px solid #EF4444; padding: 12px 16px; border-radius: 0 8px 8px 0; font-size: 13px; color: #991B1B; margin: 20px 0; }}
            .footer {{ background: #F8FAFC; padding: 20px 24px; text-align: center; font-size: 12px; color: #94A3B8; border-top: 1px solid #F1F5F9; }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <h1>Ví Xinh</h1>
                <p>Quản Lý Tài Chính Thông Minh & Chi Tiêu Nhóm</p>
            </div>
            <div class="body-wrap">
                <div class="greeting">Xin chào {safe_user_name},</div>
                <p>Chúng tôi nhận được yêu cầu <strong>{title_text}</strong> cho tài khoản Ví Xinh gắn với email này.</p>
                <p>Dưới đây là mã xác thực OTP của bạn:</p>
                
                <div class="otp-box">
                    <div class="otp-code">{otp_code}</div>
                    <div class="otp-hint">Mã xác thực có hiệu lực trong vòng <strong>5 phút</strong></div>
                </div>

                <div class="warning">
                    <strong>Bảo mật:</strong> Tuyệt đối không chia sẻ mã này cho bất kỳ ai, kể cả nhân viên hỗ trợ của Ví Xinh.
                </div>

                <p style="font-size: 13px; color: #64748B;">Nếu bạn không thực hiện yêu cầu này, vui lòng bỏ qua email hoặc đổi mật khẩu để bảo vệ tài khoản.</p>
            </div>
            <div class="footer">
                &copy; Ví Xinh. Thư này được gửi tự động từ hệ thống xác thực.
            </div>
        </div>
    </body>
    </html>
    """

    plain_content = (
        f"Xin chào {user_name},\n\n"
        f"Mã OTP xác thực {title_text} cho tài khoản Ví Xinh của bạn là: {otp_code}\n"
        f"Mã có hiệu lực trong vòng 5 phút. Vui lòng không chia sẻ mã này cho bất kỳ ai.\n\n"
        f"Trân trọng,\nĐội ngũ Ví Xinh"
    )

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = f"[{otp_code}] Mã xác thực Ví Xinh - {title_text}"
        msg["From"] = f"{from_name} <{smtp_user}>"
        msg["To"] = to_email

        msg.attach(MIMEText(plain_content, "plain", "utf-8"))
        msg.attach(MIMEText(html_content, "html", "utf-8"))

        # Gửi qua SMTP với timeout 10 giây
        if smtp_port == 465:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=10) as server:
                server.login(smtp_user, smtp_pwd)
                server.send_message(msg)
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
                server.starttls()
                server.login(smtp_user, smtp_pwd)
                server.send_message(msg)

        logger.info(f"[EmailService] Đã gửi thành công email OTP tới {to_email}")
        return {
            "sent": True,
            "provider": "smtp",
            "message": f"Mã OTP đã được gửi đến hộp thư {to_email}."
        }
    except smtplib.SMTPAuthenticationError as e:
        logger.error(f"[EmailService] Lỗi xác thực Gmail SMTP: {str(e)}")
        return {
            "sent": False,
            "provider": "smtp",
            "message": "Xác thực Gmail SMTP thất bại. Vui lòng kiểm tra lại SMTP_USER và App Password 16 ký tự.",
            "reason": "smtp_auth_failed",
            "error": str(e),
        }
    except Exception as e:
        logger.error(f"[EmailService] Lỗi gửi email qua SMTP: {str(e)}")
        return {
            "sent": False,
            "provider": "smtp",
            "message": f"Không thể gửi email: {str(e)}",
            "reason": "smtp_error",
            "error": str(e)
        }
