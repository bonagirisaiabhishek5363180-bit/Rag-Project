"""Owner-scoped Neon PostgreSQL (pgvector) storage backend for RAG documents and chunks."""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from langchain_core.documents import Document
from sqlalchemy import func, select

from backend.core.db import execute_with_cold_start_retry, get_runtime_engine, get_session_factory
from backend.models.rag import RagChunk, RagDocument
from retrieval.embeddings import GeminiEmbeddings, get_cloud_embeddings


def _parse_embedding(raw) -> List[float]:
    if raw is None:
        return []
    if isinstance(raw, str):
        return [float(x) for x in json.loads(raw)]
    return [float(x) for x in raw]


def _serialize_embedding(vec: Sequence[float], dialect_name: str):
    floats = [float(x) for x in vec]
    if dialect_name == "sqlite":
        return json.dumps(floats)
    return floats


def _normalize_query_vector(embedding: Sequence[float]) -> List[float]:
    floats = [float(x) for x in embedding]
    norm = math.sqrt(sum(x * x for x in floats))
    if norm > 0.0:
        return [x / norm for x in floats]
    return floats


def _matches_filter(meta: Optional[dict], flt: Optional[dict]) -> bool:
    if not flt:
        return True
    meta = meta or {}
    for key, expected in flt.items():
        actual = meta.get(key)
        if isinstance(expected, dict) and "$in" in expected:
            if actual not in expected["$in"]:
                return False
        elif actual != expected:
            return False
    return True


def _apply_sql_metadata_filters(stmt, flt: Optional[dict]):
    if not flt:
        return stmt
    for key, expected in flt.items():
        if isinstance(expected, dict) and "$in" in expected:
            values = [str(v) for v in (expected.get("$in") or [])]
            if not values:
                return stmt.where(RagChunk.id == "__never_matches__")
            stmt = stmt.where(RagChunk.chunk_metadata[key].as_string().in_(values))
        else:
            stmt = stmt.where(RagChunk.chunk_metadata[key].as_string() == str(expected))
    return stmt


class PgVectorCollectionAdapter:
    """Minimal Chroma-collection-compatible adapter backed by Neon rag_chunks."""

    def __init__(self, store: "PgVectorProfileStore"):
        self._store = store

    def count(self) -> int:
        return count_pg_chunks(self._store.user_id)

    def get(self, where: Optional[dict] = None, include: Optional[Sequence[str]] = None) -> Dict[str, list]:
        def _query():
            session_factory = get_session_factory()
            with session_factory() as db:
                rows = db.execute(
                    select(RagChunk.id, RagChunk.content, RagChunk.chunk_metadata)
                    .join(RagDocument, RagChunk.document_id == RagDocument.id)
                    .where(RagDocument.owner_id == self._store.user_id)
                    .order_by(RagChunk.created_at.asc(), RagChunk.id.asc())
                ).all()
                ids, docs, metas = [], [], []
                for chunk_id, content, meta in rows:
                    meta_dict = dict(meta or {})
                    if _matches_filter(meta_dict, where):
                        ids.append(chunk_id)
                        docs.append(content)
                        metas.append(meta_dict)
                return {
                    "ids": ids,
                    "documents": docs,
                    "metadatas": metas,
                }

        return execute_with_cold_start_retry(_query)

    def delete(self, ids: Sequence[str]) -> None:
        target_ids = [str(item) for item in (ids or []) if item]
        if not target_ids:
            return

        def _delete():
            session_factory = get_session_factory()
            with session_factory() as db:
                owned_doc_ids = select(RagDocument.id).where(RagDocument.owner_id == self._store.user_id)
                db.query(RagChunk).filter(
                    RagChunk.document_id.in_(owned_doc_ids),
                    RagChunk.id.in_(target_ids),
                ).delete(synchronize_session=False)
                db.flush()
                # Prune parent documents left with 0 chunks.
                remaining_doc_ids = {
                    row[0]
                    for row in db.execute(
                        select(RagChunk.document_id)
                        .join(RagDocument, RagChunk.document_id == RagDocument.id)
                        .where(RagDocument.owner_id == self._store.user_id)
                        .distinct()
                    ).all()
                }
                empty_docs = (
                    db.query(RagDocument)
                    .filter(RagDocument.owner_id == self._store.user_id)
                    .all()
                )
                for doc in empty_docs:
                    if doc.id not in remaining_doc_ids:
                        db.delete(doc)
                db.commit()

        execute_with_cold_start_retry(_delete)


