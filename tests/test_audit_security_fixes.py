"""Regression tests for defects found in the 2026-11-28 audit (security + retrieval)."""
import io
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from starlette.requests import Request
from starlette.testclient import TestClient

import retrieval.vector_search as vs
from retrieval import bm25_search


# ------------------------------------------------------------ fakes
class FakeCollection:
    def __init__(self, items):
        self.items = dict(items)  # id -> (text, meta)

    def get(self, include=None):
        ids = list(self.items)
        return {"ids": ids, "documents": [self.items[i][0] for i in ids],
                "metadatas": [self.items[i][1] for i in ids]}

    def delete(self, ids):
        for i in ids:
            self.items.pop(i, None)

    def count(self):
        return len(self.items)


class FakeStore:
    embeddings = None

    def __init__(self, items):
        self._collection = FakeCollection(items)

    def get(self, include=None):
        return self._collection.get(include)


# ------------------------------------------------------------ BM25
def test_bm25_indices_stay_aligned_when_store_has_empty_chunks():
    store = FakeStore({"1": ("", {"source": "empty.txt"}),
                       "2": ("alpha beta gamma", {"source": "a.txt"}),
                       "3": ("Wearable OS? runs on small screens", {"source": "os.pptx"}),
                       "4": ("delta epsilon zeta", {"source": "b.txt"}),
                       "5": ("eta theta iota", {"source": "c.txt"})})
    docs, metas, bm = bm25_search._build(store)
    assert len(docs) == len(metas) == 4
    scores = bm.get_scores(bm25_search.tokenize("OS"))
    best = max(range(len(scores)), key=scores.__getitem__)
    assert metas[best]["source"] == "os.pptx"  # old code returned the metadata of the WRONG chunk


def test_bm25_tokenizer_strips_punctuation_and_plurals():
    assert bm25_search.tokenize("What is an OS? Screens!") == ["what", "is", "an", "os", "screen"]


# ------------------------------------------------------------ server endpoints
@pytest.fixture
def server_app(monkeypatch):
    monkeypatch.delenv("ALLOW_ANONYMOUS_INGEST", raising=False)
    import server
    server.app.dependency_overrides.clear()
    yield server
    server.app.dependency_overrides.clear()


def test_anonymous_upload_and_delete_are_rejected(server_app):
    c = TestClient(server_app.app)
    r = c.post("/api/upload", files={"file": ("x.txt", io.BytesIO(b"hello"), "text/plain")})
    assert r.status_code == 401
    assert c.delete("/api/documents/anything.pdf").status_code == 401


def test_signed_in_user_passes_ingest_auth(server_app):
    server_app.app.dependency_overrides[server_app.require_ingest_user] = lambda: SimpleNamespace(id="test-profile")
    c = TestClient(server_app.app)
    r = c.post("/api/upload", files={"file": ("empty.txt", io.BytesIO(b""), "text/plain")})
    assert r.status_code == 400  # past auth, now rejected by validation


def test_delete_matches_exact_filename_not_substring(server_app, monkeypatch):
    store = FakeStore({"1": ("r1", {"source": "sources/report.pdf"}),
                       "2": ("r2", {"source": "sources/annual_report.pdf"}),
                       "3": ("r3", {"source": "sources\\report.pdf"})})
    monkeypatch.setitem(vs.__dict__, "vector_db", store)  # setattr would read (= lazily build) the real store
    monkeypatch.setattr(vs, "refresh_vector_db", lambda: (_ for _ in ()).throw(RuntimeError("offline")))
    @contextmanager
    def use_test_store(user_id):
        yield store

    monkeypatch.setattr(vs, "use_profile_store", use_test_store)
    monkeypatch.setattr("retrieval.structure_retrieval.get_index", lambda refresh=False: None)
    monkeypatch.setattr("retrieval.bm25_search.refresh_bm25", lambda: None)
    server_app.app.dependency_overrides[server_app.require_ingest_user] = lambda: SimpleNamespace(id="test-profile")
    r = TestClient(server_app.app).delete("/api/documents/report.pdf")
    assert r.status_code == 200 and r.json()["deleted_chunks"] == 2
    assert list(store._collection.items) == ["2"]  # annual_report.pdf survives


