"""
STAIR-inspired retrieval layer (structure-aware, no model fine-tuning).

  1. Score every leaf SECTION against the query (BM25 over section text +
     embedding similarity of section path/start, fused with RRF).
  2. Section-focused retrieval: vector + BM25 restricted to the top sections.
  3. Global hybrid retrieval: the existing merge_results() (unchanged).
  4. Merge + dedupe -> candidate pool -> existing cross-encoder reranker.

Index built lazily from ChromaDB. Chunks indexed before this change have no
section metadata; they fall back to one "legacy" section per source, so the
old index keeps working (re-index to get the real benefit).

Env knobs: STAIR_TOP_SECTIONS(3) STAIR_SECTION_VEC_K(6) STAIR_SECTION_BM25_K(6)
           STAIR_MAX_CANDIDATES(24)
"""
import math
import os
import re
import threading
from collections import defaultdict
from itertools import zip_longest

import numpy as np
from langchain_core.documents import Document
from rank_bm25 import BM25Okapi

from retrieval.gate import match_sources
from retrieval.merge import merge_results
import retrieval.vector_search as vs

TOP_SECTIONS = int(os.getenv("STAIR_TOP_SECTIONS", "3"))
SECTION_VEC_K = int(os.getenv("STAIR_SECTION_VEC_K", "6"))
SECTION_BM25_K = int(os.getenv("STAIR_SECTION_BM25_K", "6"))
MAX_CANDIDATES = int(os.getenv("STAIR_MAX_CANDIDATES", "24"))
RRF_K = 60

_WORD = re.compile(r"[a-z0-9]+")


def tokenize(text, compounds=False):
    """Lowercase word tokens, punctuation stripped, plural 's' folded.
    compounds=True also adds adjacent-word joins ("storm water" -> "stormwater")
    for documents, so queries written either way match."""
    toks = [t[:-1] if len(t) > 3 and t.endswith("s") else t for t in _WORD.findall(text.lower())]
    if compounds:
        toks = toks + [a + b for a, b in zip(toks, toks[1:])]
    return toks


def _rrf(rank_lists):
    scores = defaultdict(float)
    for ranks in rank_lists:
        for r, key in enumerate(ranks):
            scores[key] += 1.0 / (RRF_K + r + 1)
    return sorted(scores, key=scores.get, reverse=True)


def _embedder():
    emb = getattr(vs.vector_db, "embeddings", None) or getattr(vs.vector_db, "_embedding_function", None)
    if emb is None:
        if vs.is_pgvector_mode():
            from retrieval.embeddings import get_cloud_embeddings
            emb = get_cloud_embeddings()
        else:
            from langchain_huggingface import HuggingFaceEmbeddings
            emb = HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2")
    return emb


class _Index:
    def __init__(self):
        data = vs.vector_db.get(include=["documents", "metadatas"])
        self.texts = data["documents"] or []
        self.metas = [m or {} for m in (data["metadatas"] or [])]
        self.sections = {}  # sid -> dict(path, source, legacy, idxs)
        for i, meta in enumerate(self.metas):
            sid = meta.get("section_id")
            legacy = sid is None
            if legacy:
                sid = f"{meta.get('source', 'unknown')}::legacy"
            sec = self.sections.setdefault(sid, {
                "path": meta.get("section_path") or os.path.basename(str(meta.get("source", "unknown"))),
                "source": meta.get("source"), "legacy": legacy, "idxs": []})
            sec["idxs"].append(i)
        self.sids = list(self.sections)
        self.chunk_sid = {}
        for sid, sec in self.sections.items():
            for i in sec["idxs"]:
                self.chunk_sid[i] = sid

        # chunk-level BM25 (own tokenizer: punctuation-safe, plural/compound aware)
        self.chunk_bm25 = BM25Okapi([tokenize(t, True) for t in self.texts]) if self.texts else None
        # section-level BM25 + embeddings
        sec_texts = [sec["path"] + " " + " ".join(self.texts[i] for i in sec["idxs"])
                     for sec in self.sections.values()]
        self.sec_bm25 = BM25Okapi([tokenize(t, True) for t in sec_texts]) if sec_texts else None
        heads = [sec["path"] + " " + sec_text[:800] for sec, sec_text in zip(self.sections.values(), sec_texts)]
        emb = _embedder()
        vecs = np.array(emb.embed_documents(heads), dtype="float32") if heads else np.zeros((0, 1))
        norms = np.linalg.norm(vecs, axis=1, keepdims=True) if len(vecs) else vecs
        self.sec_vecs = vecs / np.where(norms == 0, 1, norms) if len(vecs) else vecs
        self.n_legacy = sum(s["legacy"] for s in self.sections.values())


_INDEXES = {}
_INDEX_LOCK = threading.RLock()


