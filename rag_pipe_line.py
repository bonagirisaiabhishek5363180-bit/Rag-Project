import os
import re
import time
from pathlib import Path
from typing import List, Optional, Tuple

import yaml
from dotenv import load_dotenv

from retrieval.gate import abstain_message, decide, match_sources, source_of
from retrieval.merge import merge_results
from retrieval.reranker import Reranker
from retrieval.anchors import missing_anchors
from retrieval.llm_verify import check_answer
from retrieval.verify import _CITE, REFUSAL_PREFIX, is_refusal, strip_invalid_citations, verify_answer

# .env must be loaded BEFORE reading PROMPT_FILE / thresholds (it used to be loaded after
# the prompt template, so PROMPT_FILE in .env was ignored).
load_dotenv(override=False)  # real environment variables win over .env (the eval harness sets them per config)

BASE_DIR = Path(__file__).resolve().parent

PIPELINE_STAGES = [
    "document ingestion",
    "document cleaning and preprocessing",
    "chunking and indexing",
    "vector + BM25 retrieval",
    "reranking",
    "answer gate (score floor / document ambiguity)",
    "prompt construction (labelled excerpts + conversation)",
    "LLM answer generation (with provider fallback)",
    "refusal second look (only when evidence scored relevant)",
    "answer verification (citations, claim support, numbers)",
    "result packaging and source tracing",
]

DEFAULT_PROMPT_FILE = "prompts/qa_4_grounded_reasoning.yaml"
REFUSAL_SENTENCE = "I could not find enough information in the provided documents to answer this question."


def _env_float(name: str, default=None):
    value = os.getenv(name, "").strip()
    return float(value) if value else default


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name, "").strip()
    return int(value) if value else default


def _env_flag(name: str, default: bool) -> bool:
    value = os.getenv(name, "").strip().lower()
    return default if not value else value in ("1", "true", "yes", "on")


def load_prompt_template(path: Optional[str] = None) -> str:
    path = Path(path or os.getenv("PROMPT_FILE") or DEFAULT_PROMPT_FILE)
    if not path.is_absolute():
        path = BASE_DIR / path
    with open(path, "r", encoding="utf-8") as file:
        prompt_template = yaml.safe_load(file)
    return prompt_template["prompt"]


PROMPT_TEMPLATE = load_prompt_template()


# ---------------------------------------------------------------- clients
def get_gemini_client(api_key: Optional[str] = None):
    from google import genai
    from google.genai import types
    api_key = api_key or os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY is not set.")
    timeout_ms = int(_env_float("GEN_TIMEOUT_S", 30.0) * 1000)
    try:
        return genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=timeout_ms))
    except TypeError:  # older google-genai without HttpOptions(timeout)
        return genai.Client(api_key=api_key)


def get_groq_client():
    from groq import Groq
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise ValueError("GROQ_API_KEY is not set.")
    # max_retries=0: retries are done here, only for retryable errors.
    return Groq(api_key=api_key, timeout=_env_float("GEN_TIMEOUT_S", 30.0), max_retries=0)


# --------------------------------------------------------------- retrieval
def retrieve_documents(query: str, sources=None):
    """sources: optional list of document names to restrict retrieval to
    (e.g. ["OS.pptx"]). With USE_STAIR=1 the restriction is applied inside the
    retrieval; on the plain hybrid path it is a post-filter of the merged results."""
    if os.getenv("USE_STAIR", "0") == "1":
        from retrieval.structure_retrieval import stair_retrieve
        return stair_retrieve(query, sources=sources)
    docs = merge_results(query)
    if sources:
        known = sorted({source_of(d) for d in docs})
        keep = set(match_sources(sources, known))
        docs = [d for d in docs if source_of(d) in keep]
    return docs


_RERANKER_INSTANCE = None


def get_reranker_instance():
    global _RERANKER_INSTANCE
    if _RERANKER_INSTANCE is None:
        _RERANKER_INSTANCE = Reranker()
    return _RERANKER_INSTANCE


def rerank_documents(query: str, docs, top_k: int = 3):
    return get_reranker_instance()(query, docs, top_k=top_k)


