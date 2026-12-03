import json
from types import SimpleNamespace

import pytest

from backend.models import EmailVerificationCode, PasswordResetToken, Profile, Session, User
from backend.models.rag import RagChunk, RagDocument
from backend.services import profile_data_service
from backend.services import storage_service
from backend.services.storage_service import _MOCK_STORAGE, StorageDeletionError
import retrieval.vector_search as vector_search
from retrieval.vector_search import profile_storage_key, profile_store_path


def test_account_deletion_requires_exact_confirmation(client, test_db):
    client.post(
        "/api/auth/signup",
        json={"email": "delete-confirm@example.com", "password": "SecurePassword123!"},
    )
    user = test_db.query(User).filter_by(email="delete-confirm@example.com").one()

    response = client.request("DELETE", "/api/profile", json={"confirmation": "delete"})

    assert response.status_code == 400
    assert test_db.query(User).filter_by(id=user.id).one()


def test_storage_prefix_deletion_removes_only_matching_objects(monkeypatch):
    class FakePaginator:
        def paginate(self, **kwargs):
            assert kwargs == {"Bucket": "user-files", "Prefix": "documents/profile-a/"}
            yield {
                "Contents": [
                    {"Key": "documents/profile-a/one.pdf"},
                    {"Key": "documents/profile-a/two.pdf"},
                ]
            }

    class FakeS3Client:
        def __init__(self):
            self.deleted = []

        def get_paginator(self, operation):
            assert operation == "list_objects_v2"
            return FakePaginator()

        def delete_objects(self, **kwargs):
            self.deleted.append(kwargs)
            return {"Deleted": kwargs["Delete"]["Objects"]}

    fake_client = FakeS3Client()
    monkeypatch.setattr(storage_service, "get_s3_client", lambda: fake_client)
    monkeypatch.setattr(
        storage_service,
        "get_settings",
        lambda: SimpleNamespace(STORAGE_BUCKET="user-files"),
    )

    storage_service.delete_objects_by_prefix("documents/profile-a/")

    assert fake_client.deleted == [
        {
            "Bucket": "user-files",
            "Delete": {
                "Objects": [
                    {"Key": "documents/profile-a/one.pdf"},
                    {"Key": "documents/profile-a/two.pdf"},
                ],
                "Quiet": True,
            },
        }
    ]


def test_storage_prefix_deletion_surfaces_incomplete_s3_deletion(monkeypatch):
    class FakePaginator:
        def paginate(self, **kwargs):
            yield {"Contents": [{"Key": "documents/profile-a/private.pdf"}]}

    class FakeS3Client:
        def get_paginator(self, operation):
            return FakePaginator()

        def delete_objects(self, **kwargs):
            return {"Errors": [{"Key": "documents/profile-a/private.pdf"}]}

    monkeypatch.setattr(storage_service, "get_s3_client", FakeS3Client)
    monkeypatch.setattr(
        storage_service,
        "get_settings",
        lambda: SimpleNamespace(STORAGE_BUCKET="user-files"),
    )

    with pytest.raises(StorageDeletionError):
        storage_service.delete_objects_by_prefix("documents/profile-a/")


def test_profile_vector_store_deletion_closes_and_removes_its_store(monkeypatch, tmp_path):
    monkeypatch.setenv("CHROMA_DIR", str(tmp_path / "chroma"))
    user_id = "vector-delete-user"
    path = profile_store_path(user_id)
    path.mkdir(parents=True)
    (path / "index.bin").write_bytes(b"vectors")
    closed = []
    cached_store = SimpleNamespace(
        _client=SimpleNamespace(_system=SimpleNamespace(stop=lambda: closed.append(True)))
    )
    monkeypatch.setitem(vector_search._stores, str(path), (cached_store, None))

    vector_search.delete_profile_store(user_id)

    assert closed == [True]
    assert str(path) not in vector_search._stores
    assert not path.exists()


