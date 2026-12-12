"""Firebase Google sessions and server-side organizer roles."""

import base64
import hashlib
import json
import os
import secrets
import sqlite3
import time
from dataclasses import dataclass
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr

from app.db import get_db, now

PROJECT = "set-to-social-35616"
FIREBASE_LOOKUP = "https://identitytoolkit.googleapis.com/v1/accounts:lookup"
COOKIE = "__Secure-ssc_staff"
Role = Literal["viewer", "user", "admin", "owner"]
Db = Annotated[sqlite3.Connection, Depends(get_db)]
router = APIRouter(prefix="/api/admin")


@dataclass(frozen=True)
class Identity:
    uid: str
    email: str
    expires: int


@dataclass(frozen=True)
class Staff:
    email: str
    role: Role

    def payload(self) -> dict:
        return {
            "email": self.email,
            "role": self.role,
            "can_edit": self.role in {"admin", "owner"},
            "can_manage_access": self.role == "owner",
        }


def owners() -> set[str]:
    return {
        item.strip().lower()
        for item in os.getenv("SETTOSOCIAL_OWNER_EMAILS", "").split(",")
        if item.strip()
    }


def staff_for(conn: sqlite3.Connection, email: str) -> Staff:
    if email in owners():
        return Staff(email, "owner")
    record = conn.execute(
        "SELECT role FROM staff_grants WHERE email = ?", (email,)
    ).fetchone()
    if record and record["role"] == "admin":
        return Staff(email, "admin")
    if record and record["role"] == "user":
        return Staff(email, "user")
    return Staff(email, "viewer")


def failure(status: int, message: str) -> HTTPException:
    return HTTPException(status, detail={"message": message})


def reject_login() -> HTTPException:
    return failure(401, "Sign in again with your Google account.")


def verify_firebase(token: str) -> Identity:
    return verify_firebase_identity(token, {"google.com"})


def verify_firebase_identity(token: str, providers: set[str]) -> Identity:
    key = os.getenv("SETTOSOCIAL_FIREBASE_WEB_API_KEY", "").strip()
    if not key:
        raise failure(503, "Organizer sign-in is not configured.")
    try:
        parts = token.split(".")
        if len(token) > 8192 or len(parts) != 3:
            raise ValueError
        fragment = parts[1] + "=" * (-len(parts[1]) % 4)
        claims = json.loads(base64.urlsafe_b64decode(fragment))
        expires, uid = claims["exp"], claims["sub"]
        if (
            claims["aud"] != PROJECT
            or claims["iss"] != f"https://securetoken.google.com/{PROJECT}"
            or claims["firebase"]["sign_in_provider"] not in providers
            or type(expires) is not int
            or expires <= time.time()
            or not isinstance(uid, str)
            or not 1 <= len(uid) <= 128
        ):
            raise ValueError
    except (ValueError, KeyError, TypeError, RecursionError):
        raise reject_login() from None
    try:
        res = httpx.post(
            FIREBASE_LOOKUP,
            params={"key": key},
            json={"idToken": token},
            timeout=5.0,
            follow_redirects=False,
        )
        if res.status_code in {400, 401, 403}:
            raise reject_login()
        res.raise_for_status()
        accounts = res.json().get("users", [])
    except (httpx.HTTPError, ValueError, AttributeError):
        raise failure(503, "Google sign-in is temporarily unavailable.") from None
    # The unverified JWT above is only a rejection filter. Firebase must validate it.
    if (
        not isinstance(accounts, list)
        or len(accounts) != 1
        or not isinstance(accounts[0], dict)
    ):
        raise reject_login()
    account = accounts[0]
    email = account.get("email")
    if (
        account.get("localId") != uid
        or account.get("disabled")
        or account.get("emailVerified") is not True
        or not isinstance(email, str)
        or not email.strip()
    ):
        raise reject_login()
    return Identity(uid, email.strip().lower(), expires)


def check_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    site = os.getenv(
        "SETTOSOCIAL_SITE_ORIGIN", "https://set-to-social.thrivesolution.ro"
    )
    if request.method not in {"GET", "HEAD"} and origin is not None and origin != site:
        raise failure(403, "This request must come from the Set-to-Social site.")


def ensure_project_access(conn: sqlite3.Connection, email: str) -> None:
    if email in owners():
        return
    row = conn.execute(
        "SELECT status FROM staff_blocks WHERE email = ?", (email,)
    ).fetchone()
    if row:
        raise failure(
            403, "This account does not currently have access to the project dashboard."
        )


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def read_staff(
    request: Request,
    conn: Db,
    session: Annotated[str | None, Cookie(alias=COOKIE)] = None,
) -> Staff:
    check_origin(request)
    if not session or len(session) != 43:
        raise reject_login()
    row = conn.execute(
        "SELECT email FROM staff_sessions WHERE token_hash = ? AND expires > ?",
        (digest(session), int(time.time())),
    ).fetchone()
    if not row:
        raise reject_login()
    ensure_project_access(conn, row["email"])
    return staff_for(conn, row["email"])


StaffSession = Annotated[Staff, Depends(read_staff)]


def require_owner(staff: StaffSession) -> None:
    if staff.role != "owner":
        raise failure(403, "Only an owner can make this change.")


def require_internal_staff(staff: StaffSession) -> None:
    # Admins run the event: sync, choosing segments, making the video. Only an owner
    # decides who is an admin (`require_owner`, on the access routes).
    if staff.role not in {"admin", "owner"}:
        raise failure(403, "This area is only available to staff.")


