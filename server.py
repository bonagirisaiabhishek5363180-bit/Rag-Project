import os
import sys
import time
import urllib.request
import threading
from pathlib import Path


def check_health(timeout: float = 1.0) -> bool:
    try:
        req = urllib.request.urlopen("http://127.0.0.1:8000/api/health", timeout=timeout)
        return req.getcode() == 200
    except Exception:
        return False


def wait_for_server(max_seconds: int = 30) -> bool:
    start_time = time.time()
    while time.time() - start_time < max_seconds:
        if check_health(timeout=0.5):
            return True
        time.sleep(0.5)
    return False


if __name__ == "__main__" and ("--check" in sys.argv or "--wait" in sys.argv):
    if "--check" in sys.argv:
        sys.exit(0 if check_health() else 1)
    if "--wait" in sys.argv:
        sys.exit(0 if wait_for_server() else 1)

from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

from backend.app import create_app
from backend.core.config import get_settings


# ==============================================================================
# RAG Engine Integration
# ==============================================================================
class QueryRequest(BaseModel):
    query: str


class QueryResponse(BaseModel):
    question: str
    answer: str
    model: str
    contexts: list[str]
    sources: list[str]
    pipeline_stages: list[str]


_rag_run = None
_rag_error = None


def get_rag_runner():
    global _rag_run, _rag_error
    if _rag_run is not None:
        return _rag_run
    try:
        from rag_pipe_line import rag_run
        _rag_run = rag_run
        return _rag_run
    except Exception as e:
        _rag_error = str(e)
        raise


def _warmup_rag():
    try:
        get_rag_runner()
    except Exception:
        pass


@asynccontextmanager
async def server_lifespan(app_instance: FastAPI):
    # Auto-initialize SQLite tables for local dev
    try:
        from backend.core.db import get_runtime_engine
        from backend.models.base import Base
        import backend.models.user  # noqa: F401
        import backend.models.profile  # noqa: F401
        engine = get_runtime_engine()
        if "sqlite" in str(engine.url):
            Base.metadata.create_all(bind=engine)
    except Exception:
        pass

    # Warmup RAG in background thread
    threading.Thread(target=_warmup_rag, daemon=True).start()
    yield


# Initialize application with validated foundation and lifespan handler
settings = get_settings()
app = create_app(strict_env_validation=False, lifespan=server_lifespan)


@app.post("/api/query", response_model=QueryResponse, tags=["RAG Engine"])
def handle_query(req: QueryRequest):
    if not req.query or not req.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty.")
    try:
        rag = get_rag_runner()
        result = rag(req.query.strip())
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ==============================================================================
# Frontend Static Asset Serving
# ==============================================================================
class CachedStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        if any(path.endswith(ext) for ext in ('.mp4', '.webm', '.jpg', '.jpeg', '.png', '.webp', '.woff2', '.css', '.js')):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


DIST_DIR = Path(__file__).resolve().parent / "frontend" / "dist"
if DIST_DIR.exists():
    assets_dir = DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", CachedStaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        # Let API endpoints pass through
        if full_path.startswith("api/") or full_path == "health":
            raise HTTPException(status_code=404, detail="Not Found")

        file_path = DIST_DIR / full_path
        if full_path and file_path.is_file():
            headers = {}
            if any(full_path.endswith(ext) for ext in ('.mp4', '.webm', '.jpg', '.jpeg', '.png', '.webp', '.woff2', '.css', '.js')):
                headers["Cache-Control"] = "public, max-age=31536000, immutable"
            return FileResponse(file_path, headers=headers)
        return FileResponse(
            DIST_DIR / "index.html",
            headers={"Cache-Control": "no-cache, must-revalidate"}
        )

if __name__ == "__main__":
    import uvicorn
    print("\n" + "=" * 55)
    print("  DocSage Server running at: http://127.0.0.1:8000")
    print("  Full-Stack Auth, Profile & RAG Engine Active")
    print("  Press Ctrl+C to stop the server")
    print("=" * 55 + "\n")
    uvicorn.run(app, host=settings.HOST, port=settings.PORT)
