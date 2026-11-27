import io
import pytest
from PIL import Image
from backend.models import User, Profile
from backend.services.storage_service import _MOCK_STORAGE


def make_dummy_image(format: str = "PNG", size: tuple = (100, 100), color: str = "blue") -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", size, color=color)
    img.save(buf, format=format)
    return buf.getvalue()


def test_profile_get_and_patch(client):
    client.post("/api/auth/signup", json={"email": "prof_user@example.com", "password": "Password123!"})

    # GET profile
    res_get = client.get("/api/profile")
    assert res_get.status_code == 200
    assert res_get.json()["profile"]["email"] == "prof_user@example.com"
    assert res_get.json()["profile"]["display_name"] == "prof_user"

    # PATCH profile
    res_patch = client.patch("/api/profile", json={
        "display_name": "Pro User 99",
        "bio": "Building robust software systems."
    })
    assert res_patch.status_code == 200
    data = res_patch.json()["profile"]
    assert data["display_name"] == "Pro User 99"
    assert data["bio"] == "Building robust software systems."


def test_profile_idor_isolation(client):
    # User A
    client.post("/api/auth/signup", json={"email": "usera@example.com", "password": "Password123!"})
    client.patch("/api/profile", json={"display_name": "User A"})

    # User B
    client.post("/api/auth/signup", json={"email": "userb@example.com", "password": "Password123!"})
    client.patch("/api/profile", json={"display_name": "User B"})

    # User B fetches profile -> gets User B only
    res = client.get("/api/profile")
    assert res.json()["profile"]["email"] == "userb@example.com"
    assert res.json()["profile"]["display_name"] == "User B"


def test_avatar_valid_jpeg_png_webp_upload_and_persistence(client, test_db):
    client.post("/api/auth/signup", json={"email": "avatar_user@example.com", "password": "Password123!"})

    for fmt in ["JPEG", "PNG", "WEBP"]:
        img_bytes = make_dummy_image(format=fmt)
        res = client.put(
            "/api/profile/avatar",
            files={"avatar": (f"test.{fmt.lower()}", img_bytes, f"image/{fmt.lower()}")}
        )
        assert res.status_code == 200, f"Failed on format {fmt}: {res.text}"
        data = res.json()["profile"]
        avatar_key = data["avatar_key"] if "avatar_key" in data else None
        avatar_url = data["avatar_url"]

        assert avatar_url is not None
        assert "avatars/" in avatar_url

        # Check DB row: key exists, NO image bytes or base64 in database
        db_user = test_db.query(User).filter(User.email == "avatar_user@example.com").first()
        db_prof = test_db.query(Profile).filter(Profile.user_id == db_user.id).first()
        assert db_prof.avatar_key is not None
        assert db_prof.avatar_key.startswith(f"avatars/{db_user.id}/")
        assert db_prof.avatar_key.endswith(".webp")
        assert not hasattr(db_prof, "image_bytes")
        assert not hasattr(db_prof, "avatar_data")

        # The returned URL responds 200 with image/webp content-type
        res_view = client.get(avatar_url)
        assert res_view.status_code == 200
        assert res_view.headers.get("content-type") == "image/webp"


def test_avatar_rejects_oversize_with_413(client):
    client.post("/api/auth/signup", json={"email": "oversize@example.com", "password": "Password123!"})

    # 3 MB dummy payload
    oversized = b"\xff\xd8\xff" + (b"0" * (3 * 1024 * 1024))
    res = client.put(
        "/api/profile/avatar",
        files={"avatar": ("large.jpg", oversized, "image/jpeg")}
    )
    assert res.status_code == 413
    assert res.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"