@router.post("/session")
def start_session(
    request: Request,
    response: Response,
    conn: Db,
    authorization: Annotated[str | None, Header()] = None,
    old: Annotated[str | None, Cookie(alias=COOKIE)] = None,
) -> dict:
    check_origin(request)
    if not authorization or not authorization.startswith("Bearer "):
        raise reject_login()
    identity = verify_firebase(authorization[7:])
    ensure_project_access(conn, identity.email)
    issued = int(time.time())
    expires = min(identity.expires, issued + 3600)
    if expires <= issued:
        raise reject_login()
    secret = secrets.token_urlsafe(32)
    conn.execute("DELETE FROM staff_sessions WHERE expires <= ?", (issued,))
    if old and len(old) == 43:
        conn.execute("DELETE FROM staff_sessions WHERE token_hash = ?", (digest(old),))
    conn.execute(
        "INSERT INTO staff_sessions (token_hash, uid, email, expires) VALUES (?, ?, ?, ?)",
        (digest(secret), identity.uid, identity.email, expires),
    )
    conn.commit()
    response.set_cookie(
        COOKIE,
        secret,
        max_age=expires - issued,
        path="/api/admin",
        secure=True,
        httponly=True,
        samesite="strict",
    )
    response.headers["Cache-Control"] = "private, no-store"
    return staff_for(conn, identity.email).payload()


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    conn: Db,
    session: Annotated[str | None, Cookie(alias=COOKIE)] = None,
) -> dict:
    check_origin(request)
    if session and len(session) == 43:
        conn.execute(
            "DELETE FROM staff_sessions WHERE token_hash = ?", (digest(session),)
        )
        conn.commit()
    response.delete_cookie(
        COOKIE, path="/api/admin", secure=True, httponly=True, samesite="strict"
    )
    return {"ok": True}


@router.get("/overview")
def overview(conn: Db, staff: StaffSession) -> dict:
    rows = conn.execute(
        """
        SELECT e.name, e.hashtag,
          (SELECT COUNT(*) FROM clips c JOIN contributors p ON p.id = c.contributor_id
           WHERE p.event_id = e.id AND c.status IN ('uploaded','compressing','compressed','synced','unsynced')) AS received,
          (SELECT COUNT(*) FROM renders r WHERE r.event_id = e.id AND r.status = 'done') AS ready
        FROM events e WHERE e.status = 'open' ORDER BY e.id DESC
        """
    )
    return {"role": staff.role, "events": [dict(row) for row in rows]}


class Grant(BaseModel):
    email: EmailStr
    role: Literal["user", "admin"] | None = None
    action: Literal["grant", "suspend", "restore", "remove"] = "grant"


@router.get("/access", dependencies=[Depends(require_owner)])
def access(conn: Db) -> dict:
    owner_emails = owners()
    rows = conn.execute(
        """
        SELECT g.email, g.role, COALESCE(b.status, 'active') AS status
        FROM staff_grants g LEFT JOIN staff_blocks b ON b.email = g.email
        ORDER BY g.email
        """
    )
    return {
        "owners": sorted(owner_emails),
        "people": [
            dict(row)
            for row in rows
            if row["email"] not in owner_emails and row["status"] != "removed"
        ],
    }


@router.post("/access", dependencies=[Depends(require_owner)])
def grant(body: Grant, staff: StaffSession, conn: Db) -> dict:
    email = body.email.strip().lower()
    if email in owners():
        raise failure(409, "Permanent owners cannot be changed, suspended, or removed.")
    if body.action == "grant" and body.role is None:
        raise failure(422, "Choose User or Admin.")
    if body.action != "grant" and body.role is not None:
        raise failure(422, "Only role grants accept a role.")

    conn.execute("BEGIN IMMEDIATE")
    member = conn.execute(
        "SELECT role FROM staff_grants WHERE email = ?", (email,)
    ).fetchone()
    block = conn.execute(
        "SELECT status FROM staff_blocks WHERE email = ?", (email,)
    ).fetchone()
    current_status = block["status"] if block else "active"
    if body.action == "grant":
        if current_status == "suspended":
            raise failure(409, "Restore this account before changing its role.")
        conn.execute(
            """
            INSERT INTO staff_grants (email, role, granted_by, updated_at) VALUES (?, ?, ?, ?)
            ON CONFLICT(email) DO UPDATE SET role=excluded.role,
              granted_by=excluded.granted_by, updated_at=excluded.updated_at
            """,
            (email, body.role, staff.email, now()),
        )
        conn.execute(
            "DELETE FROM staff_blocks WHERE email = ? AND status = 'removed'", (email,)
        )
        role, status = body.role, "active"
    else:
        if not member:
            raise failure(404, "This account is not a project member.")
        role = member["role"]
        if body.action == "restore":
            if current_status != "suspended":
                raise failure(409, "Only a suspended member can be restored.")
            conn.execute("DELETE FROM staff_blocks WHERE email = ?", (email,))
            status = "active"
        else:
            status = "suspended" if body.action == "suspend" else "removed"
            conn.execute(
                """
                INSERT INTO staff_blocks (email, status, changed_by, updated_at) VALUES (?, ?, ?, ?)
                ON CONFLICT(email) DO UPDATE SET status=excluded.status,
                  changed_by=excluded.changed_by, updated_at=excluded.updated_at
                """,
                (email, status, staff.email, now()),
            )
            conn.execute(
                "DELETE FROM staff_sessions WHERE email = ? COLLATE NOCASE", (email,)
            )
            if status == "removed":
                conn.execute("DELETE FROM staff_grants WHERE email = ?", (email,))
    conn.commit()
    return {"email": email, "role": role, "status": status}