class PgRetriever:
    """Retriever compatible with LangChain's .invoke(query) using MMR over pgvector."""

    def __init__(self, store: "PgVectorProfileStore", search_type: str = "mmr", search_kwargs: Optional[dict] = None):
        self._store = store
        self.search_type = search_type
        self.search_kwargs = dict(search_kwargs or {"k": 8, "fetch_k": 25})

    def invoke(self, query: str) -> List[Document]:
        k = max(1, int(self.search_kwargs.get("k", 8)))
        fetch_k = max(k, int(self.search_kwargs.get("fetch_k", 25)))
        lambda_mult = float(self.search_kwargs.get("lambda_mult", 0.5))

        qv = np.array(self._store.embeddings.embed_query(query), dtype="float32")
        qnorm = float(np.linalg.norm(qv))
        if qnorm > 0.0:
            qv = qv / qnorm

        if self.search_type != "mmr":
            return self._store.similarity_search_by_vector(qv.tolist(), k=k)

        candidates = self._store._similarity_search_with_vectors(qv.tolist(), k=fetch_k)
        if len(candidates) <= k:
            return [doc for doc, _ in candidates]

        return _maximal_marginal_relevance(qv, candidates, k=k, lambda_mult=lambda_mult)


def _maximal_marginal_relevance(
    query_vec: np.ndarray,
    candidates: List[Tuple[Document, np.ndarray]],
    k: int,
    lambda_mult: float = 0.5,
) -> List[Document]:
    if not candidates:
        return []
    mat = np.vstack([vec for _, vec in candidates])
    q_sims = mat @ query_vec
    selected = [int(np.argmax(q_sims))]
    selected_set = set(selected)

    while len(selected) < min(k, len(candidates)):
        best_idx = None
        best_score = float("-inf")
        sel_vecs = mat[selected]
        for idx in range(len(candidates)):
            if idx in selected_set:
                continue
            redundancy = float(np.max(sel_vecs @ mat[idx])) if len(sel_vecs) else 0.0
            score = lambda_mult * float(q_sims[idx]) - (1.0 - lambda_mult) * redundancy
            if score > best_score:
                best_score = score
                best_idx = idx
        if best_idx is None:
            break
        selected.append(best_idx)
        selected_set.add(best_idx)

    return [candidates[idx][0] for idx in selected]


