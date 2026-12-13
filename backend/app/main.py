import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import (
    admin,
    audience_preferences,
    db,
    my_uploads,
    staff_auth,
    uploads,
    wrapped,
)
from app.acrcloud import Scanning
from app.replay.routes import public as replay_public
from app.replay.routes import staff as replay_staff
from app.routes.instagram import router as instagram_router
from app.settings import data_dir
from app.storage import LocalStorage
from app.sync.routes import router as sync_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    root = data_dir()
    root.mkdir(parents=True, exist_ok=True)
    app.state.db_path = root / "app.db"
    db.init(app.state.db_path)
    app.state.storage = LocalStorage(root / "uploads")
    # The API only records what is wanted. app.worker, a process of its own, does it.
    try:
        app.state.wrapped_recognition = (
            not app.state.local and Scanning.configured() is not None
        )
    except ValueError:
        logging.getLogger(__name__).error("Festival Wrapped settings are invalid.")
        app.state.wrapped_recognition = False
    yield


def health() -> dict[str, str]:
    return {"status": "ok"}


def create_app(*, local: bool = False) -> FastAPI:
    app = FastAPI(title="set-to-social", lifespan=lifespan)
    app.state.local = local
    app.include_router(sync_router)
    app.include_router(replay_public)
    app.include_router(replay_staff)
    app.include_router(uploads.router)
    app.include_router(my_uploads.router)
    app.include_router(audience_preferences.router)
    app.include_router(wrapped.router)
    app.include_router(staff_auth.router)
    app.include_router(admin.router)
    app.include_router(instagram_router)
    app.get("/api/health")(health)
    return app


app = create_app()
