import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    """Where the database and uploaded files live. Override with SETTOSOCIAL_DATA_DIR."""
    return Path(os.environ.get("SETTOSOCIAL_DATA_DIR", BACKEND_DIR / "data"))


def demo_mode() -> bool:
    """Local-only shortcuts: no staff sign-in, every clip its own camera. Read on each
    call so a test or a restart-free change of the environment takes effect."""
    return os.environ.get("SETTOSOCIAL_DEMO_MODE", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
