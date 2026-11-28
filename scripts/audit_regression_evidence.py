"""
Reproduces each defect found in the 2026-11-28 audit against a checkout of the repo, offline.

    python scripts/audit_regression_evidence.py <repo_dir>      # prints JSON {check: result}

Each check prints DEFECT_PRESENT or FIXED (or ERROR with the exception type). Run it on the
pre-audit commit and on the fixed tree to get before/after evidence. Heavy models and network
are stubbed: a fake Chroma store replaces retrieval.vector_search, LLM calls are monkeypatched.
"""
import json
import os
import subprocess
import sys
import textwrap

CHECKS = {}


def check(fn):
    CHECKS[fn.__name__] = textwrap.dedent(fn.__doc__)
    return fn


PRELUDE = r'''
import os, sys, types, io, json
os.environ["APP_ENV"] = "test"
sys.path.insert(0, os.getcwd())
from langchain_core.documents import Document

class FakeCollection:
    def __init__(self, items): self.items = dict(items)
    def get(self, include=None):
        ids = list(self.items)
        return {"ids": ids, "documents": [self.items[i][0] for i in ids], "metadatas": [self.items[i][1] for i in ids]}
    def delete(self, ids):
        for i in ids: self.items.pop(i, None)
    def count(self): return len(self.items)

class FakeStore:
    embeddings = None
    def __init__(self, items): self._collection = FakeCollection(items)
    def get(self, include=None): return self._collection.get(include)
    def similarity_search_by_vector(self, *a, **k): return []
    def as_retriever(self, **k): return self

STORE = FakeStore({})
vs = types.ModuleType("retrieval.vector_search")
vs.vector_db = STORE; vs.retriever = STORE; vs.chroma_dir = "x"
vs.vector_search = lambda q: []
vs.refresh_vector_db = lambda: (_ for _ in ()).throw(RuntimeError("offline"))
import retrieval
sys.modules["retrieval.vector_search"] = vs
retrieval.vector_search = vs
def out(present): print("RESULT:" + ("DEFECT_PRESENT" if present else "FIXED"))
'''


@check
def bm25_index_misalignment():
    """
    STORE._collection.items.update({"1": ("", {"source": "empty.txt"}), "2": ("alpha beta", {"source": "a.txt"}),
        "3": ("wearable os small screens", {"source": "os.pptx"}), "4": ("delta epsilon", {"source": "b.txt"}),
        "5": ("eta theta", {"source": "c.txt"})})
    import retrieval.bm25_search as b
    if hasattr(b, "refresh_bm25"): b.refresh_bm25()
    res = b.bm25_search("wearable os")
    out(res[0].metadata.get("source") != "os.pptx" or "wearable" not in res[0].page_content)
    """


@check
def delete_substring_wipes_other_documents():
    """
    STORE._collection.items.update({"1": ("r1", {"source": "sources/report.pdf"}),
                                     "2": ("r2", {"source": "sources/annual_report.pdf"})})
    os.environ["ALLOW_ANONYMOUS_INGEST"] = "1"
    import server
    from starlette.testclient import TestClient
    r = TestClient(server.app).delete("/api/documents/report.pdf")
    out("2" not in STORE._collection.items)
    """


@check
def anonymous_knowledge_base_upload():
    """
    os.environ.pop("ALLOW_ANONYMOUS_INGEST", None)
    import server
    from starlette.testclient import TestClient
    r = TestClient(server.app).post("/api/upload", files={"file": ("e.txt", io.BytesIO(b""), "text/plain")})
    out(r.status_code != 401)   # 400 "empty" means the request got past (absent) auth
    """


@check
def oauth_sync_account_takeover_in_development():
    """
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from starlette.testclient import TestClient
    from backend.app import create_app
    from backend.core.db import get_db
    from backend.models import Base
    import backend.routes.auth as auth_routes
    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=eng)
    S = sessionmaker(bind=eng)
    app = create_app(strict_env_validation=False)
    app.dependency_overrides[get_db] = lambda: S()
    c = TestClient(app)
    assert c.post("/api/auth/signup", json={"email": "victim@example.com", "password": "Very$trongPassw0rd!x"}).status_code == 201
    c.cookies.clear()
    auth_routes.is_test_environment = lambda: False      # simulate a dev/staging server
    auth_routes.get_settings().APP_ENV = "development"
    r = c.post("/api/auth/oauth-sync", json={"email": "victim@example.com"})
    out(r.status_code == 200)
    """