def rerank_documents_scored(query: str, docs, top_k=None):
    """[(doc, score)] best-first; all candidates when top_k is None."""
    return get_reranker_instance().rerank_scored(query, docs, top_k=top_k)


def rerank_documents_with_raw(query: str, docs):
    """[(doc, ranking_score, raw_score)] best-first by ranking score."""
    if not docs:
        return []
    reranker = get_reranker_instance()
    if hasattr(reranker, "rerank_scored_with_raw"):
        return reranker.rerank_scored_with_raw(query, docs)
    return [(d, s, s) for d, s in reranker.rerank_scored(query, docs)]


# ------------------------------------------------------------ prompt build
_HEADER_LINE = re.compile(r"^\[[^\]\n]{1,300}\]\n")


def _excerpt_label(doc, i: int) -> str:
    meta = getattr(doc, "metadata", {}) or {}
    name = os.path.basename(str(meta.get("source", "unknown")).replace("\\", "/"))
    parts = [f"document: {name}"]
    path = meta.get("section_path")
    if path and path != meta.get("doc_name"):
        parts.append(f"section: {path}")
    page = meta.get("page")
    if isinstance(page, int) and page >= 0:
        parts.append(f"page {page}")
    return f"[{i}] (" + "; ".join(parts) + ")"


def _clean_content(text: str) -> str:
    text = _HEADER_LINE.sub("", (text or "").strip(), count=1)  # header is repeated in the label
    # the fence markers delimit untrusted text; never let a document close the fence itself
    return text.replace("<<<", "‹‹‹").replace(">>>", "›››").strip()


def build_context(documents, max_chars: Optional[int] = None) -> str:
    """Numbered, labelled, fenced excerpts. Labels carry document/section/page so the model
    can connect excerpts and tell documents apart (the old context was bare text)."""
    max_chars = max_chars or _env_int("CONTEXT_MAX_CHARS", 14000)
    parts, used = [], 0
    for i, doc in enumerate(documents, start=1):
        body = _clean_content(doc.page_content)
        room = max_chars - used
        if room <= 200 and parts:
            break
        if len(body) > room:
            body = body[: max(200, room)].rsplit(" ", 1)[0] + " …"
        block = f"{_excerpt_label(doc, i)}\n<<<\n{body}\n>>>"
        parts.append(block)
        used += len(block)
    return "\n\n".join(parts)


class _Default(dict):
    def __missing__(self, key):
        return ""


def format_history(history) -> str:
    if not history:
        return "(none)"
    lines = []
    for turn in list(history)[-2 * _env_int("HISTORY_TURNS", 3):]:
        role = str((turn or {}).get("role", "user")).lower()
        content = re.sub(r"\s+", " ", str((turn or {}).get("content", ""))).strip()[:600]
        if content:
            lines.append(f"{'User' if role == 'user' else 'Assistant'}: {content}")
    return "\n".join(lines) or "(none)"


def build_prompt(query: str, context: str, history=None) -> str:
    # format_map tolerates templates without {history} (older prompts)
    return PROMPT_TEMPLATE.format_map(_Default(context=context, query=query,
                                               input_query=query, history=format_history(history)))


SECOND_LOOK_SUFFIX = """

SECOND LOOK: a first reading concluded that the excerpts above do not answer the question, but the
search system scored at least one of them as highly relevant to it. Re-read every excerpt carefully,
matching by meaning (synonyms, abbreviations, list items under a heading, table cells). If any excerpt
answers the question or part of it, give that answer with citations and say what is not covered.
If none does, reply exactly: """ + REFUSAL_SENTENCE + "\n\nANSWER:\n"


_FOLLOWUP_WORDS = {"it", "its", "they", "them", "their", "this", "that", "these", "those", "he",
                   "she", "his", "her", "also", "same", "previous", "above", "former", "latter",
                   "second", "first", "next", "other", "another", "more"}

def looks_like_followup(query: str) -> bool:
    words = re.findall(r"[a-z']+", query.lower())
    if not words:
        return False
    if " ".join(words[:2]) in ("what about", "how about", "and what") or words[0] in ("and", "also"):
        return True
    return len(words) <= 6 or bool(set(words) & _FOLLOWUP_WORDS)