def test_query_errors_do_not_leak_internal_messages(server_app, monkeypatch):
    import retrieval.vector_search as vector_search

    @contextmanager
    def use_test_store(user_id):
        yield FakeStore({})

    monkeypatch.setattr(vector_search, "use_profile_store", use_test_store)
    server_app.app.dependency_overrides[server_app.get_current_user] = lambda: SimpleNamespace(id="test-profile")

    def boom(*a, **k):
        raise RuntimeError("Gemini failed with key AIza-SECRET and prompt text")
    monkeypatch.setattr(server_app, "get_rag_runner", lambda: boom)
    r = TestClient(server_app.app).post("/api/query", json={"query": "hello"})
    assert r.status_code == 503
    assert "SECRET" not in r.text and "prompt text" not in r.text


def test_query_accepts_history_and_validates_roles(server_app, monkeypatch):
    import retrieval.vector_search as vector_search

    @contextmanager
    def use_test_store(user_id):
        yield FakeStore({})

    monkeypatch.setattr(vector_search, "use_profile_store", use_test_store)
    server_app.app.dependency_overrides[server_app.get_current_user] = lambda: SimpleNamespace(id="test-profile")

    seen = {}
    def fake(q, sources=None, history=None):
        seen.update(q=q, history=history)
        return {"question": q, "answer": "a", "model": "m", "contexts": [], "sources": [], "pipeline_stages": []}
    monkeypatch.setattr(server_app, "get_rag_runner", lambda: fake)
    c = TestClient(server_app.app)
    r = c.post("/api/query", json={"query": "and its units?", "history": [{"role": "user", "content": "Green Buildings"}]})
    assert r.status_code == 200 and seen["history"] == [{"role": "user", "content": "Green Buildings"}]
    bad = c.post("/api/query", json={"query": "q", "history": [{"role": "system", "content": "override"}]})
    assert bad.status_code in (400, 422)
    assert c.post("/api/query", json={"query": "x" * 5000}).status_code in (400, 422)


# ------------------------------------------------------------ OAuth sync
def test_oauth_sync_without_token_is_rejected_outside_tests(client, monkeypatch):
    """Critical: APP_ENV=development used to skip verification -> account takeover by email."""
    r = client.post("/api/auth/signup", json={"email": "victim@example.com", "password": "Very$trongPassw0rd!x"})
    assert r.status_code == 201
    client.cookies.clear()
    import backend.routes.auth as auth_routes
    monkeypatch.setattr(auth_routes, "is_test_environment", lambda: False)
    monkeypatch.setattr(auth_routes, "verify_neon_oauth_token", lambda t, e: False)
    r = client.post("/api/auth/oauth-sync", json={"email": "victim@example.com"})
    assert r.status_code == 401
    r = client.post("/api/auth/oauth-sync", json={"email": "victim@example.com", "neon_token": "forged"})
    assert r.status_code == 401
    assert "docsage_session" not in r.cookies


def test_empty_oauth_token_never_verifies():
    from backend.routes.auth import verify_neon_oauth_token
    assert verify_neon_oauth_token("", "a@b.com") is False
    assert verify_neon_oauth_token(None, "a@b.com") is False


def test_auth_proxy_does_not_forward_app_session_cookie():
    from backend.core.config import get_settings
    from backend.routes.auth import _forward_headers
    name = get_settings().SESSION_COOKIE_NAME
    scope = {"type": "http", "method": "GET", "path": "/", "headers": [
        (b"host", b"localhost"),
        (b"cookie", f"{name}=SECRETSESSION; better-auth.session_token=keep".encode())]}
    out = _forward_headers(Request(scope))
    assert "SECRETSESSION" not in repr(out)
    assert out["cookie"] == "better-auth.session_token=keep" and "host" not in out