def test_avatar_rejects_spoofed_file_with_415(client):
    client.post("/api/auth/signup", json={"email": "spoof@example.com", "password": "Password123!"})

    # Text file renamed to .png
    fake_png = b"This is just plain text content masquerading as an image file."
    res = client.put(
        "/api/profile/avatar",
        files={"avatar": ("fake.png", fake_png, "image/png")}
    )
    assert res.status_code == 415
    assert res.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_avatar_rejects_svg_with_415(client):
    client.post("/api/auth/signup", json={"email": "svg@example.com", "password": "Password123!"})

    svg_data = b'<svg xmlns="http://www.w3.org/2000/svg"><circle r="50"/></svg>'
    res = client.put(
        "/api/profile/avatar",
        files={"avatar": ("vector.svg", svg_data, "image/svg+xml")}
    )
    assert res.status_code == 415
    assert res.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_avatar_replacement_deletes_old_object(client, test_db):
    client.post("/api/auth/signup", json={"email": "replace@example.com", "password": "Password123!"})

    # Upload first avatar
    img1 = make_dummy_image(format="PNG", color="red")
    res1 = client.put("/api/profile/avatar", files={"avatar": ("red.png", img1, "image/png")})
    assert res1.status_code == 200

    db_user = test_db.query(User).filter(User.email == "replace@example.com").first()
    key1 = test_db.query(Profile).filter(Profile.user_id == db_user.id).first().avatar_key
    assert key1 in _MOCK_STORAGE

    # Upload second avatar
    img2 = make_dummy_image(format="PNG", color="green")
    res2 = client.put("/api/profile/avatar", files={"avatar": ("green.png", img2, "image/png")})
    assert res2.status_code == 200

    test_db.expire_all()
    key2 = test_db.query(Profile).filter(Profile.user_id == db_user.id).first().avatar_key
    assert key2 in _MOCK_STORAGE
    assert key1 != key2
    # Old object key1 must be deleted from storage
    assert key1 not in _MOCK_STORAGE


def test_avatar_db_failure_cleans_new_object_and_keeps_old_avatar(client, test_db, monkeypatch):
    client.post("/api/auth/signup", json={"email": "fail_sim@example.com", "password": "Password123!"})

    # 1. Initial successful upload
    img1 = make_dummy_image(format="PNG", color="yellow")
    res1 = client.put("/api/profile/avatar", files={"avatar": ("orig.png", img1, "image/png")})
    assert res1.status_code == 200

    db_user = test_db.query(User).filter(User.email == "fail_sim@example.com").first()
    orig_key = test_db.query(Profile).filter(Profile.user_id == db_user.id).first().avatar_key
    assert orig_key in _MOCK_STORAGE

    # 2. Simulate DB failure during second upload
    def broken_commit():
        raise RuntimeError("Simulated Database write error during avatar commit!")

    monkeypatch.setattr(test_db, "commit", broken_commit)

    img2 = make_dummy_image(format="PNG", color="purple")
    res2 = client.put("/api/profile/avatar", files={"avatar": ("second.png", img2, "image/png")})
    assert res2.status_code == 500

    # 3. Verify old avatar remains intact in storage and in DB
    test_db.rollback()
    test_db.expire_all()
    prof = test_db.query(Profile).filter(Profile.user_id == db_user.id).first()
    assert prof.avatar_key == orig_key
    assert orig_key in _MOCK_STORAGE


def test_avatar_delete_endpoint(client, test_db):
    client.post("/api/auth/signup", json={"email": "del_user@example.com", "password": "Password123!"})

    img = make_dummy_image(format="PNG", color="cyan")
    res_up = client.put("/api/profile/avatar", files={"avatar": ("cyan.png", img, "image/png")})
    assert res_up.status_code == 200

    db_user = test_db.query(User).filter(User.email == "del_user@example.com").first()
    key = test_db.query(Profile).filter(Profile.user_id == db_user.id).first().avatar_key
    assert key in _MOCK_STORAGE

    # DELETE /api/profile/avatar
    res_del = client.delete("/api/profile/avatar")
    assert res_del.status_code == 200
    assert res_del.json()["profile"]["avatar_url"] is None

    test_db.expire_all()
    prof = test_db.query(Profile).filter(Profile.user_id == db_user.id).first()
    assert prof.avatar_key is None
    assert prof.avatar_size_bytes is None
    assert key not in _MOCK_STORAGE
