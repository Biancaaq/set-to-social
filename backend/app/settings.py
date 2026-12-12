import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    """Where the database and uploaded files live. Override with SETTOSOCIAL_DATA_DIR."""
    return Path(os.environ.get("SETTOSOCIAL_DATA_DIR", BACKEND_DIR / "data"))