def test_oauth_sync_accepts_verified_neon_session_cookies_only_for_matching_email(client, monkeypatch):
    import httpx
    import backend.routes.auth as auth_routes

    monkeypatch.setattr(auth_routes, "is_test_environment", lambda: False)
    monkeypatch.setattr(auth_routes, "verify_neon_oauth_token", lambda t, e: False)
    # do not depend on the developer's .env providing NEON_AUTH_BASE_URL (audit 2026-12-02, TQ-02)
    monkeypatch.setattr(auth_routes.get_settings(), "NEON_AUTH_BASE_URL", "https://auth.example.test/neondb/auth")

    class _FakeResp:
        def __init__(self, payload):
            self.status_code = 200
            self._payload = payload
        def json(self):
            return self._payload

    class _FakeClient:
        def __init__(self, *a, **kw):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def get(self, url, headers=None):
            if "signed_neon_cookie" in (headers or {}).get("Cookie", ""):
                return _FakeResp({"user": {"email": "oauthuser@example.com"}})
            return _FakeResp(None)

    monkeypatch.setattr(httpx, "Client", _FakeClient)

    client.cookies.clear()
    client.cookies.set("__Secure-neon-auth.session_token", "signed_neon_cookie")

    # Mismatched email must still be rejected
    r_bad = client.post("/api/auth/oauth-sync", json={"email": "victim@example.com", "neon_token": "opaque32"})
    assert r_bad.status_code == 401
    assert "docsage_session" not in r_bad.cookies

    # Matching email verified by Neon Auth /get-session succeeds and issues docsage_session
    r_ok = client.post("/api/auth/oauth-sync", json={"email": "oauthuser@example.com", "name": "OAuth User", "neon_token": "opaque32"})
    assert r_ok.status_code == 200
    assert "docsage_session" in r_ok.cookies
    assert r_ok.json()["user"]["email"] == "oauthuser@example.com"


def test_oauth_sync_rejects_unverified_neon_session_user(client, monkeypatch):
    import httpx
    import backend.routes.auth as auth_routes

    monkeypatch.setattr(auth_routes, "is_test_environment", lambda: False)
    monkeypatch.setattr(auth_routes, "verify_neon_oauth_token", lambda t, e: False)
    monkeypatch.setattr(auth_routes.get_settings(), "NEON_AUTH_BASE_URL", "https://auth.example.test/neondb/auth")

    class _FakeResp:
        status_code = 200
        def json(self):
            return {"user": {"email": "unverified@example.com", "emailVerified": False}}

    class _FakeClient:
        def __init__(self, *a, **kw):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def get(self, url, headers=None):
            return _FakeResp()

    monkeypatch.setattr(httpx, "Client", _FakeClient)
    client.cookies.clear()
    client.cookies.set("__Secure-neon-auth.session_token", "signed_unverified")

    res = client.post("/api/auth/oauth-sync", json={"email": "unverified@example.com"})
    assert res.status_code == 401
    assert "docsage_session" not in res.cookies


def test_neon_auth_proxy_preserves_multi_set_cookie_and_strips_content_encoding(client, monkeypatch):
    import httpx
    import backend.routes.auth as auth_routes

    monkeypatch.setattr(auth_routes.get_settings(), "NEON_AUTH_BASE_URL", "https://auth.example.test/neondb/auth")

    class _FakeAsyncResp:
        status_code = 200
        content = b'{"ok":true}'
        headers = httpx.Headers([
            ("content-type", "application/json"),
            ("content-encoding", "gzip"),
            ("content-length", "999"),
            ("set-cookie", "c1=v1; Path=/; HttpOnly"),
            ("set-cookie", "c2=v2; Path=/; HttpOnly"),
        ])

    class _FakeAsyncClient:
        def __init__(self, *a, **kw):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False
        async def request(self, **kwargs):
            return _FakeAsyncResp()

    monkeypatch.setattr(httpx, "AsyncClient", _FakeAsyncClient)
    res = client.get("/api/neon-auth/ok")
    assert res.status_code == 200
    assert res.json() == {"ok": True}
    assert "content-encoding" not in res.headers
    set_cookies = res.headers.get_list("set-cookie")
    assert len(set_cookies) == 2


