import io
import pytest
from fastapi.testclient import TestClient

from server import app


@pytest.fixture
def client():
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
