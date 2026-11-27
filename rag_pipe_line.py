import os
import time
from typing import List, Tuple

import yaml
from dotenv import load_dotenv
from google import genai
from google.genai import types
from groq import Groq

from retrieval.gate import abstain_message, decide, match_sources, source_of
from retrieval.merge import merge_results
from retrieval.reranker import Reranker

PIPELINE_STAGES = [
    "document ingestion",
    "document cleaning and preprocessing",
    "chunking and indexing",
    "vector + BM25 retrieval",
    "reranking",
    "answer gate (score floor / document ambiguity)",
    "prompt construction",
    "LLM answer generation",
    "result packaging and source tracing",
]


def load_prompt_template(path: str = "prompts/qa_2_basic_prompt.yaml") -> str:
    with open(path, "r", encoding="utf-8") as file:
        prompt_template = yaml.safe_load(file)
    return prompt_template["prompt"]


PROMPT_TEMPLATE = load_prompt_template()
load_dotenv(override=True)


def get_gemini_client() -> genai.Client:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY is not set.")
    return genai.Client(api_key=api_key)


def get_groq_client() -> Groq:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise ValueError("GROQ_API_KEY is not set.")
    return Groq(api_key=api_key)


def retrieve_documents(query: str, sources=None):
    """sources: optional list of document names to restrict retrieval to
    (e.g. ["OS.pptx"]). With USE_STAIR=1 the restriction is applied inside the
    retrieval; on the plain hybrid path it is a post-filter of the merged results."""
    # USE_STAIR=1 -> section-focused + global hybrid retrieval (see retrieval/structure_retrieval.py)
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
    reranker = get_reranker_instance()
    return reranker(query, docs, top_k=top_k)


def rerank_documents_scored(query: str, docs, top_k=None):
    """[(doc, score)] best-first; all candidates when top_k is None."""
    return get_reranker_instance().rerank_scored(query, docs, top_k=top_k)


def build_context(documents) -> str:
    return "\n".join(doc.page_content for doc in documents)


def build_prompt(query: str, context: str) -> str:
    return PROMPT_TEMPLATE.format(context=context, query=query)


def _is_retryable(error: Exception) -> bool:
    status = getattr(error, "code", None) or getattr(error, "status_code", None)
    if status in (408, 429, 500, 502, 503, 504):
        return True
    text = str(error).lower()
    return any(t in text for t in (
        "rate limit", "quota", "resource_exhausted", "unavailable", "timeout",
        "deadline", "overloaded", "429", "503"))


def generate_with_gemini(prompt: str, model_name: str = None, api_key: str = None):
    model_name = (
        model_name
        or os.getenv("GEMINI_GEN_MODEL")
        or os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    )
    api_key = api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GEMINI_API_KEY_2")
    if not api_key:
        raise ValueError("GEMINI_API_KEY is not set.")
    config = types.GenerateContentConfig(
        temperature=float(os.getenv("GEN_TEMPERATURE", "0.0"))
    )
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model_name, contents=prompt, config=config
    )
    return response.text, model_name


def generate_with_groq(prompt: str, model_name: str = None):
    client = get_groq_client()
    model_name = model_name or os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
    retries = 4
    for attempt in range(retries):
        try:
            response = client.chat.completions.create(
                model=model_name,
                messages=[{"role": "user", "content": prompt}],
            )
            return response.choices[0].message.content, model_name
        except Exception as e:
            if attempt < retries - 1 and ("429" in str(e) or "rate_limit" in str(e).lower() or "tokens" in str(e).lower()):
                wait_s = 3.5 * (attempt + 1)
                print(f"Groq TPM rate limit hit; waiting {wait_s:.1f}s before retry...")
                time.sleep(wait_s)
            else:
                raise
    raise RuntimeError("Groq retries exhausted.")


_DEAD_GEMINI_KEYS = set()


def generate_answer(prompt: str) -> Tuple[str, str]:
    mode = os.getenv("GENERATOR", "auto").lower()
    if mode == "groq":
        return generate_with_groq(prompt)

    keys = [k for k in (os.getenv("GEMINI_API_KEY"), os.getenv("GEMINI_API_KEY_2")) if k and k not in _DEAD_GEMINI_KEYS]
    if not keys:
        return generate_with_groq(prompt)

    last_error = None
    for key in keys:
        try:
            return generate_with_gemini(prompt, api_key=key)
        except Exception as error:
            last_error = error
            # If 403 or non-retryable permission error, mark key dead
            err_str = str(error).lower()
            if "403" in err_str or "permission_denied" in err_str or "401" in err_str:
                _DEAD_GEMINI_KEYS.add(key)
            print(f"Gemini key attempt failed ({error}); trying next candidate...")

    # Fallback to Groq when Gemini fails
    print(f"All Gemini attempts failed ({last_error}); falling back to Groq...")
    try:
        return generate_with_groq(prompt)
    except Exception as groq_error:
        raise RuntimeError(
            f"All generation providers failed. Gemini: {last_error!r}; Groq: {groq_error!r}"
        ) from groq_error


def _env_float(name: str):
    value = os.getenv(name, "").strip()
    return float(value) if value else None


def rag_run(query: str, sources=None):
    """sources: optional document names to scope the question to (see retrieve_documents)."""
    if not query or not str(query).strip():
        raise ValueError("Query cannot be empty.")

    normalized_query = str(query).strip()

    retrieved_docs = retrieve_documents(normalized_query, sources=sources)
    scored = rerank_documents_scored(normalized_query, retrieved_docs)  # all candidates

    # Answer gate. Both thresholds are unset by default -> behaves exactly as before.
    margin = _env_float("ROUTE_MARGIN")
    info = decide(scored, _env_float("ABSTAIN_MIN_SCORE"), margin)
    if info["decision"] == "ok" and margin is not None and info["runner_up"] and not sources:
        # clear winner document: answer only from it (automatic routing)
        scored = [(d, s) for d, s in scored if source_of(d) == info["top_source"]]

    k_env = int(os.getenv("RERANK_TOP_K", "6"))
    # If candidate pool is small (<= 15 chunks, e.g. 1-3 page documents/tickets),
    # pass all candidates to guarantee complete context coverage for all questions.
    # For larger document collections, take top k_env reranked chunks.
    if len(scored) <= 15:
        top = scored
    else:
        top = scored[:k_env]
    ranked_docs = [doc for doc, _ in top]

    if info["decision"] == "ok":
        context = build_context(ranked_docs)
        prompt = build_prompt(normalized_query, context)
        answer, model_used = generate_answer(prompt)
    else:  # no LLM call: saves quota and cannot hallucinate
        answer, model_used = abstain_message(info), "abstained-by-gate"

    return {
        "question": normalized_query,
        "answer": answer,
        "model": model_used,
        "contexts": [doc.page_content for doc in ranked_docs],
        "sources": [doc.metadata.get("source", "Unknown") for doc in ranked_docs],
        "rerank_scores": [round(float(score), 4) for _, score in top],
        "gate": info,
        "pipeline_stages": PIPELINE_STAGES,
    }