def get_index(refresh=False):
    key = vs.current_store_key()
    with _INDEX_LOCK:
        if key not in _INDEXES or refresh:
            _INDEXES[key] = _Index()
        index = _INDEXES[key]
    if index.n_legacy:
        print(f"[STAIR] {index.n_legacy} source(s) have no section metadata; "
              "re-index with STRUCTURE_AWARE=1 for the full effect.")
    return index


def select_sections(query, idx=None, top_n=TOP_SECTIONS, allowed_sids=None):
    """Return the ids of the most relevant leaf sections for the query
    (optionally only among allowed_sids, used for document scoping)."""
    idx = idx or get_index()
    if not idx.sids:
        return []
    bm = idx.sec_bm25.get_scores(tokenize(query))
    qv = np.array(_embedder().embed_query(query), dtype="float32")
    qv = qv / (np.linalg.norm(qv) or 1.0)
    sims = idx.sec_vecs @ qv
    ok = lambda sid: allowed_sids is None or sid in allowed_sids
    bm_rank = [idx.sids[i] for i in np.argsort(-bm) if ok(idx.sids[i])]
    vec_rank = [idx.sids[i] for i in np.argsort(-sims) if ok(idx.sids[i])]
    return _rrf([bm_rank, vec_rank])[:top_n]


def _resolve_scope(idx, sources):
    known = sorted({sec["source"] for sec in idx.sections.values() if sec["source"]})
    allowed_sources = match_sources(sources, known)
    if not allowed_sources:
        raise ValueError(f"No indexed source matches {sources!r}. Indexed: {known}")
    allowed_sids = {sid for sid, sec in idx.sections.items() if sec["source"] in allowed_sources}
    return allowed_sources, allowed_sids


def _scoped_global(query, idx, allowed_sources, qv):
    """Global hybrid retrieval restricted to the given sources (replaces
    merge_results, which cannot be filtered)."""
    flt = ({"source": allowed_sources[0]} if len(allowed_sources) == 1
           else {"source": {"$in": list(allowed_sources)}})
    docs = []
    for d in vs.vector_db.similarity_search_by_vector(qv, k=3, filter=flt):
        d.metadata = {**d.metadata, "stair_origin": "scoped_vec"}
        docs.append(d)
    allowed = {i for i, m in enumerate(idx.metas) if m.get("source") in allowed_sources}
    scores = idx.chunk_bm25.get_scores(tokenize(query))
    ranked = [i for i in np.argsort(-scores) if i in allowed][:3]
    return docs + [_as_doc(idx, int(i), "scoped_bm25") for i in ranked]


def _as_doc(idx, i, origin):
    meta = dict(idx.metas[i])
    meta["stair_origin"] = origin
    return Document(page_content=idx.texts[i], metadata=meta)


def stair_retrieve(query, sources=None):
    """sources: optional document names to restrict retrieval to (e.g. ["OS.pptx"])."""
    idx = get_index()
    allowed_sources = allowed_sids = None
    if sources:
        allowed_sources, allowed_sids = _resolve_scope(idx, sources)
    sids = select_sections(query, idx, allowed_sids=allowed_sids)
    qv = _embedder().embed_query(query)

    section_docs = []
    if sids:
        per = max(2, math.ceil(SECTION_VEC_K / len(sids)))
        for sid in sids:
            sec = idx.sections[sid]
            flt = {"source": sec["source"]} if sec["legacy"] else {"section_id": sid}
            for d in vs.vector_db.similarity_search_by_vector(qv, k=per, filter=flt):
                d.metadata = {**d.metadata, "stair_origin": "section_vec"}
                section_docs.append(d)
        allowed = {i for sid in sids for i in idx.sections[sid]["idxs"]}
        scores = idx.chunk_bm25.get_scores(tokenize(query))
        ranked = [i for i in np.argsort(-scores) if i in allowed][:SECTION_BM25_K]
        section_docs += [_as_doc(idx, int(i), "section_bm25") for i in ranked]

    if allowed_sources is None:
        global_docs = merge_results(query)  # existing hybrid, unchanged
    else:
        global_docs = _scoped_global(query, idx, allowed_sources, qv)

    return build_pool(section_docs, global_docs, MAX_CANDIDATES)


def build_pool(section_docs, global_docs, cap):
    """Dedupe and INTERLEAVE section-focused and global candidates before capping.
    The old pool was section_docs + global_docs truncated to 16: up to 12 section candidates
    came first, so most global hybrid hits (often the right chunk when section selection
    picked the wrong section) were cut before the reranker ever saw them."""
    pool, seen = [], set()
    for pair in zip_longest(section_docs, global_docs):
        for d in pair:
            if d is None or d.page_content in seen:
                continue
            seen.add(d.page_content)
            pool.append(d)
    return pool[:cap]
