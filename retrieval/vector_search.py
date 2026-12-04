"""Chroma stores scoped to an authenticated profile.

Non-API scripts retain the legacy default store. The HTTP API binds a profile store
for the duration of each request so retrieval helpers resolve the correct index.
"""
import contextvars
import hashlib
import importlib.util
import os
import shutil
import sqlite3
import sys
import threading
from contextlib import contextmanager
from pathlib import Path


EMBED_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
default_chroma = "./chroma_db"
chroma_dir = os.getenv("CHROMA_DIR", default_chroma)

_active_store = contextvars.ContextVar("docsage_chroma_store", default=None)
_stores = {}
_embeddings = None
_store_lock = threading.RLock()


def profile_storage_key(user_id):
    """Return a filesystem-safe, non-reversible key for a profile ID."""
    if not user_id:
        raise ValueError("A profile ID is required for vector storage.")
    return hashlib.sha256(str(user_id).encode("utf-8")).hexdigest()


def profile_store_path(user_id):
    root = Path(os.getenv("CHROMA_DIR", default_chroma)).expanduser().resolve()
    return root / "profiles" / profile_storage_key(user_id)


def delete_profile_store(user_id):
    """Removes one profile's persistent vectors and retrieval caches."""
    root = Path(os.getenv("CHROMA_DIR", default_chroma)).expanduser().resolve()
    path = profile_store_path(user_id).resolve()
    if path.parent != (root / "profiles").resolve():
        raise ValueError("Profile vector-store path is outside its expected directory.")

    if is_pgvector_mode():
        from retrieval.pgvector_store import delete_all_pg_user_documents

        delete_all_pg_user_documents(user_id)

    key = str(path)
    with _store_lock:
        store = _stores.pop(key, None)

    if store is not None:
        client = getattr(store[0], "_client", None)
        system = getattr(client, "_system", None)
        stop = getattr(system, "stop", None)
        if callable(stop):
            try:
                stop()
            except Exception as exc:
                raise OSError("Could not close the profile vector store.") from exc
        del store

    structure_module = sys.modules.get("retrieval.structure_retrieval")
    if structure_module is not None:
        with structure_module._INDEX_LOCK:
            structure_module._INDEXES.pop(key, None)

    bm25_module = sys.modules.get("retrieval.bm25_search")
    if bm25_module is not None:
        with bm25_module._cache_lock:
            bm25_module._cache.pop(key, None)

    if path.exists():
        shutil.rmtree(path)


def _embedding_function():
    global _embeddings
    with _store_lock:
        if _embeddings is None:
            from langchain_huggingface import HuggingFaceEmbeddings
            _embeddings = HuggingFaceEmbeddings(model_name=EMBED_MODEL)
        return _embeddings


def _create(persist_directory):
    from langchain_chroma import Chroma

    db = Chroma(
        persist_directory=str(persist_directory),
        embedding_function=_embedding_function(),
    )
    ret = db.as_retriever(search_type="mmr", search_kwargs={"k": 8, "fetch_k": 25})
    return db, ret


def _get_or_create(path, user_id=None):
    key = str(path)
    with _store_lock:
        if key not in _stores:
            if user_id is not None and is_pgvector_mode():
                from retrieval.pgvector_store import PgVectorProfileStore

                db = PgVectorProfileStore(user_id)
                ret = db.as_retriever(search_type="mmr", search_kwargs={"k": 8, "fetch_k": 25})
                _stores[key] = (db, ret)
            else:
                _stores[key] = _create(path)
        return _stores[key]


def _active():
    return _active_store.get()


def current_store_key():
    active = _active()
    if active:
        return active["key"]
    return str(Path(os.getenv("CHROMA_DIR", default_chroma)).expanduser().resolve())


@contextmanager
def use_profile_store(user_id):
    path = profile_store_path(user_id)
    db, ret = _get_or_create(path, user_id=user_id)
    active = {"key": str(path), "vector_db": db, "retriever": ret}
    token = _active_store.set(active)
    try:
        yield db
    finally:
        _active_store.reset(token)


_REAL_CREATE = _create
_REAL_USE_PROFILE_STORE = use_profile_store


def is_pgvector_mode() -> bool:
    """Use Neon pgvector + Gemini embeddings in production or when local Chroma/Torch is absent."""
    if _create is not _REAL_CREATE or use_profile_store is not _REAL_USE_PROFILE_STORE:
        return False

    mode = (os.getenv("RAG_VECTOR_STORE") or "auto").strip().lower()
    if mode in ("pgvector", "neon", "postgres"):
        return True
    if mode in ("chroma", "local"):
        return False

    if (os.getenv("APP_ENV") or "").strip().lower() == "production":
        return True
    if importlib.util.find_spec("langchain_chroma") is None or importlib.util.find_spec("langchain_huggingface") is None:
        return True
    return False


def count_profile_chunks(user_id) -> int:
    """Return the indexed chunk count without instantiating embedding models when possible."""
    path = profile_store_path(user_id)
    key = str(path)
    with _store_lock:
        cached = _stores.get(key)
    if cached is not None:
        return int(cached[0]._collection.count())

    # Preserve test doubles that patch _create or use_profile_store.
    if _create is not _REAL_CREATE or use_profile_store is not _REAL_USE_PROFILE_STORE:
        with use_profile_store(user_id) as db:
            return int(db._collection.count())

    if is_pgvector_mode():
        from retrieval.pgvector_store import count_pg_chunks

        return count_pg_chunks(user_id)

    sqlite_path = path / "chroma.sqlite3"
    if not sqlite_path.exists():
        return 0

    con = None
    try:
        con = sqlite3.connect(f"file:{sqlite_path}?mode=ro", uri=True, timeout=2.0)
        row = con.execute(
            "SELECT COUNT(*) FROM embeddings e "
            "JOIN segments s ON e.segment_id = s.id "
            "JOIN collections c ON s.collection = c.id "
            "WHERE c.name = ?",
            ("langchain",),
        ).fetchone()
        return int(row[0]) if row else 0
    except sqlite3.Error:
        with use_profile_store(user_id) as db:
            return int(db._collection.count())
    finally:
        if con is not None:
            con.close()


def __getattr__(name):
    if name not in ("vector_db", "retriever"):
        raise AttributeError(name)

    active = _active()
    if active:
        return active[name]

    path = Path(os.getenv("CHROMA_DIR", default_chroma)).expanduser().resolve()
    db, ret = _get_or_create(path)
    return db if name == "vector_db" else ret


def refresh_vector_db():
    active = _active()
    if active:
        return active["vector_db"]

    path = Path(os.getenv("CHROMA_DIR", default_chroma)).expanduser().resolve()
    key = str(path)
    with _store_lock:
        _stores[key] = _create(path)
        return _stores[key][0]


def vector_search(query):
    import retrieval.vector_search as self_module
    return self_module.retriever.invoke(query)