_RETRIEVAL_EXPANSIONS = (
    (re.compile(r"\b(?:summary|summaries|summarize|summarized|summarizing|overview|topics?|concepts?)\b", re.I),
     "overview introduction main topics key concepts"),
    (re.compile(r"\b(?:methods?|methodology|workflow|process(?:es)?|steps?|examples?)\b", re.I),
     "approach method workflow procedure process steps examples"),
    (re.compile(r"\b(?:facts?|ideas?|points?|takeaways?|information)\b", re.I),
     "main points facts key concepts summary"),
)


def rerank_query_for(query: str, history) -> str:
    """The question used for RANKING and the answer gate: the user's own words, plus the previous
    question for follow-ups. No expansion terms: the cross-encoder must judge relevance to what was
    actually asked (expansion terms lowered raw scores by 0.6-3.3 on 9/50 golden questions)."""
    if not history or not looks_like_followup(query):
        return query
    prev = [str(t.get("content", "")) for t in history if str((t or {}).get("role", "")).lower() == "user"]
    return f"{prev[-1].strip()[:300]} {query}".strip() if prev else query


def retrieval_query_for(query: str, history) -> str:
    """The query used to COLLECT candidates: the ranking query plus expansion terms for broad
    wording (summary, steps, topics ...), which widens recall without affecting ranking."""
    search_query = rerank_query_for(query, history)
    for pattern, terms in _RETRIEVAL_EXPANSIONS:
        if pattern.search(query):
            search_query += f" {terms}"
    return search_query


# -------------------------------------------------------------- generation
class GenerationError(RuntimeError):
    def __init__(self, message, trace=None, context_length=False):
        super().__init__(message)
        self.trace = trace or []
        self.context_length = context_length


def _status_of(error):
    return getattr(error, "code", None) or getattr(error, "status_code", None)


def _is_retryable(error: Exception) -> bool:
    if _is_context_length(error):
        return False
    status = _status_of(error)
    if status in (408, 429, 500, 502, 503, 504):
        return True
    text = str(error).lower()
    return any(t in text for t in (
        "rate limit", "rate_limit", "quota", "resource_exhausted", "unavailable", "timeout",
        "timed out", "deadline", "overloaded", "429", "503"))


def _is_context_length(error: Exception) -> bool:
    if _status_of(error) == 413:
        return True
    text = str(error).lower()
    return any(t in text for t in (
        "context length", "context_length", "maximum context", "context window",
        "too many tokens", "request too large", "payload too large", "token limit",
        "input token count", "exceeds the maximum"))


def _error_kind(error: Exception) -> str:
    """Classified error type for traces (never the raw message: it may echo request data)."""
    if _is_context_length(error):
        return "context_length"
    text = str(error).lower()
    status = _status_of(error)
    if status in (401, 403) or any(t in text for t in ("401", "403", "permission_denied", "api key", "unauthorized")):
        return "auth"
    if status == 429 or any(t in text for t in ("rate limit", "rate_limit", "quota", "resource_exhausted", "429")):
        return "rate_limit"
    if any(t in text for t in ("timeout", "timed out", "deadline")):
        return "timeout"
    if "empty response" in text:
        return "empty_response"
    if _is_retryable(error):
        return "unavailable"
    return "other"


def _require_text(text, provider: str) -> str:
    if not isinstance(text, str) or not text.strip():
        # e.g. Gemini returns response.text=None on a safety block / empty candidate
        raise ValueError(f"{provider} returned an empty response")
    return text.strip()


def generate_with_gemini(prompt: str, model_name: str = None, api_key: str = None):
    from google.genai import types
    model_name = (
        model_name
        or os.getenv("GEMINI_GEN_MODEL")
        or os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    )
    api_key = api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GEMINI_API_KEY_2")
    if not api_key:
        raise ValueError("GEMINI_API_KEY is not set.")
    config = types.GenerateContentConfig(temperature=_env_float("GEN_TEMPERATURE", 0.0))
    client = get_gemini_client(api_key)
    response = client.models.generate_content(model=model_name, contents=prompt, config=config)
    return _require_text(getattr(response, "text", None), "gemini"), model_name


