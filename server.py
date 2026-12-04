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
from typing import Optional
from fastapi import FastAPI, HTTPException, UploadFile, File, Depends
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from backend.app import create_app
from backend.core.config import get_settings
from backend.core.security import SimpleRateLimiter
from backend.core.errors import RateLimitExceededError
from backend.models import User
from backend.routes.auth import get_current_user

import logging
logger = logging.getLogger("docsage.rag")



# ==============================================================================
# RAG Engine Integration
# ==============================================================================
class ChatTurn(BaseModel):
    role: str = Field(..., pattern="^(user|assistant)$")
    content: str = Field(..., max_length=4000)


class QueryRequest(BaseModel):
    query: str = Field(..., max_length=2000)
    # optional, backward compatible: previous turns for follow-up questions, and document scoping
    history: Optional[list[ChatTurn]] = Field(default=None, max_length=12)
    sources: Optional[list[str]] = Field(default=None, max_length=10)


class QueryResponse(BaseModel):
    question: str
    answer: str
    model: str
    contexts: list[str]
    sources: list[str]
    pipeline_stages: list[str]
    verification: Optional[dict] = None
    gate: Optional[dict] = None
    latency_ms: Optional[float] = None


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


_DEFAULT_GET_RAG_RUNNER = get_rag_runner


def _warmup_rag():
    try:
        get_rag_runner()
    except Exception:
        pass


@asynccontextmanager
async def server_lifespan(app_instance: FastAPI):
    if settings.APP_ENV == "production":
        settings.validate_runtime_env(strict=True)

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

    # Warmup RAG in background thread (set WARMUP_RAG=0 on 512 MB free instances)
    if os.getenv("WARMUP_RAG", "1") == "1":
        threading.Thread(target=_warmup_rag, daemon=True).start()
    yield


# Initialize application with validated foundation and lifespan handler
settings = get_settings()
app = create_app(strict_env_validation=False, lifespan=server_lifespan)


rag_rate_limiter = SimpleRateLimiter()


@app.post("/api/query", response_model=QueryResponse, tags=["RAG Engine"])
def handle_query(
    req: QueryRequest,
    current_user: User = Depends(get_current_user),
):
    if not req.query or not req.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty.")

    # Rate limit each profile's private knowledge base independently.
    rate_key = f"rag:user:{current_user.id}"
    try:
        rag_rate_limiter.check_rate_limit(rate_key, max_attempts=60, window_seconds=60)
    except RateLimitExceededError as rle:
        raise HTTPException(status_code=429, detail=f"Rate limit exceeded: {rle}")

    try:
        from retrieval.vector_search import count_profile_chunks, use_profile_store

        if get_rag_runner is _DEFAULT_GET_RAG_RUNNER and count_profile_chunks(current_user.id) == 0:
            raise HTTPException(
                status_code=400,
                detail="No indexed documents found in your workspace. Please upload at least one document first.",
            )

        with use_profile_store(current_user.id):
            rag = get_rag_runner()
            history = [t.model_dump() for t in req.history] if req.history else None
            return rag(req.query.strip(), sources=req.sources or None, history=history)
    except HTTPException:
        raise
    except ValueError as e:
        # e.g. "No indexed source matches ..." -> client error, safe message
        raise HTTPException(status_code=400, detail=str(e)[:300])
    except Exception as e:
        # never echo internal exception text (provider errors can include request details)
        logger.exception("RAG query failed: %s", type(e).__name__)
        raise HTTPException(status_code=503, detail="The answer service is temporarily unavailable. Please try again.")


def require_ingest_user(current_user: User = Depends(get_current_user)) -> User:
    """Require a profile identity for private document operations."""
    return current_user


def profile_sources_dir(user_id: str) -> Path:
    from backend.services.profile_data_service import profile_sources_dir as get_profile_sources_dir

    return get_profile_sources_dir(user_id)


ALLOWED_EXTENSIONS = {
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".doc": "application/msword",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".ppt": "application/vnd.ms-powerpoint",
    ".csv": "text/csv",
}

MAX_FILE_SIZE = 25 * 1024 * 1024  # 25 MB
MAX_USER_STORAGE_BYTES = 100 * 1024 * 1024  # 100 MB per workspace


@app.get("/api/documents", tags=["RAG Documents"])
def list_documents(current_user: User = Depends(get_current_user)):
    from retrieval.vector_search import count_profile_chunks, is_pgvector_mode

    if is_pgvector_mode():
        from retrieval.pgvector_store import list_pg_documents

        docs = list_pg_documents(current_user.id)
        total_chunks = count_profile_chunks(current_user.id)
        return {
            "documents": docs,
            "total_chunks": total_chunks,
        }

    sources_dir = profile_sources_dir(current_user.id)
    docs = []
    if sources_dir.exists():
        for f in sorted(sources_dir.iterdir()):
            if f.is_file() and f.suffix.lower() in ALLOWED_EXTENSIONS:
                ext = f.suffix.lower().lstrip(".")
                size_kb = round(f.stat().st_size / 1024, 1)
                docs.append({
                    "name": f.name,
                    "type": ext,
                    "description": f"Repository source file ({size_kb} KB)",
                    "meta": f"{size_kb} KB",
                })
    total_chunks = count_profile_chunks(current_user.id)

    return {
        "documents": docs,
        "total_chunks": total_chunks,
    }


