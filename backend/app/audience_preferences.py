"""Private, optional audience preferences for the verified fan account."""

import sqlite3
import time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, StrictBool

from app.db import get_db, now
from app.staff_auth import Identity
from app.upload_auth import require_upload_email

router = APIRouter(prefix="/api/me/audience-preferences")

AgeBand = Literal["18-24", "25-34", "35-44", "45-54", "55-64", "65+"]
CONSENT_VERSION = "artist-promo-email-v1"
Db = Annotated[sqlite3.Connection, Depends(get_db)]


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    age_band: AgeBand | None
    marketing_opt_in: StrictBool


def account(identity: Annotated[Identity | None, Depends(require_upload_email)]) -> str:
    if identity is None or identity.expires <= time.time():
        raise HTTPException(
            401, detail={"message": "Sign in to manage your preferences."}
        )
    return identity.uid


Account = Annotated[str, Depends(account)]


@router.get("", response_model=Preferences)
def get_preferences(uid: Account, conn: Db, response: Response) -> Preferences:
    response.headers["Cache-Control"] = "private, no-store"
    row = conn.execute(
        """SELECT age_band, marketing_opt_in, consent_version FROM audience_preferences
           WHERE uid = ?""",
        (uid,),
    ).fetchone()
    return Preferences(
        age_band=row["age_band"] if row else None,
        marketing_opt_in=bool(
            row
            and row["marketing_opt_in"]
            and row["consent_version"] == CONSENT_VERSION
        ),
    )


@router.put("", response_model=Preferences)
def save_preferences(
    uid: Account, conn: Db, response: Response, preferences: Preferences
) -> Preferences:
    response.headers["Cache-Control"] = "private, no-store"
    timestamp = now()
    affirmative = preferences.marketing_opt_in
    with conn:
        conn.execute(
            """
            INSERT INTO audience_preferences
                (uid, age_band, marketing_opt_in, updated_at, consent_version, consented_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(uid) DO UPDATE SET
                age_band = excluded.age_band,
                marketing_opt_in = excluded.marketing_opt_in,
                updated_at = excluded.updated_at,
                consent_version = excluded.consent_version,
                consented_at = CASE
                    WHEN excluded.marketing_opt_in = 1 AND audience_preferences.marketing_opt_in = 1
                        AND excluded.consent_version = audience_preferences.consent_version
                    THEN audience_preferences.consented_at
                    ELSE excluded.consented_at
                END
            """,
            (
                uid,
                preferences.age_band,
                int(affirmative),
                timestamp,
                CONSENT_VERSION if affirmative else None,
                timestamp if affirmative else None,
            ),
        )
    return preferences