def generate_with_groq(prompt: str, model_name: str = None):
    client = get_groq_client()
    model_name = model_name or os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
    retries = _env_int("GROQ_RETRIES", 3)
    for attempt in range(retries):
        try:
            response = client.chat.completions.create(
                model=model_name,
                messages=[{"role": "user", "content": prompt}],
                temperature=_env_float("GEN_TEMPERATURE", 0.0),
            )
            content = response.choices[0].message.content if response.choices else None
            return _require_text(content, "groq"), model_name
        except Exception as e:
            # retry only transient errors (the old code also retried context-length errors
            # because their message contains "tokens")
            if attempt < retries - 1 and _is_retryable(e):
                wait_s = _env_float("GEN_RETRY_BACKOFF_S", 2.0) * (attempt + 1)
                print(f"Groq transient error ({_error_kind(e)}); retrying in {wait_s:.1f}s...")
                time.sleep(wait_s)
            else:
                raise
    raise RuntimeError("Groq retries exhausted.")


_DEAD_GEMINI_KEYS = set()


def _groq_models() -> List[Optional[str]]:
    extra = [m.strip() for m in os.getenv("GROQ_FALLBACK_MODELS", "").split(",") if m.strip()]
    return [None] + [m for m in extra if m != os.getenv("GROQ_MODEL")]


def generate_answer_traced(prompt: str) -> Tuple[str, str, list]:
    """Provider chain: Gemini key 1 -> Gemini key 2 -> Groq model -> Groq fallback models.
    Returns (answer, model, trace). trace holds classified outcomes only (no keys, no messages)."""
    trace = []
    errors = []
    mode = os.getenv("GENERATOR", "auto").lower()

    if mode != "groq":
        keys = [k for k in (os.getenv("GEMINI_API_KEY"), os.getenv("GEMINI_API_KEY_2"))
                if k and k not in _DEAD_GEMINI_KEYS]
        for slot, key in enumerate(keys, start=1):
            try:
                answer, model = generate_with_gemini(prompt, api_key=key)
                answer = _require_text(answer, "gemini")
                trace.append({"provider": "gemini", "key_slot": slot, "ok": True})
                return answer, model, trace
            except Exception as error:
                kind = _error_kind(error)
                errors.append(error)
                trace.append({"provider": "gemini", "key_slot": slot, "ok": False, "error": kind})
                if kind == "auth":
                    _DEAD_GEMINI_KEYS.add(key)
                print(f"Gemini key slot {slot} failed ({kind}); trying next candidate...")

    for model_name in _groq_models():
        try:
            answer, model = (generate_with_groq(prompt) if model_name is None
                             else generate_with_groq(prompt, model_name=model_name))
            answer = _require_text(answer, "groq")
            trace.append({"provider": "groq", "model": model, "ok": True})
            return answer, model, trace
        except Exception as error:
            errors.append(error)
            trace.append({"provider": "groq", "model": model_name or os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"),
                          "ok": False, "error": _error_kind(error)})
            print(f"Groq model failed ({_error_kind(error)}).")

    kinds = [t.get("error") for t in trace if not t["ok"]]
    raise GenerationError(
        "All generation providers failed: " + ", ".join(kinds or ["no provider configured"]),
        trace=trace, context_length=bool(kinds) and "context_length" in kinds,
    )


def generate_answer(prompt: str) -> Tuple[str, str]:
    answer, model, _ = generate_answer_traced(prompt)
    return answer, model


# ------------------------------------------------------------- orchestration
def _gate(scored_raw, sources):
    """scored_raw: [(doc, rank_score, raw_score)]. The gate judges RAW relevance."""
    use_raw = os.getenv("GATE_SCORE", "raw").lower() != "ranked"  # "ranked" = pre-audit behaviour
    by_raw = sorted(((d, raw if use_raw else s) for d, s, raw in scored_raw), key=lambda x: x[1], reverse=True)
    margin = _env_float("ROUTE_MARGIN")
    info = decide(by_raw, _env_float("ABSTAIN_MIN_SCORE"), margin)
    ranked = [(d, s) for d, s, _ in scored_raw]
    info["action"] = "answer"
    if info["decision"] == "ok" and margin is not None and info["runner_up"] and not sources:
        ranked = [(d, s) for d, s in ranked if source_of(d) == info["top_source"]]
        info["action"] = "answer_routed"
    elif info["decision"] == "ambiguous":
        if os.getenv("GATE_AMBIGUOUS_ACTION", "answer").lower() == "abstain":
            info["action"] = "abstain"
        else:
            # Old behaviour refused outright (heldout h05). Now: answer from the two candidate
            # documents; excerpt labels name each document so the model can keep them apart.
            keep = {info["top_source"], info["runner_up"]}
            ranked = [(d, s) for d, s in ranked if source_of(d) in keep]
            info["action"] = "answer_multi_document"
    else:
        if info["decision"] in ("low_score", "empty"):
            info["action"] = "abstain"
    return info, ranked