@app.post("/api/upload", tags=["RAG Ingestion"])
async def upload_document(
    file: UploadFile = File(...),
    current_user: User = Depends(require_ingest_user),
):
    try:
        rag_rate_limiter.check_rate_limit(f"upload:user:{current_user.id}", max_attempts=15, window_seconds=60)
    except RateLimitExceededError as rle:
        raise HTTPException(status_code=429, detail=f"Rate limit exceeded: {rle}")

    if not file.filename:
        raise HTTPException(status_code=400, detail="No file provided.")

    # Strictly sanitize filename to prevent directory traversal (DOCSAGE-002)
    safe_name = Path(file.filename).name.strip()
    if not safe_name or safe_name in (".", "..") or ".." in safe_name or "/" in safe_name or "\\" in safe_name:
        raise HTTPException(status_code=400, detail="Invalid filename.")

    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        allowed_list = ", ".join(sorted(ALLOWED_EXTENSIONS.keys()))
        ext_label = ext or "no extension"
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported file type ({ext_label}). We don't support these types of documents. Supported formats: {allowed_list}",
        )

    # Read streaming body in chunks to strictly enforce 25 MB cap on chunked encoding (DOCSAGE-006)
    content = b""
    while True:
        chunk = await file.read(65536)
        if not chunk:
            break
        content += chunk
        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=413,
                detail=f"File size exceeds maximum allowed size of {MAX_FILE_SIZE // (1024 * 1024)} MB.",
            )

    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    from backend.services.storage_service import validate_document_upload
    validate_document_upload(safe_name, content)

    # 1. Save temporarily (or persistently in local Chroma mode) with path containment and quota checks
    from retrieval.vector_search import is_pgvector_mode, profile_storage_key

    use_pg = is_pgvector_mode()
    owner_key = profile_storage_key(current_user.id)
    sources_dir = profile_sources_dir(current_user.id)
    sources_dir.mkdir(parents=True, exist_ok=True)
    dest_path = (sources_dir / safe_name).resolve()
    if not dest_path.is_relative_to(sources_dir.resolve()):
        raise HTTPException(status_code=400, detail="Access denied: path traversal detected.")

    if use_pg:
        from retrieval.pgvector_store import get_pg_workspace_bytes

        existing_bytes = get_pg_workspace_bytes(current_user.id)
    else:
        existing_bytes = sum(
            f.stat().st_size for f in sources_dir.iterdir()
            if f.is_file() and f.name != safe_name
        )
    if existing_bytes + len(content) > MAX_USER_STORAGE_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Workspace storage limit exceeded (100 MB maximum). Remove unused documents before uploading.",
        )

    dest_path.write_bytes(content)

    # 2. Upload to Neon Object Storage bucket using sanitized safe_name
    content_type = file.content_type or ALLOWED_EXTENSIONS.get(ext) or "application/octet-stream"
    try:
        from backend.services.storage_service import upload_object
        upload_object(f"documents/{owner_key}/{safe_name}", content, content_type)
    except Exception as e:
        print(f"[Upload] Storage upload notice: {e}")

    # 3. Parse and chunk the document
    try:
        from doc_loader import load_document
        from langchain_text_splitters import RecursiveCharacterTextSplitter
        from retrieval.embeddings import EmbeddingServiceError
        from retrieval.structure import structure_split
        from retrieval.vector_search import use_profile_store
        from retrieval.structure_retrieval import get_index
        from retrieval.bm25_search import refresh_bm25

        try:
            parsed_docs = load_document(str(dest_path))
        except Exception as parse_err:
            dest_path.unlink(missing_ok=True)
            logger.warning("Document parse failure for %s: %s", safe_name, type(parse_err).__name__)
            raise HTTPException(status_code=422, detail="Could not parse document contents cleanly.")

        if not parsed_docs:
            dest_path.unlink(missing_ok=True)
            raise HTTPException(status_code=422, detail="Could not extract any readable content from document.")

        if use_pg:
            for parsed_doc in parsed_docs:
                meta = dict(getattr(parsed_doc, "metadata", {}) or {})
                meta["source"] = safe_name
                parsed_doc.metadata = meta

        structure_aware = os.getenv("STRUCTURE_AWARE", "1") == "1"
        if structure_aware:
            chunks = structure_split(parsed_docs, chunk_size=800, chunk_overlap=150)
        else:
            splitter = RecursiveCharacterTextSplitter(
                chunk_size=800, chunk_overlap=150, separators=["\n\n", "\n", ",", ".", " ", ""]
            )
            chunks = splitter.split_documents(parsed_docs)

        with use_profile_store(current_user.id) as vector_db:
            if chunks:
                if use_pg:
                    from backend.services.storage_service import get_s3_client

                    storage_key = f"documents/{owner_key}/{safe_name}" if get_s3_client() is not None else None
                    vector_db.add_documents(
                        chunks,
                        filename=safe_name,
                        content_type=content_type,
                        storage_key=storage_key,
                        file_size_bytes=len(content),
                    )
                else:
                    vector_db.add_documents(chunks)
                get_index(refresh=True)
                refresh_bm25()
            total_count = vector_db._collection.count()

        if use_pg:
            dest_path.unlink(missing_ok=True)

        return {
            "success": True,
            "name": safe_name,
            "type": ext.lstrip("."),
            "description": f"Indexed repository file ({len(chunks)} chunks)",
            "meta": f"{len(parsed_docs)} pages • {len(chunks)} chunks",
            "chunks": len(chunks),
            "total_chunks": total_count,
        }
    except HTTPException:
        raise
    except EmbeddingServiceError:
        dest_path.unlink(missing_ok=True)
        logger.exception("Embedding generation failed for %s", safe_name)
        raise HTTPException(
            status_code=503,
            detail="The document indexing service is temporarily unavailable. Check your GEMINI_API_KEY or try again shortly.",
        )
    except Exception:
        dest_path.unlink(missing_ok=True)
        logger.exception("Indexing failed for %s", safe_name)
        raise HTTPException(status_code=500, detail="Failed to process and index document.")