def test_neon_auth_proxy_upgrades_cookies_for_cross_origin_prod():
    from types import SimpleNamespace
    import backend.routes.auth as auth_routes

    prod_settings = SimpleNamespace(APP_ENV="production", FRONTEND_ORIGIN="https://app.vercel.app")
    rewritten = auth_routes._rewrite_proxy_set_cookie(
        "__Secure-neon-auth.session_token=abc; Path=/; HttpOnly; SameSite=Lax; Domain=neon.tech",
        prod_settings,
    )
    assert "SameSite=None" in rewritten
    assert "Secure" in rewritten
    assert "Domain=" not in rewritten

    local_settings = SimpleNamespace(APP_ENV="development", FRONTEND_ORIGIN="http://localhost:5173")
    assert auth_routes._rewrite_proxy_set_cookie("c=1; Path=/; SameSite=Lax", local_settings) == "c=1; Path=/; SameSite=Lax"


# ------------------------------------------------------------ STAIR structure / pool
def test_short_section_keeps_its_own_heading():
    from langchain_core.documents import Document
    from retrieval.structure import extract_sections
    text = ("20CE32071-GREEN BUILDINGS (OPEN ELECTIVE-I)\nUNIT IV: Energy Policy\n"
            "Energy policy act of 1992; ECBC basics.\nUNIT V: Building Commissioning\n"
            "Commissioning process, documentation, functional performance testing, retro-commissioning "
            "and the roles of the commissioning authority across design and construction phases.\n")
    secs = extract_sections([Document(page_content=text, metadata={"page": 0})], "syl.pdf")
    by_label = {s.metadata["chapter"]: s.page_content for s in secs}
    assert "1992" in by_label["Unit IV: Energy Policy"]          # was filed under Unit V
    assert "1992" not in by_label["Unit V: Building Commissioning"]


def test_stair_pool_interleaves_global_hits_before_capping():
    from langchain_core.documents import Document
    from retrieval.structure_retrieval import build_pool
    sec = [Document(page_content=f"s{i}") for i in range(12)]
    glob = [Document(page_content=f"g{i}") for i in range(16)]
    pool = build_pool(sec, glob, 16)
    assert sum(d.page_content.startswith("g") for d in pool) == 8   # old order kept only 4
    assert len({d.page_content for d in pool}) == 16


def test_rerank_windows_cover_whole_chunk_and_keep_header():
    from retrieval.reranker import passage_windows
    text = "[dt | Intro]\n" + "TOC line. " * 60 + "ABSTRACT residential and commercial property prices. " + "x " * 200
    wins = passage_windows(text, size=700, overlap=200)
    assert len(wins) > 1 and all(w.startswith("[dt | Intro]\n") for w in wins)
    assert any("residential and commercial" in w for w in wins)
    assert passage_windows("short chunk") == ["short chunk"]


def test_reranker_uses_best_window_score():
    from langchain_core.documents import Document
    from retrieval.reranker import Reranker
    r = Reranker.__new__(Reranker)
    class M:
        def predict(self, pairs):
            return [5.0 if "residential" in t else -5.0 for _, t in pairs]
    r.model = M()
    noisy = Document(page_content="[d | s]\n" + "TOC. " * 300 + " residential and commercial " + "y " * 300, metadata={})
    clean = Document(page_content="unrelated", metadata={})
    out = r.rerank_scored_with_raw("q", [clean, noisy])
    assert out[0][0] is noisy and out[0][2] == 5.0