class PgVectorProfileStore:
    """Owner-scoped vector store backed by Neon PostgreSQL + pgvector."""

    def __init__(self, user_id: str, embedder: Optional[GeminiEmbeddings] = None):
        if not user_id:
            raise ValueError("A profile ID is required for vector storage.")
        self.user_id = str(user_id)
        self._embedder = embedder
        self._collection = PgVectorCollectionAdapter(self)

    @property
    def embeddings(self) -> GeminiEmbeddings:
        if self._embedder is None:
            self._embedder = get_cloud_embeddings()
        return self._embedder

    def as_retriever(self, search_type: str = "mmr", search_kwargs: Optional[dict] = None) -> PgRetriever:
        return PgRetriever(self, search_type=search_type, search_kwargs=search_kwargs)

    def get(self, where: Optional[dict] = None, include: Optional[Sequence[str]] = None) -> Dict[str, list]:
        return self._collection.get(where=where, include=include)

    def add_documents(
        self,
        documents: Sequence[Document],
        filename: Optional[str] = None,
        content_type: Optional[str] = None,
        storage_key: Optional[str] = None,
        file_size_bytes: Optional[int] = None,
    ) -> int:
        docs = list(documents or [])
        if not docs:
            return 0

        texts = [d.page_content for d in docs]
        vectors = self.embeddings.embed_documents(texts)

        grouped: Dict[str, List[Tuple[Document, List[float]]]] = {}
        for doc, vec in zip(docs, vectors):
            meta = dict(getattr(doc, "metadata", {}) or {})
            src = str(meta.get("source") or filename or "uploaded_document")
            name = filename or Path(src.replace("\\", "/")).name or "uploaded_document"
            grouped.setdefault(name, []).append((doc, vec))

        dialect_name = get_runtime_engine().dialect.name

        def _write():
            session_factory = get_session_factory()
            with session_factory() as db:
                for doc_name, items in grouped.items():
                    existing = (
                        db.query(RagDocument)
                        .filter(RagDocument.owner_id == self.user_id, RagDocument.filename == doc_name)
                        .all()
                    )
                    for old in existing:
                        db.delete(old)
                    if existing:
                        db.flush()

                    rag_doc = RagDocument(
                        owner_id=self.user_id,
                        filename=doc_name,
                        storage_key=storage_key,
                        content_type=content_type,
                    )
                    db.add(rag_doc)
                    db.flush()

                    for idx, (doc, vec) in enumerate(items):
                        meta = dict(getattr(doc, "metadata", {}) or {})
                        if idx == 0 and file_size_bytes is not None:
                            meta.setdefault("file_size_bytes", int(file_size_bytes))
                        db.add(
                            RagChunk(
                                document_id=rag_doc.id,
                                content=doc.page_content,
                                chunk_metadata=meta,
                                embedding=_serialize_embedding(vec, dialect_name),
                            )
                        )
                db.commit()
            return len(docs)

        return execute_with_cold_start_retry(_write)

    def _similarity_search_with_vectors(
        self,
        embedding: Sequence[float],
        k: int = 4,
        filter: Optional[dict] = None,
    ) -> List[Tuple[Document, np.ndarray]]:
        query_vec = _normalize_query_vector(embedding)
        limit_k = max(1, int(k))
        dialect_name = get_runtime_engine().dialect.name

        if dialect_name == "postgresql":
            def _pg_search():
                session_factory = get_session_factory()
                with session_factory() as db:
                    stmt = (
                        select(RagChunk.content, RagChunk.chunk_metadata, RagChunk.embedding)
                        .join(RagDocument, RagChunk.document_id == RagDocument.id)
                        .where(RagDocument.owner_id == self.user_id)
                    )
                    stmt = _apply_sql_metadata_filters(stmt, filter)
                    stmt = stmt.order_by(RagChunk.embedding.cosine_distance(query_vec)).limit(limit_k)
                    rows = db.execute(stmt).all()
                    out = []
                    for content, meta, raw_vec in rows:
                        vec = np.array(_parse_embedding(raw_vec), dtype="float32")
                        norm = float(np.linalg.norm(vec))
                        if norm > 0.0:
                            vec = vec / norm
                        out.append((Document(page_content=content, metadata=dict(meta or {})), vec))
                    return out

            return execute_with_cold_start_retry(_pg_search)

        # SQLite fallback for tests: compute cosine similarity in NumPy.
        def _sqlite_search():
            session_factory = get_session_factory()
            with session_factory() as db:
                rows = db.execute(
                    select(RagChunk.content, RagChunk.chunk_metadata, RagChunk.embedding)
                    .join(RagDocument, RagChunk.document_id == RagDocument.id)
                    .where(RagDocument.owner_id == self.user_id)
                ).all()
                qv = np.array(query_vec, dtype="float32")
                scored = []
                for content, meta, raw_vec in rows:
                    meta_dict = dict(meta or {})
                    if not _matches_filter(meta_dict, filter):
                        continue
                    vec = np.array(_parse_embedding(raw_vec), dtype="float32")
                    norm = float(np.linalg.norm(vec))
                    if norm > 0.0:
                        vec = vec / norm
                    sim = float(vec @ qv) if len(vec) == len(qv) else 0.0
                    scored.append((sim, Document(page_content=content, metadata=meta_dict), vec))
                scored.sort(key=lambda item: item[0], reverse=True)
                return [(doc, vec) for _, doc, vec in scored[:limit_k]]

        return execute_with_cold_start_retry(_sqlite_search)

    def similarity_search_by_vector(
        self,
        embedding: Sequence[float],
        k: int = 4,
        filter: Optional[dict] = None,
    ) -> List[Document]:
        return [doc for doc, _ in self._similarity_search_with_vectors(embedding, k=k, filter=filter)]


def count_pg_chunks(user_id: str) -> int:
    if not user_id:
        return 0

    def _count():
        session_factory = get_session_factory()
        with session_factory() as db:
            val = db.execute(
                select(func.count(RagChunk.id))
                .join(RagDocument, RagChunk.document_id == RagDocument.id)
                .where(RagDocument.owner_id == str(user_id))
            ).scalar()
            return int(val or 0)

    return execute_with_cold_start_retry(_count)