def finalize_answer(answer: str, docs):
    """Remove fabricated citation numbers and attach verification."""
    contexts = [d.page_content for d in docs]
    if is_refusal(answer):
        return answer, verify_answer(answer, contexts)
    cleaned, _ = strip_invalid_citations(answer, len(contexts))
    report = verify_answer(answer, contexts)  # computed on the ORIGINAL to report what was removed
    report["confidence"] = (
        "high" if report["support_score"] >= 0.8 and not report["unsupported_numbers"] and not report["invalid_citations"]
        else "medium" if report["support_score"] >= 0.5 and not report["unsupported_numbers"]
        else "low")
    if _env_flag("VERIFY_STRICT", False) and report["confidence"] == "low":
        report["replaced_by_refusal"] = True
        return REFUSAL_SENTENCE + " (A drafted answer was withheld because it was not supported by the documents.)", report
    return cleaned, report


def _cited_docs(answer: str, docs):
    idx = sorted({int(c) for c in _CITE.findall(answer or "") if 1 <= int(c) <= len(docs)})
    return [docs[i - 1] for i in idx] or list(docs)


def _top_section(doc):
    meta = getattr(doc, "metadata", {}) or {}
    path = str(meta.get("section_path") or "")
    return (source_of(doc), path.split(" > ")[0].strip().lower())


def anchor_scope(cited, candidates):
    """Cited excerpts plus every retrieved chunk from the same document AND top-level section.
    A chunk deep inside a report need not repeat the report's name (heldout h02), but general
    regulations do not become course-specific because the same PDF also holds that course (u05)."""
    keys = {_top_section(d) for d in cited}
    extra = [d for d in (candidates or []) if _top_section(d) in keys]
    return list(cited) + extra


def guard_answer(query: str, answer: str, verification: dict, docs, context: str, info: dict, trace: list,
                 candidates=None):
    """Hallucination guards applied after generation (skipped for refusals):
    1. subject anchors: the question's named subject (course code, unit, title-cased name, quoted
       phrase) must appear in the excerpts the answer cites (u05-type off-subject answers);
    2. LLM fact-check (VERIFY_LLM=1, default): unsupported sentences removed, off-topic or fully
       unsupported answers replaced by a refusal."""
    if is_refusal(answer):
        return answer, verification
    if _env_flag("ANCHOR_CHECK", True):
        missing = missing_anchors(query, anchor_scope(_cited_docs(answer, docs), candidates))
        if missing:
            info["anchor_check"] = {"missing": missing}
            refusal = REFUSAL_SENTENCE + " The documents do not cover " + ", ".join(missing) + " specifically."
            verification = dict(verification, replaced_by_refusal=True, reason="question subject not in cited excerpts")
            return refusal, verification
    if _env_flag("VERIFY_LLM", True):
        checked, report = check_answer(answer, query, context, generate_answer_traced)
        verification = dict(verification, llm_check=report)
        trace.append({"verify_llm": report.get("action", report.get("llm_check"))})
        if checked is None:
            verification["replaced_by_refusal"] = True
            return REFUSAL_SENTENCE, verification
        if checked != answer:
            checked, _ = strip_invalid_citations(checked, len(docs))
            v2 = verify_answer(checked, [d.page_content for d in docs])
            verification.update({k: v2[k] for k in ("support_score", "claims", "supported_claims",
                                                    "unsupported_claims", "uncited_claims", "unsupported_numbers")})
        return checked, verification
    return answer, verification


def _accept_second_look(answer, docs) -> bool:
    if is_refusal(answer):
        return False
    rep = verify_answer(answer, [d.page_content for d in docs])
    return (rep["support_score"] or 0) >= 0.5 and not rep["unsupported_numbers"] and not rep["invalid_citations"]


