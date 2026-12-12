"""Single-origin local webhook testing with the built signup page."""

from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import db
from app.routes.instagram import router

dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    with TemporaryDirectory(prefix="instagram-preview-") as directory:
        app.state.db_path = Path(directory) / "preview.db"
        db.init(app.state.db_path)
        yield


app = FastAPI(openapi_url=None, lifespan=lifespan)
app.include_router(router)
app.mount("/assets", StaticFiles(directory=dist / "assets"))


@app.get("/signup")
def signup() -> FileResponse:
    return FileResponse(dist / "index.html", headers={"Cache-Control": "no-store"})
