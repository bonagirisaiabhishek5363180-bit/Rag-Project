import io
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from server import app


class FakeCollection:
    def count(self):
        return 0

    def get(self, include=None):
        return {"ids": [], "documents": [], "metadatas": []}


class FakeStore:
    def __init__(self):
        self._collection = FakeCollection()

    def as_retriever(self, **kwargs):
        return object()


@pytest.fixture
def client(monkeypatch, tmp_path):
    import retrieval.vector_search as vector_search
    import server

    user = SimpleNamespace(id="test-profile")
    monkeypatch.setenv("CHROMA_DIR", str(tmp_path / "chroma"))
    monkeypatch.setattr(
        server,
        "profile_sources_dir",
        lambda user_id: tmp_path / "sources" / vector_search.profile_storage_key(user_id),
    )
    monkeypatch.setattr(vector_search, "_stores", {})
    monkeypatch.setattr(vector_search, "_create", lambda path: (FakeStore(), object()))
    monkeypatch.delitem(vector_search.__dict__, "vector_db", raising=False)
    monkeypatch.delitem(vector_search.__dict__, "retriever", raising=False)
    monkeypatch.setitem(server.app.dependency_overrides, server.get_current_user, lambda: user)
    monkeypatch.setitem(server.app.dependency_overrides, server.require_ingest_user, lambda: user)
    return TestClient(app)


def test_get_documents_endpoint(client):
    response = client.get("/api/documents")
    assert response.status_code == 200
    data = response.json()
    assert "documents" in data
    assert "total_chunks" in data
    assert isinstance(data["documents"], list)
    assert isinstance(data["total_chunks"], int)


def test_upload_rejects_empty_file(client):
    response = client.post(
        "/api/upload",
        files={"file": ("empty.txt", io.BytesIO(b""), "text/plain")},
    )
    assert response.status_code == 400
    data = response.json()
    msg = data.get("error", {}).get("message") or data.get("detail", "")
    assert "empty" in msg.lower()


def test_upload_rejects_unsupported_extension(client):
    response = client.post(
        "/api/upload",
        files={"file": ("malicious.exe", io.BytesIO(b"MZ123"), "application/octet-stream")},
    )
    assert response.status_code == 415
    data = response.json()
    msg = data.get("error", {}).get("message") or data.get("detail", "")
    assert "unsupported file type" in msg.lower()
    assert "don't support" in msg.lower()


def test_delete_document_not_found(client):
    response = client.delete("/api/documents/non_existent_file_987654.pdf")
    assert response.status_code == 404
    data = response.json()
    msg = data.get("error", {}).get("message") or data.get("detail", "")
    assert "not found" in msg.lower()


def test_delete_document_success(client, tmp_path):
    import server

    sources_dir = server.profile_sources_dir("test-profile")
    sources_dir.mkdir(parents=True, exist_ok=True)
    test_file = sources_dir / "temp_unit_test_doc.txt"
    test_file.write_text("DocSage deletion test content")

    try:
        response = client.delete("/api/documents/temp_unit_test_doc.txt")
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["filename"] == "temp_unit_test_doc.txt"
        assert "deleted_chunks" in data
        assert "total_chunks" in data
        assert not test_file.exists()
    finally:
        if test_file.exists():
            test_file.unlink()

