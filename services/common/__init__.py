"""Shared utilities for Ví Xinh microservices."""
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
PHASE1_DIR = ROOT_DIR / "phase-1-web-demo"

if str(PHASE1_DIR) not in sys.path:
    sys.path.insert(0, str(PHASE1_DIR))


def load_project_env() -> None:
    """Load environment variables from phase-1-web-demo/.env or root .env."""
    for env_path in (PHASE1_DIR / ".env", ROOT_DIR / ".env"):
        if not env_path.exists():
            continue
        for raw in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val


load_project_env()