@app.delete("/api/documents/{filename}", tags=["RAG Documents"])
def delete_document(
    filename: str,
    current_user: User = Depends(require_ingest_user),
):
    try:
        rag_rate_limiter.check_rate_limit(f"delete:user:{current_user.id}", max_attempts=30, window_seconds=60)
    except RateLimitExceededError as rle:
        raise HTTPException(status_code=429, detail=f"Rate limit exceeded: {rle}")
    safe_filename = Path(filename).name.strip()
    if not safe_filename or safe_filename in (".", "..") or ".." in safe_filename or "/" in safe_filename or "\\" in safe_filename:
        raise HTTPException(status_code=400, detail="Invalid filename.")

    from retrieval.vector_search import profile_storage_key

    owner_key = profile_storage_key(current_user.id)
    sources_dir = profile_sources_dir(current_user.id)
    local_file = (sources_dir / safe_filename).resolve()
    if not local_file.is_relative_to(sources_dir.resolve()):
        raise HTTPException(status_code=400, detail="Access denied: path traversal detected.")
    file_existed = False
    if local_file.is_file():
        try:
            local_file.unlink()
            file_existed = True
        except Exception as e:
            print(f"[Delete] Local file removal error: {e}")

    # Remove from Neon Object Storage if present
    try:
        from backend.services.storage_service import delete_object
        delete_object(f"documents/{owner_key}/{safe_filename}")
    except Exception as se:
        print(f"[Delete] Storage removal notice: {se}")

    deleted_chunks = 0
    total_chunks = 0
    try:
        from retrieval.vector_search import is_pgvector_mode, use_profile_store
        from retrieval.structure_retrieval import get_index
        from retrieval.bm25_search import refresh_bm25

        use_pg = is_pgvector_mode()
        with use_profile_store(current_user.id) as vector_db:
            if use_pg:
                from retrieval.pgvector_store import delete_pg_document

                deleted_chunks = delete_pg_document(current_user.id, safe_filename)
                if deleted_chunks:
                    get_index(refresh=True)
                    refresh_bm25()
                total_chunks = vector_db._collection.count()
            else:
                all_data = vector_db._collection.get(include=["metadatas"])
                ids_to_delete = []
                if all_data and "ids" in all_data and "metadatas" in all_data:
                    for doc_id, meta in zip(all_data["ids"], all_data["metadatas"]):
                        if not meta:
                            continue
                        source = str(meta.get("source", ""))
                        if os.path.basename(source.replace("\\", "/")) == safe_filename:
                            ids_to_delete.append(doc_id)

                if ids_to_delete:
                    vector_db._collection.delete(ids=ids_to_delete)
                    deleted_chunks = len(ids_to_delete)
                    get_index(refresh=True)
                    refresh_bm25()
                total_chunks = vector_db._collection.count()
    except Exception as e:
        logger.exception("Vector store deletion failed for %s", safe_filename)
        raise HTTPException(status_code=500, detail="Failed to delete the document from your vector store.")

    if not file_existed and deleted_chunks == 0:
        raise HTTPException(status_code=404, detail=f"Document '{safe_filename}' not found in knowledge base.")

    return {
        "success": True,
        "filename": safe_filename,
        "deleted_chunks": deleted_chunks,
        "total_chunks": total_chunks,
    }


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
