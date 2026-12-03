import re
import threading

from rank_bm25 import BM25Okapi
from langchain_core.documents import Document

_WORD = re.compile(r"[a-z0-9]+")


def tokenize(text):
    """Lowercase word tokens with punctuation stripped and plural 's' folded.
    (The old `.lower().split()` kept punctuation, so "OS?" never matched "os".)"""
    return [t[:-1] if len(t) > 3 and t.endswith("s") else t for t in _WORD.findall(str(text).lower())]


def _build(store):
    """Returns (documents, metadata, bm25) with documents/metadata ALIGNED to the
    BM25 corpus. Previously empty documents were dropped from the corpus but not
    from `documents`/`metadata`, so every index after an empty chunk pointed at the
    wrong chunk."""
    data = store.get() if store else {}
    raw_docs = (data.get("documents") or []) if data else []
    raw_meta = (data.get("metadatas") or []) if data else []
    docs, metas = [], []
    for i, text in enumerate(raw_docs):
        if text and text.strip():
            docs.append(text)
            metas.append((raw_meta[i] if i < len(raw_meta) else None) or {})
    tokenized = [tokenize(t) for t in docs]
    bm = BM25Okapi(tokenized) if tokenized else None
    return docs, metas, bm


_cache = {}
_cache_lock = threading.RLock()


def _ensure_loaded():
    import retrieval.vector_search as vs
    key = vs.current_store_key()
    with _cache_lock:
        if key not in _cache:
            _cache[key] = _build(vs.vector_db)
        return _cache[key]


def refresh_bm25():
    """Reloads BM25 index after new documents are ingested into vector_db."""
    import retrieval.vector_search as vs
    try:
        vdb = vs.refresh_vector_db()
    except Exception:
        vdb = vs.vector_db
    entry = _build(vdb)
    with _cache_lock:
        _cache[vs.current_store_key()] = entry
    return entry[2]


def bm25_search(query, top_n=8):
    documents, metadata, bm25 = _ensure_loaded()
    if not bm25 or not documents:
        return []
    tokenized_query = tokenize(query)
    if not tokenized_query:
        return []
    doc_scores = bm25.get_scores(tokenized_query)
    top_n_indices = sorted(range(len(doc_scores)), key=lambda i: doc_scores[i], reverse=True)[:top_n]
    return [Document(page_content=documents[i], metadata=dict(metadata[i]))
            for i in top_n_indices]
