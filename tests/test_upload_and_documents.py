import io
import pytest
from fastapi.testclient import TestClient

from server import app


@pytest.fixture
def client(monkeypatch):
    # These tests exercise file validation, not auth: ingestion now requires a signed-in user
    # (see tests/test_audit_security_fixes.py), so opt in to the anonymous demo mode here.
    monkeypatch.setenv("ALLOW_ANONYMOUS_INGEST", "1")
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


def test_delete_document_not_found(client):
    response = client.delete("/api/documents/non_existent_file_987654.pdf")
    assert response.status_code == 404
    data = response.json()
    msg = data.get("error", {}).get("message") or data.get("detail", "")
    assert "not found" in msg.lower()


def test_delete_document_success(client, tmp_path):
    from pathlib import Path
    sources_dir = Path("sources")
    sources_dir.mkdir(exist_ok=True)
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

