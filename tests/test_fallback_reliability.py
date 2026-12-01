"""Model fallback under simulated failures (no network): timeouts, 429s, auth errors, empty
responses, context-window overflow, and the end-to-end path through rag_run."""
import pytest
from langchain_core.documents import Document

import rag_pipe_line as rp


class StatusError(Exception):
    def __init__(self, msg, status):
        super().__init__(msg)
        self.status_code = status


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k1-secret-value")
    monkeypatch.setenv("GEMINI_API_KEY_2", "k2-secret-value")
    monkeypatch.setenv("GROQ_API_KEY", "g-secret-value")
    monkeypatch.setenv("GENERATOR", "auto")
    monkeypatch.delenv("GROQ_FALLBACK_MODELS", raising=False)
    monkeypatch.setenv("VERIFY_LLM", "0")
    rp._DEAD_GEMINI_KEYS.clear()
    yield
    rp._DEAD_GEMINI_KEYS.clear()


def _no_secrets(trace):
    text = repr(trace)
    return all(s not in text for s in ("k1-secret", "k2-secret", "g-secret"))


def test_empty_gemini_response_falls_back_instead_of_returning_none(monkeypatch):
    # Gemini returns response.text=None on safety blocks: used to become answer=None -> HTTP 500
    monkeypatch.setattr(rp, "generate_with_gemini", lambda p, api_key=None: (None, "gemini"))
    monkeypatch.setattr(rp, "generate_with_groq", lambda p, model_name=None: ("groq answer", "groq-m"))
    answer, model, trace = rp.generate_answer_traced("p")
    assert (answer, model) == ("groq answer", "groq-m")
    assert [t.get("error") for t in trace[:2]] == ["empty_response", "empty_response"]


def test_timeout_and_rate_limit_are_classified_and_fall_through(monkeypatch):
    errs = iter([TimeoutError("Request timed out"), StatusError("RESOURCE_EXHAUSTED quota", 429)])
    def gem(p, api_key=None):
        raise next(errs)
    monkeypatch.setattr(rp, "generate_with_gemini", gem)
    monkeypatch.setattr(rp, "generate_with_groq", lambda p, model_name=None: ("ok", "groq-m"))
    _, _, trace = rp.generate_answer_traced("p")
    assert [t.get("error") for t in trace] == ["timeout", "rate_limit", None]
    assert _no_secrets(trace)


def test_auth_error_marks_key_dead_for_later_calls(monkeypatch):
    calls = []
    def gem(p, api_key=None):
        calls.append(api_key)
        if api_key == "k1-secret-value":
            raise StatusError("403 PERMISSION_DENIED", 403)
        return "ok", "gemini"
    monkeypatch.setattr(rp, "generate_with_gemini", gem)
    rp.generate_answer_traced("p")
    rp.generate_answer_traced("p")
    assert calls == ["k1-secret-value", "k2-secret-value", "k2-secret-value"]


def test_groq_fallback_model_list_is_used(monkeypatch):
    monkeypatch.setenv("GROQ_FALLBACK_MODELS", "llama-3.3-70b-versatile")
    monkeypatch.setattr(rp, "generate_with_gemini", lambda p, api_key=None: (_ for _ in ()).throw(StatusError("503 UNAVAILABLE", 503)))
    def groq(p, model_name=None):
        if model_name is None:
            raise StatusError("model decommissioned", 400)
        return "second model answer", model_name
    monkeypatch.setattr(rp, "generate_with_groq", groq)
    answer, model, trace = rp.generate_answer_traced("p")
    assert model == "llama-3.3-70b-versatile" and answer == "second model answer"


def test_provider_chain_tries_both_gemini_keys_and_every_groq_model(monkeypatch):
    monkeypatch.setenv("GROQ_MODEL", "primary-groq-model")
    monkeypatch.setenv("GROQ_FALLBACK_MODELS", "groq-fallback-one,groq-fallback-two")
    attempts = []

    def gemini(prompt, api_key=None):
        attempts.append(api_key)
        raise StatusError("503 UNAVAILABLE", 503)

    def groq(prompt, model_name=None):
        model = model_name or "primary-groq-model"
        attempts.append(model)
        if model == "groq-fallback-two":
            return "fallback answer", model
        raise StatusError("model unavailable", 400)

    monkeypatch.setattr(rp, "generate_with_gemini", gemini)
    monkeypatch.setattr(rp, "generate_with_groq", groq)

    answer, model, trace = rp.generate_answer_traced("p")

    assert attempts == [
        "k1-secret-value",
        "k2-secret-value",
        "primary-groq-model",
        "groq-fallback-one",
        "groq-fallback-two",
    ]
    assert (answer, model) == ("fallback answer", "groq-fallback-two")
    assert trace[-1]["ok"] is True


