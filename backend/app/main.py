from fastapi import FastAPI

app = FastAPI(title="set-to-social")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