def test_account_deletion_removes_owned_data_and_keeps_other_profiles(
    client, test_db, monkeypatch, tmp_path
):
    client.post(
        "/api/auth/signup",
        json={"email": "delete-data@example.com", "password": "SecurePassword123!"},
    )
    user = test_db.query(User).filter_by(email="delete-data@example.com").one()
    user_id = user.id

    document = RagDocument(
        owner_id=user_id,
        filename="private.pdf",
        storage_key=f"documents/{profile_storage_key(user_id)}/private.pdf",
    )
    test_db.add(document)
    test_db.flush()
    document_id = document.id
    test_db.add(
        RagChunk(
            document_id=document.id,
            content="private document content",
            chunk_metadata={},
            embedding=json.dumps([0.0] * 384),
        )
    )
    test_db.add(
        EmailVerificationCode(
            user_id=user_id,
            code_hash="a" * 64,
            expires_at=user.created_at,
        )
    )
    test_db.add(
        PasswordResetToken(
            user_id=user_id,
            token_hash="delete-test-token",
            expires_at=user.created_at,
        )
    )
    test_db.commit()

    owner_key = profile_storage_key(user_id)
    _MOCK_STORAGE[f"documents/{owner_key}/private.pdf"] = (b"document", "application/pdf")
    _MOCK_STORAGE[f"avatars/{user_id}/avatar.webp"] = (b"avatar", "image/webp")
    _MOCK_STORAGE["documents/another-profile/keep.pdf"] = (b"keep", "application/pdf")

    sources_root = tmp_path / "sources" / "profiles"
    monkeypatch.setattr(profile_data_service, "PROFILE_SOURCES_ROOT", sources_root)
    sources_path = profile_data_service.profile_sources_dir(user_id)
    sources_path.mkdir(parents=True)
    (sources_path / "private.pdf").write_bytes(b"private")

    monkeypatch.setenv("CHROMA_DIR", str(tmp_path / "chroma"))
    vector_path = profile_store_path(user_id)
    vector_path.mkdir(parents=True)
    (vector_path / "index.bin").write_bytes(b"vectors")

    response = client.request("DELETE", "/api/profile", json={"confirmation": "DELETE"})

    assert response.status_code == 200
    assert test_db.query(User).filter_by(id=user_id).count() == 0
    assert test_db.query(Profile).filter_by(user_id=user_id).count() == 0
    assert test_db.query(Session).filter_by(user_id=user_id).count() == 0
    assert test_db.query(PasswordResetToken).filter_by(user_id=user_id).count() == 0
    assert test_db.query(EmailVerificationCode).filter_by(user_id=user_id).count() == 0
    assert test_db.query(RagDocument).filter_by(owner_id=user_id).count() == 0
    assert test_db.query(RagChunk).filter_by(document_id=document_id).count() == 0
    assert not sources_path.exists()
    assert not vector_path.exists()
    assert f"documents/{owner_key}/private.pdf" not in _MOCK_STORAGE
    assert f"avatars/{user_id}/avatar.webp" not in _MOCK_STORAGE
    assert "documents/another-profile/keep.pdf" in _MOCK_STORAGE
    assert "docsage_session" not in client.cookies


def test_profile_sources_dir_respects_sources_dir_env_var(tmp_path, monkeypatch):
    from backend.services import profile_data_service

    monkeypatch.setattr(
        profile_data_service,
        "PROFILE_SOURCES_ROOT",
        profile_data_service.DEFAULT_PROFILE_SOURCES_ROOT,
    )
    monkeypatch.setenv("SOURCES_DIR", str(tmp_path / "persisted_sources"))

    profile_dir = profile_data_service.profile_sources_dir("user-42")
    assert profile_dir.parent == (tmp_path / "persisted_sources").resolve() / "profiles"
    profile_dir.mkdir(parents=True)
    (profile_dir / "doc.pdf").write_bytes(b"pdf")

    profile_data_service._remove_profile_sources("user-42")
    assert not profile_dir.exists()
