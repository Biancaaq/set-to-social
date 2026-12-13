from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import admin, db, staff_auth, uploads
from app.replay.auto import AutoReplay
from app.replay.routes import public as replay_public
from app.replay.routes import staff as replay_staff
from app.routes.instagram import router as instagram_router
from app.settings import data_dir
from app.storage import LocalStorage
from app.sync.routes import router as sync_router
from app.worker import Worker


def _staff_busy(app: FastAPI, event_id: int) -> bool:
    """Is staff syncing, or making the lineup, for this event right now?"""
    for name in ("sync_jobs", "replay_jobs"):
        job = app.state.__dict__.get(name, {}).get(event_id)
        if job is not None and job.running:
            return True
    return False


@asynccontextmanager
async def lifespan(app: FastAPI):
    root = data_dir()
    root.mkdir(parents=True, exist_ok=True)
    app.state.db_path = root / "app.db"
    db.init(app.state.db_path)
    app.state.storage = LocalStorage(root / "uploads")
    app.state.auto_replay = AutoReplay.from_env(
        root, busy=lambda e: _staff_busy(app, e)
    )
    app.state.worker = Worker(
        app.state.db_path,
        app.state.storage,
        on_clip_ready=app.state.auto_replay.clip_ready
        if app.state.auto_replay
        else None,
    )
    app.state.worker.start()
    yield
    app.state.worker.stop()
    if app.state.auto_replay:
        app.state.auto_replay.stop()


app = FastAPI(title="set-to-social", lifespan=lifespan)
app.include_router(sync_router)
app.include_router(replay_public)
app.include_router(replay_staff)
app.include_router(uploads.router)
app.include_router(staff_auth.router)
app.include_router(admin.router)
app.include_router(instagram_router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
