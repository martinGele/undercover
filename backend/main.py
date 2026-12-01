"""The UnderCover backend."""

from fastapi import FastAPI

from backend import claims, documents, runs, workflow

app = FastAPI(title="UnderCover")


@app.get("/api/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the backend is running."""
    return {"status": "ok"}


for area in (claims, workflow, documents, runs):
    app.include_router(area.router)
