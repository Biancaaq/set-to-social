from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

DEFAULT_GRAPH_API_VERSION = "v27.0"
DEFAULT_APP_BASE_URL = "https://set-to-social.thrivesolution.ro"
DEFAULT_INVITE_PATH = "/signup"
DEFAULT_INVITE_TTL_SECONDS = 86400


@dataclass(frozen=True)
class InstagramSettings:
    app_secret: str
    webhook_verify_token: str
    access_token: str
    account_id: str
    graph_api_version: str = DEFAULT_GRAPH_API_VERSION
    app_base_url: str = DEFAULT_APP_BASE_URL
    invite_path: str = DEFAULT_INVITE_PATH
    invite_secret: str = ""
    invite_ttl_seconds: int = DEFAULT_INVITE_TTL_SECONDS

    @property
    def can_process_mentions(self) -> bool:
        return bool(self.access_token and self.account_id and self.invite_secret)

    @classmethod
    def from_env(cls) -> InstagramSettings:
        load_dotenv()
        raw_ttl = os.getenv("INSTAGRAM_INVITE_TTL_SECONDS", "").strip()
        try:
            ttl = int(raw_ttl) if raw_ttl else DEFAULT_INVITE_TTL_SECONDS
        except ValueError:
            ttl = DEFAULT_INVITE_TTL_SECONDS

        return cls(
            app_secret=os.getenv("INSTAGRAM_APP_SECRET", "").strip(),
            webhook_verify_token=os.getenv(
                "INSTAGRAM_WEBHOOK_VERIFY_TOKEN", ""
            ).strip(),
            access_token=os.getenv("INSTAGRAM_ACCESS_TOKEN", "").strip(),
            account_id=os.getenv("INSTAGRAM_ACCOUNT_ID", "").strip(),
            graph_api_version=os.getenv(
                "INSTAGRAM_GRAPH_API_VERSION", DEFAULT_GRAPH_API_VERSION
            ).strip()
            or DEFAULT_GRAPH_API_VERSION,
            app_base_url=os.getenv("APP_BASE_URL", DEFAULT_APP_BASE_URL).strip()
            or DEFAULT_APP_BASE_URL,
            invite_path=os.getenv("INSTAGRAM_INVITE_PATH", DEFAULT_INVITE_PATH).strip()
            or DEFAULT_INVITE_PATH,
            invite_secret=os.getenv("INSTAGRAM_INVITE_SECRET", "").strip(),
            invite_ttl_seconds=max(ttl, 1),
        )
