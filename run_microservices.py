"""
Khởi chạy đồng thời 5 Microservices + API Gateway (Port 8000-8005) trên máy cục bộ.
Dùng khi demo trực tiếp không cần Docker hoặc để kiểm tra nhanh toàn bộ hệ thống hướng dịch vụ.
"""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent

SERVICES = [
    ("Auth Service", "services/auth_service/app.py", 8001),
    ("Receipt AI Service", "services/receipt_service/app.py", 8002),
    ("Transaction Service", "services/transaction_service/app.py", 8003),
    ("Budget Service", "services/budget_service/app.py", 8004),
    ("Analytics Service", "services/analytics_service/app.py", 8005),
    ("API Gateway", "services/gateway/app.py", 8000),
]


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    procs = []
    try:
        for name, script, port in SERVICES:
            env = os.environ.copy()
            env["PORT"] = str(port)
            env["PYTHONPATH"] = str(ROOT_DIR)
            proc = subprocess.Popen(
                [sys.executable, str(ROOT_DIR / script)],
                cwd=str(ROOT_DIR),
                env=env,
            )
            procs.append((name, port, proc))
            print(f"[OK] {name:<22} -> http://127.0.0.1:{port} (Swagger: /docs)")
            time.sleep(0.25)

        print("\n=== TẤT CẢ 5 DỊCH VỤ + API GATEWAY ĐANG CHẠY ===")
        print("Web App & Unified Swagger: http://127.0.0.1:8000  |  http://127.0.0.1:8000/docs")
        print("Health Check tổng hợp:     http://127.0.0.1:8000/health")
        print("Nhấn Ctrl+C để dừng toàn bộ dịch vụ.")

        while True:
            for name, port, proc in procs:
                code = proc.poll()
                if code is not None:
                    print(f"[WARN] {name} (port {port}) đã thoát với mã {code}")
                    return
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nĐang dừng tất cả microservices...")
    finally:
        for _, _, proc in procs:
            if proc.poll() is None:
                proc.terminate()
        for _, _, proc in procs:
            try:
                proc.wait(timeout=3)
            except Exception:
                proc.kill()


if __name__ == "__main__":
    main()