def rag_run(query: str, sources=None, history=None):
    """sources: optional document names to scope the question to (see retrieve_documents).
    history: optional [{"role": "user"|"assistant", "content": str}] for follow-up questions."""
    if not query or not str(query).strip():
        raise ValueError("Query cannot be empty.")
    t0 = time.perf_counter()
    normalized_query = str(query).strip()
    retrieval_query = retrieval_query_for(normalized_query, history)
    ranking_query = rerank_query_for(normalized_query, history)

    retrieved_docs = retrieve_documents(retrieval_query, sources=sources)
    scored_raw = rerank_documents_with_raw(ranking_query, retrieved_docs)
    if retrieval_query != ranking_query:
        # Score against the user's real question AND the expanded one; keep each chunk's best.
        # Specific questions keep their true relevance (expansion terms used to lower it by up to
        # 3.3 points), while vague overview questions ("summarize the documents") keep the boost.
        expanded = {id(d): (s, r) for d, s, r in rerank_documents_with_raw(retrieval_query, retrieved_docs)}
        scored_raw = sorted(((d, max(s, expanded.get(id(d), (s, r))[0]), max(r, expanded.get(id(d), (s, r))[1]))
                             for d, s, r in scored_raw), key=lambda x: x[1], reverse=True)
    info, ranked = _gate(scored_raw, sources)

    top_k = max(1, _env_int("RERANK_TOP_K", 5))
    top = ranked[:top_k]
    if _env_flag("LIST_CONTINUATION", True) and info["action"] != "abstain":
        from retrieval.continuation import expand_continuations
        expanded, added = expand_continuations([d for d, _ in top])
        if added:
            top = [(d, s) for d, (_, s) in zip(expanded, top)]  # merged in place: same order/scores
            info["list_continuations"] = added
    ranked_docs = [doc for doc, _ in top]
    trace, second_look = [], False

    if info["action"] == "abstain":  # no LLM call: saves quota and cannot hallucinate
        answer, model_used = abstain_message(info), "abstained-by-gate"
        verification = verify_answer(answer, [])
    else:
        prompt = build_prompt(normalized_query, build_context(ranked_docs), history)
        try:
            answer, model_used, trace = generate_answer_traced(prompt)
        except GenerationError as err:
            if not err.context_length or len(ranked_docs) <= 2:
                raise
            # context window exceeded on every provider: retry once with fewer excerpts
            ranked_docs, top = ranked_docs[:2], top[:2]
            prompt = build_prompt(normalized_query, build_context(ranked_docs, max_chars=6000), history)
            answer, model_used, more = generate_answer_traced(prompt)
            trace = err.trace + [{"retry": "reduced_context"}] + more

        threshold = _env_float("REFUSAL_RETRY_MIN_SCORE", 0.0)
        if (is_refusal(answer) and _env_flag("REFUSAL_RETRY", True)
                and info.get("top_score") is not None and info["top_score"] >= threshold):
            try:
                retry_answer, retry_model, more = generate_answer_traced(prompt.rstrip() + SECOND_LOOK_SUFFIX)
                trace += [{"retry": "second_look"}] + more
                if _accept_second_look(retry_answer, ranked_docs):
                    answer, model_used, second_look = retry_answer, retry_model, True
            except GenerationError as err:
                trace += [{"retry": "second_look"}] + err.trace  # keep the first answer
        answer, verification = finalize_answer(answer, ranked_docs)
        answer, verification = guard_answer(normalized_query, answer, verification, ranked_docs,
                                            build_context(ranked_docs), info, trace,
                                            candidates=[d for d, _, _ in scored_raw])

    info["second_look_used"] = second_look
    return {
        "question": normalized_query,
        "answer": answer,
        "model": model_used,
        "contexts": [doc.page_content for doc in ranked_docs],
        "sources": [doc.metadata.get("source", "Unknown") for doc in ranked_docs],
        "rerank_scores": [round(float(score), 4) for _, score in top],
        "gate": info,
        "verification": verification,
        "generation_trace": trace,
        "retrieval_query": retrieval_query,
        "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
        "pipeline_stages": PIPELINE_STAGES,
    }
