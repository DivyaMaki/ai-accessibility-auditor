import sys
from pathlib import Path

import pytest

# Make `services` and `database` importable when running `pytest` from backend/
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(autouse=True)
def isolate_from_dotenv(monkeypatch):
    """
    vision_ai loads backend/.env at import time, so a developer's real
    settings (fallback models, timeouts, URL rules) would leak into the
    tests. Clear them so every test starts from the same clean state.
    """
    for name in (
        "GEMINI_FALLBACK_MODELS",
        "GEMINI_FALLBACK_MODEL",
        "GEMINI_TIMEOUT_SECONDS",
        "ALLOW_PRIVATE_URLS",
        "ALLOWED_ORIGINS",
        "ADMIN_API_KEY",
        "SCANS_PER_HOUR_PER_IP",
        "MAX_SCANS_PER_DAY",
        "TRUST_PROXY",
        "DISABLE_AI",
        "AXE_SCRIPT_PATH",
        "CHROMIUM_NO_SANDBOX",
    ):
        monkeypatch.delenv(name, raising=False)
