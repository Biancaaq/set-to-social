from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import admin, db, my_uploads, staff_auth, uploads
from app.routes.instagram import router as instagram_router
from app.settings import data_dir
from app.storage import LocalStorage
from app.sync.routes import router as sync_router
from app.sync.routes import sync_new_clips
from app.worker import Worker


@asynccontextmanager
async def lifespan(app: FastAPI):
    root = data_dir()
    root.mkdir(parents=True, exist_ok=True)
    app.state.db_path = root / "app.db"
    db.init(app.state.db_path)
    app.state.storage = LocalStorage(root / "uploads")
    app.state.worker = Worker(
        app.state.db_path,
        app.state.storage,
        on_idle=lambda: sync_new_clips(app),
        use_demo=app.state.local_demo,
    )
    app.state.worker.start()
    yield
    app.state.worker.stop()


def health() -> dict[str, str]:
    return {"status": "ok"}


def create_app(*, local_demo: bool = False) -> FastAPI:
    app = FastAPI(title="set-to-social", lifespan=lifespan)
    app.state.local_demo = local_demo
    app.include_router(sync_router)
    app.include_router(uploads.router)
    app.include_router(my_uploads.router)
    app.include_router(staff_auth.router)
    app.include_router(admin.router)
    app.include_router(instagram_router)
    app.get("/api/health")(health)
    return app


app = create_app()
