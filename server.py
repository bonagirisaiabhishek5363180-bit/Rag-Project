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

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

app = FastAPI(title="Mondroid RAG API")

# Enable CORS for development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class QueryRequest(BaseModel):
    query: str


class QueryResponse(BaseModel):
    question: str
    answer: str
    model: str
    contexts: list[str]
    sources: list[str]
    pipeline_stages: list[str]


# Lazy / background loader for RAG pipeline to ensure instantaneous server startup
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
        print("[Mondroid] Pre-warming RAG models and ChromaDB in background...")
        get_rag_runner()
        print("[Mondroid] RAG pipeline is ready!")
    except Exception as e:
        print(f"[Mondroid] Background RAG pre-warm error: {e}")


@app.on_event("startup")
def startup_event():
    threading.Thread(target=_warmup_rag, daemon=True).start()


@app.post("/api/query", response_model=QueryResponse)
def handle_query(req: QueryRequest):
    if not req.query or not req.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty.")
    try:
        rag = get_rag_runner()
        result = rag(req.query.strip())
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "service": "mondroid-rag",
        "rag_ready": _rag_run is not None,
    }


class CachedStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        # Cache videos, images, and immutable bundled assets for 1 year
        if any(path.endswith(ext) for ext in ('.mp4', '.webm', '.jpg', '.jpeg', '.png', '.webp', '.woff2', '.css', '.js')):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


# Mount static production build if it exists
DIST_DIR = Path(__file__).resolve().parent / "frontend" / "dist"
if DIST_DIR.exists():
    assets_dir = DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", CachedStaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        file_path = DIST_DIR / full_path
        if full_path and file_path.is_file():
            headers = {}
            if any(full_path.endswith(ext) for ext in ('.mp4', '.webm', '.jpg', '.jpeg', '.png', '.webp', '.woff2', '.css', '.js')):
                headers["Cache-Control"] = "public, max-age=31536000, immutable"
            return FileResponse(file_path, headers=headers)
        # index.html ensures users instantly receive new builds without stale JS
        return FileResponse(
            DIST_DIR / "index.html",
            headers={"Cache-Control": "no-cache, must-revalidate"}
        )

if __name__ == "__main__":
    import uvicorn
    print("\n" + "=" * 55)
    print("  Mondroid Server running at: http://127.0.0.1:8000")
    print("  Frontend UI & RAG API are active")
    print("  Press Ctrl+C to stop the server")
    print("=" * 55 + "\n")
    uvicorn.run(app, host="127.0.0.1", port=8000)
