"""Single-origin local webhook testing with the built signup page."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.routes.instagram import router

dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
app = FastAPI(openapi_url=None)
app.include_router(router)
app.mount("/assets", StaticFiles(directory=dist / "assets"))


@app.get("/signup")
def signup() -> FileResponse:
    return FileResponse(dist / "index.html", headers={"Cache-Control": "no-store"})
