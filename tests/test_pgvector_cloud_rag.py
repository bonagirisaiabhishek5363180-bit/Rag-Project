"""Integration and isolation tests for the Render Free-tier pgvector + cloud embeddings RAG stack."""
from __future__ import annotations

import hashlib
import io
import math
import sys
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import retrieval.vector_search as vector_search
from backend.core.db import get_runtime_engine
from backend.models.base import Base
from backend.models.rag import RagChunk, RagDocument
from backend.models.user import User
from retrieval.embeddings import GeminiEmbeddings
from retrieval.pgvector_store import PgVectorProfileStore, delete_pg_document, list_pg_documents
from retrieval.reranker import Reranker


def _deterministic_vec(text: str, dims: int = 384) -> list[float]:
    low = (text or "").lower()
    vec = [0.0] * dims
    # Map key domain concepts to orthogonal leading coordinates plus hashed token spread.
    if any(w in low for w in ("green", "building", "ecbc", "leed", "energy")):
        vec[0] += 3.0
    if any(w in low for w in ("stair", "retrieval", "hybrid", "bm25", "docsage")):
        vec[1] += 3.0
    if any(w in low for w in ("operating", "wearable", "os", "screen")):
        vec[2] += 3.0
    for token in low.split():
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        idx = 8 + (int.from_bytes(digest[:2], "big") % (dims - 8))
        vec[idx] += 0.5
    norm = math.sqrt(sum(x * x for x in vec))
    return [x / norm for x in vec] if norm > 0 else [1.0] + [0.0] * (dims - 1)


class FakeCloudEmbeddings:
    def embed_documents(self, texts):
        return [_deterministic_vec(t) for t in texts]

    def embed_query(self, text):
        return _deterministic_vec(text)


@pytest.fixture
def pgvector_env(monkeypatch, tmp_path):
    engine = get_runtime_engine()
    Base.metadata.create_all(bind=engine)

    from backend.core.db import get_session_factory

    SessionLocal = get_session_factory()
    with SessionLocal() as db:
        db.query(RagChunk).delete()
        db.query(RagDocument).delete()
        for uid, email in (("pg-user-a", "pga@example.com"), ("pg-user-b", "pgb@example.com")):
            if not db.get(User, uid):
                db.add(User(id=uid, email=email, hashed_password="x", email_verified=True))
        db.commit()

    monkeypatch.setenv("RAG_VECTOR_STORE", "pgvector")
    monkeypatch.setenv("RERANK_MODE", "lite")
    monkeypatch.setenv("CHROMA_DIR", str(tmp_path / "chroma"))
    monkeypatch.setattr(vector_search, "_stores", {})
    monkeypatch.setattr("retrieval.embeddings._DEFAULT_EMBEDDINGS", FakeCloudEmbeddings())

    import server

    monkeypatch.setattr(
        server,
        "profile_sources_dir",
        lambda user_id: tmp_path / "sources" / vector_search.profile_storage_key(user_id),
    )
    yield server, SessionLocal

    with SessionLocal() as db:
        db.query(RagChunk).delete()
        db.query(RagDocument).delete()
        db.commit()


