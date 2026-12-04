from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
import threading

from fastapi.testclient import TestClient
from langchain_core.documents import Document

import retrieval.vector_search as vector_search
import server


class FakeCollection:
    def __init__(self):
        self.records = {}

    def count(self):
        return len(self.records)

    def get(self, include=None):
        ids = list(self.records)
        return {
            "ids": ids,
            "documents": [self.records[item][0] for item in ids],
            "metadatas": [self.records[item][1] for item in ids],
        }

    def delete(self, ids):
        for item in ids:
            self.records.pop(item, None)


class FakeEmbeddings:
    def embed_documents(self, texts):
        return [[1.0, 0.0] for _ in texts]


class FakeStore:
    def __init__(self, path):
        self.path = Path(path)
        self._collection = FakeCollection()
        self.embeddings = FakeEmbeddings()

    def as_retriever(self, **kwargs):
        return object()

    def get(self, include=None):
        return self._collection.get(include=include)

    def add_documents(self, documents):
        for document in documents:
            doc_id = f"chunk-{len(self._collection.records)}"
            self._collection.records[doc_id] = (
                document.page_content,
                document.metadata,
            )


def install_fake_stores(monkeypatch, tmp_path):
    stores = {}

    def create_store(path):
        store = FakeStore(path)
        stores[str(path)] = store
        return store, object()

    monkeypatch.setenv("CHROMA_DIR", str(tmp_path / "chroma"))
    monkeypatch.setattr(vector_search, "_stores", {})
    monkeypatch.setattr(vector_search, "_create", create_store)
    monkeypatch.delitem(vector_search.__dict__, "vector_db", raising=False)
    monkeypatch.delitem(vector_search.__dict__, "retriever", raising=False)
    return stores


def test_profiles_get_distinct_persistent_store_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("CHROMA_DIR", str(tmp_path / "chroma"))

    path_a = vector_search.profile_store_path("user-a")
    path_b = vector_search.profile_store_path("user-b")

    assert path_a != path_b
    assert path_a.parent == path_b.parent
    assert "user-a" not in str(path_a)
    assert "user-b" not in str(path_b)


def test_anonymous_users_cannot_access_profile_data_even_with_legacy_bypass(monkeypatch):
    import io

    monkeypatch.setenv("ALLOW_ANONYMOUS_INGEST", "1")
    monkeypatch.delitem(server.app.dependency_overrides, server.get_current_user, raising=False)
    client = TestClient(server.app)

    assert client.post("/api/query", json={"query": "hello"}).status_code == 401
    assert client.get("/api/documents").status_code == 401
    assert client.post(
        "/api/upload",
        files={"file": ("anonymous.txt", io.BytesIO(b"private"), "text/plain")},
    ).status_code == 401
    assert client.delete("/api/documents/private.txt").status_code == 401


def test_profile_store_contexts_remain_isolated_between_threads(tmp_path, monkeypatch):
    install_fake_stores(monkeypatch, tmp_path)
    barrier = threading.Barrier(2)

    def active_store(user_id):
        with vector_search.use_profile_store(user_id) as store:
            barrier.wait(timeout=5)
            return store, vector_search.vector_db, vector_search.current_store_key()

    with ThreadPoolExecutor(max_workers=2) as pool:
        profile_a, profile_b = pool.map(active_store, ("user-a", "user-b"))

    assert profile_a[0] is profile_a[1]
    assert profile_b[0] is profile_b[1]
    assert profile_a[0] is not profile_b[0]
    assert profile_a[2] != profile_b[2]


def test_query_uses_the_authenticated_profiles_vector_store(tmp_path, monkeypatch):
    install_fake_stores(monkeypatch, tmp_path)
    captured = {}

    def fake_rag(query, sources=None, history=None):
        captured["store_key"] = vector_search.current_store_key()
        return {"question": query}

    monkeypatch.setattr(server, "get_rag_runner", lambda: fake_rag)
    user = SimpleNamespace(id="profile-owner")

    result = server.handle_query(
        server.QueryRequest(query="find my notes"),
        user,
    )

    assert result == {"question": "find my notes"}
    assert captured["store_key"] == str(vector_search.profile_store_path(user.id))


