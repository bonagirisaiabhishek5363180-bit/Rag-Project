import urllib.request
import urllib.error
import json
import uuid
from http.cookiejar import CookieJar

cj = CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

email = f"audit_user_{uuid.uuid4().hex[:8]}@example.com"
password = "TestPassword123!@#"

print(f"Testing live full auth and profile lifecycle with email: {email}")

# 1. Signup
signup_req = urllib.request.Request(
    "http://127.0.0.1:8000/api/auth/signup",
    data=json.dumps({"email": email, "password": password}).encode(),
    headers={"Content-Type": "application/json"},
    method="POST"
)
with opener.open(signup_req) as resp:
    res = json.loads(resp.read().decode())
    print("1. Signup Status:", resp.getcode(), "| User ID:", res["user"]["id"])

# 2. Get Me
me_req = urllib.request.Request("http://127.0.0.1:8000/api/me")
with opener.open(me_req) as resp:
    res = json.loads(resp.read().decode())
    print("2. Get Me Status:", resp.getcode(), "| Email:", res["user"]["email"])

# 3. Update Profile
patch_req = urllib.request.Request(
    "http://127.0.0.1:8000/api/profile",
    data=json.dumps({"display_name": "Audited User", "bio": "Verified by security team."}).encode(),
    headers={"Content-Type": "application/json"},
    method="PATCH"
)
with opener.open(patch_req) as resp:
    res = json.loads(resp.read().decode())
    print("3. Patch Profile Status:", resp.getcode(), "| Name:", res["profile"]["display_name"])

# 4. Upload Avatar
import io
from PIL import Image

buf = io.BytesIO()
img = Image.new("RGB", (100, 100), color="blue")
img.save(buf, format="PNG")
png_bytes = buf.getvalue()

boundary = "----WebKitFormBoundary7MA4YWxkTrZu0gW"
header_bytes = (
    f"--{boundary}\r\n"
    f'Content-Disposition: form-data; name="avatar"; filename="test.png"\r\n'
    f"Content-Type: image/png\r\n\r\n"
).encode("utf-8")
footer_bytes = f"\r\n--{boundary}--\r\n".encode("utf-8")
multipart_body = header_bytes + png_bytes + footer_bytes

avatar_req = urllib.request.Request(
    "http://127.0.0.1:8000/api/profile/avatar",
    data=multipart_body,
    headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    method="PUT"
)
with opener.open(avatar_req) as resp:
    res = json.loads(resp.read().decode())
    avatar_url = res["profile"]["avatar_url"]
    print("4. Avatar Upload Status:", resp.getcode(), "| Avatar URL:", (avatar_url[:60] + "...") if avatar_url else None)

# 5. Delete Avatar
del_avatar_req = urllib.request.Request("http://127.0.0.1:8000/api/profile/avatar", method="DELETE")
with opener.open(del_avatar_req) as resp:
    res = json.loads(resp.read().decode())
    print("5. Delete Avatar Status:", resp.getcode(), "| avatar_url is None:", res["profile"]["avatar_url"] is None)

# 6. Logout
logout_req = urllib.request.Request(
    "http://127.0.0.1:8000/api/auth/logout",
    data=b"{}",
    headers={"Content-Type": "application/json"},
    method="POST"
)
with opener.open(logout_req) as resp:
    print("6. Logout Status:", resp.getcode())

# 7. Verify session invalidated
try:
    me_req2 = urllib.request.Request("http://127.0.0.1:8000/api/me")
    with opener.open(me_req2) as resp:
        print("7. UNEXPECTED PASS on invalidated session!")
except urllib.error.HTTPError as e:
    print("7. Session Invalidation Verified -> HTTP", e.code)