def test_pgvector_upload_list_query_isolation_and_delete(pgvector_env, monkeypatch):
    server, SessionLocal = pgvector_env
    active_user = {"id": "pg-user-a"}
    user_obj = lambda: SimpleNamespace(id=active_user["id"])

    monkeypatch.setitem(server.app.dependency_overrides, server.get_current_user, user_obj)
    monkeypatch.setitem(server.app.dependency_overrides, server.require_ingest_user, user_obj)
    monkeypatch.setattr("rag_pipe_line.generate_answer_traced", lambda p: ("DocSage uses STAIR hybrid retrieval [1].", "fake-gemini", [{"provider": "gemini", "ok": True}]))
    monkeypatch.setenv("VERIFY_LLM", "0")

    client = TestClient(server.app)

    # User A uploads a text document -> stored in SQL rag_documents/rag_chunks, temp file cleaned up.
    res = client.post(
        "/api/upload",
        files={
            "file": (
                "architecture.txt",
                b"# DocSage\nDocSage uses STAIR structure-aware hybrid retrieval combining vector search and BM25.",
                "text/plain",
            )
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["name"] == "architecture.txt"
    assert body["chunks"] >= 1
    assert body["total_chunks"] == body["chunks"]

    temp_file = server.profile_sources_dir("pg-user-a") / "architecture.txt"
    assert not temp_file.exists(), "Temp uploaded file must be removed after pgvector ingestion"

    # Re-uploading same filename replaces chunks instead of accumulating duplicates.
    res_reupload = client.post(
        "/api/upload",
        files={
            "file": (
                "architecture.txt",
                b"# DocSage\nDocSage uses STAIR structure-aware hybrid retrieval combining vector search and BM25.",
                "text/plain",
            )
        },
    )
    assert res_reupload.status_code == 200
    assert res_reupload.json()["total_chunks"] == body["chunks"]

    # User A sees document & can query using PgVectorProfileStore + Lite Reranker.
    docs_a = client.get("/api/documents").json()
    assert [d["name"] for d in docs_a["documents"]] == ["architecture.txt"]
    assert docs_a["total_chunks"] == body["chunks"]

    q_res = client.post("/api/query", json={"query": "What retrieval does DocSage use?"})
    assert q_res.status_code == 200
    assert "STAIR hybrid retrieval" in q_res.json()["answer"]

    # User B stays completely isolated.
    active_user["id"] = "pg-user-b"
    docs_b = client.get("/api/documents").json()
    assert docs_b == {"documents": [], "total_chunks": 0}
    q_b = client.post("/api/query", json={"query": "What retrieval does DocSage use?"})
    assert q_b.status_code == 400

    # User A deletes document -> removed from DB & STAIR index.
    active_user["id"] = "pg-user-a"
    del_res = client.delete("/api/documents/architecture.txt")
    assert del_res.status_code == 200
    assert del_res.json()["deleted_chunks"] == body["chunks"]
    assert del_res.json()["total_chunks"] == 0
    assert list_pg_documents("pg-user-a") == []


def test_lite_reranker_works_without_cross_encoder_or_torch():
    reranker = Reranker(mode="lite")
    assert reranker.model is None

    from langchain_core.documents import Document

    relevant = Document(
        page_content="[guide | STAIR]\nSTAIR retrieval combines section search, vector search, and BM25.",
        metadata={"section_path": "STAIR"},
    )
    irrelevant = Document(
        page_content="[notes | Lunch]\nToday's cafeteria menu has pasta and salad.",
        metadata={"section_path": "Lunch"},
    )
    boilerplate = Document(
        page_content="[terms | Cancellation]\nRefund policy and cancellation terms apply to tickets.",
        metadata={"section_path": "Cancellation", "is_boilerplate": True},
    )
    scored = reranker.rerank_scored_with_raw("How does STAIR retrieval work?", [irrelevant, boilerplate, relevant])
    assert scored[0][0] is relevant
    assert scored[0][2] > scored[1][2]
    # Boilerplate penalty applies even in lite mode when query does not ask about terms/refunds.
    bp_entry = [entry for entry in scored if entry[0] is boilerplate][0]
    assert bp_entry[1] == pytest.approx(bp_entry[2] - 3.0)


def test_gemini_embeddings_failover_and_normalization(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "bad-key")
    monkeypatch.setenv("GEMINI_API_KEY_2", "good-key")

    calls = []

    class _FakeResp:
        def __init__(self, vals):
            self.embeddings = [SimpleNamespace(values=v) for v in vals]

    class _FakeClient:
        def __init__(self, api_key, **kw):
            self.api_key = api_key
            self.models = SimpleNamespace(embed_content=self._embed)

        def _embed(self, model, contents, config):
            calls.append((self.api_key, config.task_type, len(contents)))
            if self.api_key == "bad-key":
                raise RuntimeError("401 unauthorized")
            return _FakeResp([[3.0, 4.0] + [0.0] * 382 for _ in contents])

    import google.genai as genai_pkg

    monkeypatch.setattr(genai_pkg, "Client", _FakeClient)

    emb = GeminiEmbeddings()
    vec = emb.embed_query("test query")
    assert len(vec) == 384
    assert vec[0] == pytest.approx(0.6)
    assert vec[1] == pytest.approx(0.8)
    assert calls[0][0] == "bad-key"
    assert calls[1][0] == "good-key"
    # Second identical query uses in-memory cache (no new API call).
    vec2 = emb.embed_query("test query")
    assert vec2 == vec
    assert len(calls) == 2


def test_doc_loader_and_cloud_rag_modules_work_without_importing_torch():
    import subprocess
    import textwrap

    script = textwrap.dedent("""
        import os, sys, tempfile
        os.environ['APP_ENV'] = 'production'
        os.environ['RAG_VECTOR_STORE'] = 'pgvector'
        os.environ['RERANK_MODE'] = 'lite'
        import server, doc_loader, retrieval.embeddings, retrieval.pgvector_store, retrieval.reranker, retrieval.structure
        retrieval.reranker.Reranker(mode='lite')
        with tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False) as tf:
            tf.write('Hello Render Free Tier')
            p = tf.name
        try:
            docs = doc_loader.load_document(p)
            chunks = retrieval.structure.structure_split(docs, chunk_size=800, chunk_overlap=150)
            assert len(chunks) == 1
        finally:
            os.unlink(p)
        bad = [m for m in ('torch', 'sentence_transformers', 'langchain_huggingface', 'chromadb', 'langchain_chroma', 'langchain_text_splitters', 'langchain_community', 'ragas') if m in sys.modules]
        assert not bad, f'Unexpected heavy imports: {bad}'
    """)
    proc = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_onnx_embeddings_and_cross_encoder_work_without_torch():
    import subprocess
    import textwrap

    script = textwrap.dedent("""
        import math, sys
        from retrieval.embeddings import OnnxMiniLMEmbeddings
        from retrieval.reranker import Reranker
        from langchain_core.documents import Document

        emb = OnnxMiniLMEmbeddings()
        vecs = emb.embed_documents(["DocSage uses STAIR hybrid retrieval.", "Pizza crust recipe"])
        assert len(vecs) == 2 and len(vecs[0]) == 384
        assert abs(math.sqrt(sum(x * x for x in vecs[0])) - 1.0) < 1e-4

        rer = Reranker(mode='onnx')
        rel = Document(page_content='DocSage uses STAIR retrieval and CrossEncoder reranking.', metadata={})
        irr = Document(page_content='Boil pasta for ten minutes.', metadata={})
        scored = rer.rerank_scored_with_raw('What retrieval does DocSage use?', [irr, rel])
        assert scored[0][0] is rel
        assert scored[0][2] > 0.0 and scored[1][2] < -10.0

        bad = [m for m in ('torch', 'sentence_transformers', 'transformers') if m in sys.modules]
        assert not bad, f'Unexpected PyTorch/transformers imports: {bad}'
    """)
    proc = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