@check
def query_error_leaks_internal_message():
    """
    import server
    from starlette.testclient import TestClient
    def boom(*a, **k): raise RuntimeError("provider failed key=AIza-SECRET")
    server.get_rag_runner = lambda: boom
    r = TestClient(server.app).post("/api/query", json={"query": "q"})
    out("SECRET" in r.text)
    """


def _pipeline_stub():
    return r'''
import rag_pipe_line as rp
def stub(scored, answers):
    rp.retrieve_documents = lambda q, sources=None: [d for d, _ in scored]
    if hasattr(rp, "rerank_documents_with_raw"):
        rp.rerank_documents_with_raw = lambda q, docs: [(d, s, raw) for d, s, raw in scored_raw]
    rp.rerank_documents_scored = lambda q, docs, top_k=None: scored
    calls = []
    def gen(prompt):
        calls.append(prompt); return answers.pop(0), "fake"
    def gen_traced(prompt):
        calls.append(prompt); return answers.pop(0), "fake", []
    rp.generate_answer = gen
    if hasattr(rp, "generate_answer_traced"): rp.generate_answer_traced = gen_traced
    return calls
'''


@check
def ambiguous_route_refuses_without_answering():
    """
    PIPE
    os.environ["ROUTE_MARGIN"] = "3.5"; os.environ.pop("GATE_AMBIGUOUS_ACTION", None)
    a = Document(page_content="Wearable devices use Bluetooth and NFC.", metadata={"source": "OS.pptx"})
    b = Document(page_content="Unit III: Bluetooth, NFC, Wi-Fi.", metadata={"source": "syllabus.pdf"})
    scored = [(a, 4.0), (b, 3.0)]; scored_raw = [(a, 4.0, 4.0), (b, 3.0, 3.0)]
    calls = stub(scored, ["Bluetooth and NFC [1]."])
    res = rp.rag_run("What wireless technologies do wearable devices use?")
    out(res["model"] == "abstained-by-gate")
    """


@check
def boilerplate_penalty_triggers_gate_refusal():
    """
    PIPE
    os.environ["ABSTAIN_MIN_SCORE"] = "-3.0"; os.environ.pop("ROUTE_MARGIN", None)
    d = Document(page_content="Refunds are processed within 7 days.", metadata={"source": "t.pdf", "is_boilerplate": True})
    scored = [(d, -3.5)]; scored_raw = [(d, -3.5, -0.5)]
    calls = stub(scored, ["Refunds take 7 days [1]."])
    res = rp.rag_run("How long until I get my money back?")
    out(res["model"] == "abstained-by-gate")
    """


@check
def model_refusal_is_final_despite_relevant_evidence():
    """
    PIPE
    for k in ("ABSTAIN_MIN_SCORE", "ROUTE_MARGIN"): os.environ.pop(k, None)
    d = Document(page_content="House Price Predictor estimates residential and commercial property prices.", metadata={"source": "dt.pdf"})
    scored = [(d, 6.0)]; scored_raw = [(d, 6.0, 6.0)]
    refusal = "I could not find enough information in the provided documents to answer this question."
    calls = stub(scored, [refusal, "It evaluates residential and commercial property prices [1]."])
    res = rp.rag_run("What types of real estate properties does the valuation model evaluate?")
    out(res["answer"].startswith("I could not find"))
    """


@check
def only_three_unlabelled_excerpts_reach_the_model():
    """
    PIPE
    for k in ("ABSTAIN_MIN_SCORE", "ROUTE_MARGIN", "RERANK_TOP_K"): os.environ.pop(k, None)
    docs = [Document(page_content=f"fact {i}", metadata={"source": "dt.pdf", "section_path": "Abstract"}) for i in range(6)]
    scored = [(d, 5.0 - i) for i, d in enumerate(docs)]; scored_raw = [(d, s, s) for d, s in scored]
    calls = stub(scored, ["fact 0 [1]."])
    rp.rag_run("facts?")
    out(("[4]" not in calls[0]) or ("dt.pdf" not in calls[0]))
    """


