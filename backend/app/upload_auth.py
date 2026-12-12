"""Verify the fan's email before issuing an upload capability."""

from typing import Annotated

from fastapi import Header, HTTPException

from app.staff_auth import Identity, verify_firebase_identity


def require_upload_email(
    authorization: Annotated[str | None, Header()] = None,
) -> Identity | None:
    if authorization and authorization.startswith("Bearer "):
        try:
            return verify_firebase_identity(
                authorization[7:], {"password", "google.com"}
            )
        except HTTPException as error:
            if error.status_code == 503:
                raise HTTPException(
                    503,
                    detail={
                        "message": "Email verification is temporarily unavailable."
                    },
                ) from None
    raise HTTPException(401, detail={"message": "Verify your email before uploading."})