def test_all_providers_failing_raises_generation_error_with_safe_trace(monkeypatch):
    monkeypatch.setattr(rp, "generate_with_gemini", lambda p, api_key=None: (_ for _ in ()).throw(RuntimeError("bad key k1-secret-value")))
    monkeypatch.setattr(rp, "generate_with_groq", lambda p, model_name=None: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(rp.GenerationError) as ei:
        rp.generate_answer_traced("p")
    assert len(ei.value.trace) == 3 and _no_secrets(ei.value.trace)
    assert "k1-secret" not in str(ei.value)


class _FakeGroqClient:
    def __init__(self, errors, final="groq text"):
        self.errors, self.final, self.calls = list(errors), final, 0
        self.chat = self
        self.completions = self

    def create(self, **kw):
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        msg = type("M", (), {"content": self.final})
        return type("R", (), {"choices": [type("C", (), {"message": msg})]})


def test_groq_retries_transient_429_then_succeeds(monkeypatch):
    client = _FakeGroqClient([StatusError("429 rate_limit_exceeded", 429)])
    monkeypatch.setattr(rp, "get_groq_client", lambda: client)
    monkeypatch.setattr(rp.time, "sleep", lambda s: None)
    assert rp.generate_with_groq("p")[0] == "groq text" and client.calls == 2


def test_groq_does_not_retry_context_length_errors(monkeypatch):
    # old code retried any error whose message contained "tokens"
    client = _FakeGroqClient([StatusError("Please reduce the length: context_length_exceeded, too many tokens", 400)] * 3)
    monkeypatch.setattr(rp, "get_groq_client", lambda: client)
    monkeypatch.setattr(rp.time, "sleep", lambda s: None)
    with pytest.raises(StatusError):
        rp.generate_with_groq("p")
    assert client.calls == 1


def test_groq_empty_content_is_an_error(monkeypatch):
    client = _FakeGroqClient([], final="   ")
    monkeypatch.setattr(rp, "get_groq_client", lambda: client)
    with pytest.raises(ValueError):
        rp.generate_with_groq("p")


def test_rag_run_retries_with_smaller_context_after_context_window_error(monkeypatch):
    docs = [Document(page_content=f"Property prices fact {i}.", metadata={"source": "a.pdf"}) for i in range(5)]
    monkeypatch.setattr(rp, "retrieve_documents", lambda q, sources=None: docs)
    monkeypatch.setattr(rp, "rerank_documents_with_raw", lambda q, d: [(x, 5.0, 5.0) for x in d])
    calls = []
    def gen(prompt):
        calls.append(prompt)
        if len(calls) == 1:
            raise rp.GenerationError("all failed", trace=[{"provider": "gemini", "ok": False, "error": "context_length"}],
                                     context_length=True)
        return "Property prices fact 0 [1].", "fake", [{"provider": "fake", "ok": True}]
    monkeypatch.setattr(rp, "generate_answer_traced", gen)
    out = rp.rag_run("property prices?")
    assert len(out["contexts"]) == 2
    assert {"retry": "reduced_context"} in out["generation_trace"]


def test_rag_run_end_to_end_fallback_gemini_to_groq(monkeypatch):
    d = Document(page_content="Scikit-learn is used.", metadata={"source": "a.pdf"})
    monkeypatch.setattr(rp, "retrieve_documents", lambda q, sources=None: [d])
    monkeypatch.setattr(rp, "rerank_documents_with_raw", lambda q, docs: [(d, 5.0, 5.0)])
    monkeypatch.setattr(rp, "generate_with_gemini", lambda p, api_key=None: (_ for _ in ()).throw(TimeoutError("deadline exceeded")))
    monkeypatch.setattr(rp, "generate_with_groq", lambda p, model_name=None: ("Scikit-learn is used [1].", "openai/gpt-oss-20b"))
    out = rp.rag_run("Which library is used?")
    assert out["model"] == "openai/gpt-oss-20b"
    assert out["verification"]["support_score"] == 1.0
    assert [t["provider"] for t in out["generation_trace"]] == ["gemini", "gemini", "groq"]