@check
def prompt_refuses_unless_context_fully_answers():
    """
    import yaml, glob
    import rag_pipe_line as rp
    out("fully answer" in rp.PROMPT_TEMPLATE)
    """


@check
def empty_llm_response_becomes_none_answer():
    """
    import rag_pipe_line as rp
    os.environ.update({"GEMINI_API_KEY": "k", "GENERATOR": "auto"})
    rp.generate_with_gemini = lambda prompt, api_key=None, model_name=None: (None, "gemini")
    rp.generate_with_groq = lambda prompt, model_name=None: ("groq ok", "groq")
    try:
        ans = rp.generate_answer("p")[0]
    except Exception:
        ans = "raised"
    out(ans is None)
    """


@check
def groq_retries_context_length_errors():
    """
    import rag_pipe_line as rp
    os.environ["GROQ_API_KEY"] = "g"
    calls = {"n": 0}
    class C:
        def __init__(s): s.chat = s; s.completions = s
        def create(s, **k):
            calls["n"] += 1; raise RuntimeError("context_length_exceeded: too many tokens")
    rp.get_groq_client = lambda: C()
    rp.time.sleep = lambda s: None
    try: rp.generate_with_groq("p")
    except Exception: pass
    out(calls["n"] > 1)
    """


@check
def short_section_mislabelled_under_next_heading():
    """
    from retrieval.structure import extract_sections
    text = ("20CE32071-GREEN BUILDINGS (OPEN ELECTIVE-I)\\nUNIT IV: Energy Policy\\nEnergy policy act of 1992; ECBC basics.\\n"
            "UNIT V: Building Commissioning\\nCommissioning process, documentation, functional performance testing, "
            "retro-commissioning and the roles of the commissioning authority across design and construction phases.\\n")
    secs = extract_sections([Document(page_content=text, metadata={"page": 0})], "syl.pdf")
    unit5 = [s.page_content for s in secs if s.metadata["chapter"].startswith("Unit V")]
    out(any("1992" in t for t in unit5))
    """


@check
def stair_pool_drops_global_hits():
    """
    import retrieval.structure_retrieval as sr
    sec = [Document(page_content=f"s{i}", metadata={}) for i in range(12)]
    glob = [Document(page_content=f"g{i}", metadata={}) for i in range(16)]
    if hasattr(sr, "build_pool"):
        pool = sr.build_pool(sec, glob, sr.MAX_CANDIDATES)
    else:
        pool, seen = [], set()
        for d in sec + glob:
            if d.page_content not in seen: seen.add(d.page_content); pool.append(d)
        pool = pool[:sr.MAX_CANDIDATES]
    out(sum(d.page_content.startswith("g") for d in pool) < 8)
    """


@check
def pipeline_import_needs_model_download():
    """
    import importlib, sys
    for m in [k for k in sys.modules if k.startswith("retrieval") or k == "rag_pipe_line"]: del sys.modules[m]
    import builtins
    real_import = builtins.__import__
    hit = {"x": False}
    def guard(name, *a, **k):
        if name.startswith("langchain_huggingface"): hit["x"] = True
        return real_import(name, *a, **k)
    builtins.__import__ = guard
    try:
        import rag_pipe_line
    except Exception:
        hit["x"] = True
    builtins.__import__ = real_import
    out(hit["x"])
    """


def run(repo):
    results = {}
    for name, body in CHECKS.items():
        body = body.replace("PIPE", _pipeline_stub())
        prelude = PRELUDE if name != "pipeline_import_needs_model_download" else PRELUDE.split("STORE = FakeStore")[0] + "\ndef out(p): print('RESULT:' + ('DEFECT_PRESENT' if p else 'FIXED'))\n"
        code = prelude + "\n" + textwrap.dedent(body)
        env = {**os.environ, "PYTHONPATH": repo, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}
        p = subprocess.run([sys.executable, "-c", code], cwd=repo, capture_output=True, text=True, env=env, timeout=300)
        line = [l for l in p.stdout.splitlines() if l.startswith("RESULT:")]
        if line:
            results[name] = line[-1].split(":", 1)[1]
        else:
            err = (p.stderr.strip().splitlines() or ["?"])[-1]
            results[name] = "ERROR: " + err[:160]
    return results


if __name__ == "__main__":
    print(json.dumps(run(os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else ".")), indent=2))
