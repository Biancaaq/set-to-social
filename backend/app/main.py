from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import admin, db, uploads
from app.routes.instagram import router as instagram_router
from app.settings import data_dir
from app.storage import LocalStorage
from app.sync.routes import router as sync_router
from app.worker import Worker


@asynccontextmanager
async def lifespan(app: FastAPI):
    root = data_dir()
    root.mkdir(parents=True, exist_ok=True)
    app.state.db_path = root / "app.db"
    db.init(app.state.db_path)
    app.state.admin_key = admin.load_key()
    app.state.storage = LocalStorage(root / "uploads")
    app.state.worker = Worker(app.state.db_path, app.state.storage)
    app.state.worker.start()
    yield
    app.state.worker.stop()


app = FastAPI(title="set-to-social", lifespan=lifespan)
app.include_router(sync_router)
app.include_router(uploads.router)
app.include_router(admin.public)
app.include_router(admin.router)
app.include_router(instagram_router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
