from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


class InvalidInviteTokenError(ValueError):
    """Raised when an Instagram invite token is malformed, invalid, or expired."""


@dataclass(frozen=True)
class InvitePayload:
    igsid: str
    username: str
    exp: int


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode((encoded + padding).encode("ascii"))


def verify_webhook_signature(
    raw_body: bytes, signature_header: str | None, app_secret: str
) -> bool:
    """Verify Meta's X-Hub-Signature-256 header against the raw request body."""
    if not signature_header or not app_secret:
        return False
    prefix = "sha256="
    if not signature_header.startswith(prefix):
        return False

    provided = signature_header[len(prefix) :].strip()
    expected = hmac.new(
        app_secret.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    return provided.isascii() and hmac.compare_digest(provided, expected)


def create_invite_token(
    igsid: str,
    username: str,
    secret: str,
    ttl_seconds: int,
    now: int | None = None,
) -> str:
    """Mint a stateless, expiring, HMAC-SHA256-signed invite token."""
    current_time = int(time.time()) if now is None else now
    payload = {
        "igsid": igsid,
        "username": username,
        "exp": current_time + ttl_seconds,
    }
    encoded_payload = _b64url_encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    signature = hmac.new(
        secret.encode("utf-8"), encoded_payload.encode("ascii"), hashlib.sha256
    ).digest()
    return f"{encoded_payload}.{_b64url_encode(signature)}"


def verify_invite_token(
    token: str, secret: str, now: int | None = None
) -> InvitePayload:
    """Validate signature and expiry of an invite token and return its payload."""
    parts = token.split(".")
    if not token.isascii() or len(parts) != 2 or not parts[0] or not parts[1]:
        raise InvalidInviteTokenError("Malformed invite token")

    encoded_payload, encoded_signature = parts
    expected_sig = _b64url_encode(
        hmac.new(
            secret.encode("utf-8"), encoded_payload.encode("ascii"), hashlib.sha256
        ).digest()
    )
    if not hmac.compare_digest(encoded_signature, expected_sig):
        raise InvalidInviteTokenError("Invalid invite token signature")

    try:
        raw_payload = json.loads(_b64url_decode(encoded_payload).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise InvalidInviteTokenError("Invalid invite token payload") from exc

    if not isinstance(raw_payload, dict):
        raise InvalidInviteTokenError("Invalid invite token payload")

    igsid = raw_payload.get("igsid")
    username = raw_payload.get("username")
    exp = raw_payload.get("exp")
    if (
        not isinstance(igsid, str)
        or not igsid
        or not isinstance(username, str)
        or not username
    ):
        raise InvalidInviteTokenError("Missing invite token claims")
    if not isinstance(exp, int) or isinstance(exp, bool):
        raise InvalidInviteTokenError("Invalid invite token expiry")

    current_time = int(time.time()) if now is None else now
    if exp <= current_time:
        raise InvalidInviteTokenError("Invite token has expired")

    return InvitePayload(igsid=igsid, username=username, exp=exp)


def build_invite_url(base_url: str, path: str, token: str) -> str:
    """Build the full signup URL with the signed ig_token query parameter."""
    normalized_base = base_url.rstrip("/")
    normalized_path = path if path.startswith("/") else f"/{path}"
    split = urlsplit(f"{normalized_base}{normalized_path}")
    query = dict(parse_qsl(split.query, keep_blank_values=True))
    query["ig_token"] = token
    return urlunsplit(
        (split.scheme, split.netloc, split.path, urlencode(query), split.fragment)
    )