def test_upload_and_document_list_are_profile_scoped(tmp_path, monkeypatch):
    stores = install_fake_stores(monkeypatch, tmp_path)
    active_user = {"id": "profile-a"}
    monkeypatch.setattr(
        server,
        "profile_sources_dir",
        lambda user_id: tmp_path / "sources" / vector_search.profile_storage_key(user_id),
    )
    monkeypatch.setenv("STRUCTURE_AWARE", "0")
    monkeypatch.setitem(
        server.app.dependency_overrides,
        server.get_current_user,
        lambda: SimpleNamespace(id=active_user["id"]),
    )
    monkeypatch.setattr(
        "doc_loader.load_document",
        lambda path: [
            Document(
                page_content="Private profile document text",
                metadata={"source": path},
            )
        ],
    )
    monkeypatch.setattr("backend.services.storage_service.upload_object", lambda *args: None)
    client = TestClient(server.app)

    upload = client.post(
        "/api/upload",
        files={"file": ("private.txt", b"Private profile document text", "text/plain")},
    )

    assert upload.status_code == 200
    active_user["id"] = "profile-b"
    other_profile = client.get("/api/documents").json()
    assert other_profile["documents"] == []
    assert other_profile["total_chunks"] == 0

    active_user["id"] = "profile-a"
    owner_profile = client.get("/api/documents").json()
    assert [doc["name"] for doc in owner_profile["documents"]] == ["private.txt"]
    assert owner_profile["total_chunks"] == 1
    assert stores[str(vector_search.profile_store_path("profile-b"))]._collection.count() == 0


def test_deleting_same_named_document_only_changes_its_owners_store(tmp_path, monkeypatch):
    stores = install_fake_stores(monkeypatch, tmp_path)
    monkeypatch.setattr(
        server,
        "profile_sources_dir",
        lambda user_id: tmp_path / "sources" / vector_search.profile_storage_key(user_id),
    )
    user_a = SimpleNamespace(id="profile-a")
    user_b = SimpleNamespace(id="profile-b")
    file_a = server.profile_sources_dir(user_a.id) / "report.pdf"
    file_b = server.profile_sources_dir(user_b.id) / "report.pdf"
    file_a.parent.mkdir(parents=True)
    file_b.parent.mkdir(parents=True)
    file_a.write_text("A's document")
    file_b.write_text("B's document")

    with vector_search.use_profile_store(user_a.id) as store_a:
        store_a._collection.records["chunk-a"] = ("A text", {"source": str(file_a)})
    with vector_search.use_profile_store(user_b.id) as store_b:
        store_b._collection.records["chunk-b"] = ("B text", {"source": str(file_b)})

    deleted_keys = []
    monkeypatch.setattr(
        "backend.services.storage_service.delete_object",
        lambda key: deleted_keys.append(key),
    )
    monkeypatch.setitem(
        server.app.dependency_overrides,
        server.get_current_user,
        lambda: user_a,
    )
    client = TestClient(server.app)

    response = client.delete("/api/documents/report.pdf")

    assert response.status_code == 200
    assert not file_a.exists()
    assert file_b.exists()
    assert stores[str(vector_search.profile_store_path(user_a.id))]._collection.count() == 0
    assert stores[str(vector_search.profile_store_path(user_b.id))]._collection.count() == 1
    assert deleted_keys == [
        f"documents/{vector_search.profile_storage_key(user_a.id)}/report.pdf"
    ]


def test_documents_and_empty_query_do_not_load_models_when_store_is_empty(tmp_path, monkeypatch):
    monkeypatch.setenv("CHROMA_DIR", str(tmp_path / "chroma"))
    monkeypatch.setattr(
        server,
        "profile_sources_dir",
        lambda user_id: tmp_path / "sources" / vector_search.profile_storage_key(user_id),
    )
    monkeypatch.setattr(
        vector_search,
        "_embedding_function",
        lambda: (_ for _ in ()).throw(AssertionError("Embeddings model must not load on empty store!")),
    )
    monkeypatch.setitem(
        server.app.dependency_overrides,
        server.get_current_user,
        lambda: SimpleNamespace(id="empty-user"),
    )
    client = TestClient(server.app)

    docs_res = client.get("/api/documents")
    assert docs_res.status_code == 200
    assert docs_res.json() == {"documents": [], "total_chunks": 0}

    query_res = client.post("/api/query", json={"query": "summarize"})
    assert query_res.status_code == 400
    assert "upload" in query_res.json()["error"]["message"].lower()


def test_rerank_empty_docs_skips_loading_cross_encoder(monkeypatch):
    import rag_pipe_line as rp

    monkeypatch.setattr(
        rp,
        "get_reranker_instance",
        lambda: (_ for _ in ()).throw(AssertionError("CrossEncoder must not load for empty candidate list!")),
    )
    assert rp.rerank_documents_with_raw("anything", []) == []