def list_pg_documents(user_id: str) -> List[dict]:
    if not user_id:
        return []

    def _list():
        session_factory = get_session_factory()
        with session_factory() as db:
            doc_rows = db.execute(
                select(RagDocument.id, RagDocument.filename, RagDocument.content_type, RagDocument.created_at)
                .where(RagDocument.owner_id == str(user_id))
                .order_by(RagDocument.filename.asc())
            ).all()
            if not doc_rows:
                return []

            chunk_rows = db.execute(
                select(RagChunk.document_id, RagChunk.chunk_metadata)
                .join(RagDocument, RagChunk.document_id == RagDocument.id)
                .where(RagDocument.owner_id == str(user_id))
            ).all()

            counts: Dict[str, int] = {}
            sizes: Dict[str, int] = {}
            for doc_id, meta in chunk_rows:
                counts[doc_id] = counts.get(doc_id, 0) + 1
                if isinstance(meta, dict) and meta.get("file_size_bytes") is not None and doc_id not in sizes:
                    try:
                        sizes[doc_id] = int(meta["file_size_bytes"])
                    except (TypeError, ValueError):
                        pass

            items = []
            for doc_id, filename, _ctype, _created in doc_rows:
                ext = Path(filename).suffix.lower().lstrip(".")
                chunk_count = counts.get(doc_id, 0)
                size_bytes = sizes.get(doc_id)
                if size_bytes is not None:
                    size_kb = round(size_bytes / 1024, 1)
                    meta_str = f"{size_kb} KB"
                else:
                    meta_str = f"{chunk_count} chunks"
                items.append({
                    "name": filename,
                    "type": ext,
                    "description": f"Indexed repository file ({chunk_count} chunks)",
                    "meta": meta_str,
                })
            return items

    return execute_with_cold_start_retry(_list)


def get_pg_workspace_bytes(user_id: str) -> int:
    if not user_id:
        return 0

    def _bytes():
        session_factory = get_session_factory()
        with session_factory() as db:
            rows = db.execute(
                select(RagChunk.document_id, RagChunk.chunk_metadata)
                .join(RagDocument, RagChunk.document_id == RagDocument.id)
                .where(RagDocument.owner_id == str(user_id))
            ).all()
            seen_docs: Dict[str, int] = {}
            for doc_id, meta in rows:
                if doc_id not in seen_docs and isinstance(meta, dict) and meta.get("file_size_bytes") is not None:
                    try:
                        seen_docs[doc_id] = int(meta["file_size_bytes"])
                    except (TypeError, ValueError):
                        pass
            return sum(seen_docs.values())

    return execute_with_cold_start_retry(_bytes)


def delete_pg_document(user_id: str, filename: str) -> int:
    if not user_id or not filename:
        return 0

    def _delete():
        session_factory = get_session_factory()
        with session_factory() as db:
            docs = (
                db.query(RagDocument)
                .filter(RagDocument.owner_id == str(user_id), RagDocument.filename == filename)
                .all()
            )
            if not docs:
                return 0
            doc_ids = [d.id for d in docs]
            chunk_count = int(
                db.execute(
                    select(func.count(RagChunk.id)).where(RagChunk.document_id.in_(doc_ids))
                ).scalar()
                or 0
            )
            db.query(RagChunk).filter(RagChunk.document_id.in_(doc_ids)).delete(synchronize_session=False)
            for doc in docs:
                db.delete(doc)
            db.commit()
            return chunk_count

    return execute_with_cold_start_retry(_delete)


def delete_all_pg_user_documents(user_id: str) -> int:
    if not user_id:
        return 0

    def _delete_all():
        session_factory = get_session_factory()
        with session_factory() as db:
            docs = db.query(RagDocument).filter(RagDocument.owner_id == str(user_id)).all()
            if not docs:
                return 0
            doc_ids = [d.id for d in docs]
            deleted = db.query(RagChunk).filter(RagChunk.document_id.in_(doc_ids)).delete(synchronize_session=False)
            for doc in docs:
                db.delete(doc)
            db.commit()
            return int(deleted or 0)

    return execute_with_cold_start_retry(_delete_all)
