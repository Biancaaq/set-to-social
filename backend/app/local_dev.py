"""Loopback-only entry point used by the isolated npm dev launcher."""

from app.main import create_app
from app.upload_auth import require_upload_email

app = create_app(local_demo=True)
app.dependency_overrides[require_upload_email] = lambda: None
