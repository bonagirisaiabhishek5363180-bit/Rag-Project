import importlib.util
import os
import re

import numpy as np

BOILERPLATE_QUERY_WORDS = {
    "rule", "rules", "refund", "cancel", "cancellation", "instruction", "instructions",
    "terms", "condition", "conditions", "helpline", "penalty", "id proof", "id",
    "complaint", "toll free", "faq"
}

_HEADER = re.compile(r"^(\[[^\]\n]{1,300}\])\n")


def passage_windows(text, size=None, overlap=None):
    """Overlapping windows of a chunk, each prefixed with the chunk's [doc | section] header.
    Short chunks are returned unchanged (one window)."""
    import os
    size = size or int(os.getenv("RERANK_WINDOW_CHARS", "700"))
    overlap = overlap if overlap is not None else int(os.getenv("RERANK_WINDOW_OVERLAP", "200"))
    text = text or ""
    if len(text) <= size + overlap:
        return [text]
    m = _HEADER.match(text)
    header, body = (m.group(1) + "\n", text[m.end():]) if m else ("", text)
    out, start, step = [], 0, max(1, size - overlap)
    while start < len(body):
        piece = body[start:start + size]
        if start > 0 and " " in piece[:40]:
            piece = piece[piece.index(" ") + 1:]  # do not start mid-word
        out.append(header + piece)
        if start + size >= len(body):
            break
        start += step
    return out


_WORD = re.compile(r"[a-z0-9]+")
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "how",
    "in", "is", "it", "of", "on", "or", "that", "the", "this", "to", "what",
    "when", "where", "which", "who", "why", "with",
}


def _onnx_available() -> bool:
    return (
        importlib.util.find_spec("onnxruntime") is not None
        and importlib.util.find_spec("tokenizers") is not None
        and importlib.util.find_spec("huggingface_hub") is not None
    )


def _rerank_mode() -> str:
    mode = (os.getenv("RERANK_MODE") or "auto").strip().lower()
    if mode in ("lite", "cloud"):
        return "lite"
    if mode == "onnx":
        return "onnx"
    if mode == "local":
        return "local"
    if (os.getenv("APP_ENV") or "").strip().lower() == "production" or (
        os.getenv("RAG_VECTOR_STORE") or "auto"
    ).strip().lower() in ("pgvector", "neon", "postgres"):
        return "onnx" if _onnx_available() else "lite"
    if importlib.util.find_spec("sentence_transformers") is not None:
        return "local"
    return "onnx" if _onnx_available() else "lite"


class OnnxCrossEncoder:
    """Zero-PyTorch cross-encoder/ms-marco-MiniLM-L-6-v2 reranker via ONNX Runtime INT8."""

    _ONNX_CANDIDATES = (
        "onnx/model_quint8_avx2.onnx",
        "onnx/model_qint8_avx512.onnx",
        "onnx/model.onnx",
    )

    def __init__(self, repo_id: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"):
        self.repo_id = repo_id
        self._session = None
        self._tokenizer = None
        self._input_names: set[str] = set()

    @staticmethod
    def _fetch_file(repo_id: str, filename: str) -> str:
        from huggingface_hub import hf_hub_download

        try:
            return hf_hub_download(repo_id, filename, local_files_only=True)
        except Exception:
            return hf_hub_download(repo_id, filename)

    def _ensure_loaded(self) -> None:
        if self._session is not None and self._tokenizer is not None:
            return
        import onnxruntime as ort
        from tokenizers import Tokenizer

        tok_path = self._fetch_file(self.repo_id, "tokenizer.json")
        tokenizer = Tokenizer.from_file(tok_path)
        tokenizer.enable_truncation(max_length=512)
        tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")

        so = ort.SessionOptions()
        so.intra_op_num_threads = 1
        so.inter_op_num_threads = 1
        so.enable_cpu_mem_arena = False
        so.enable_mem_pattern = False
        so.enable_mem_reuse = True

        last_exc = None
        session = None
        for filename in self._ONNX_CANDIDATES:
            try:
                onnx_path = self._fetch_file(self.repo_id, filename)
                session = ort.InferenceSession(onnx_path, sess_options=so, providers=["CPUExecutionProvider"])
                break
            except Exception as exc:
                last_exc = exc
        if session is None:
            raise RuntimeError(
                f"Could not load ONNX CrossEncoder ({type(last_exc).__name__ if last_exc else 'unknown'})."
            )

        self._tokenizer = tokenizer
        self._session = session
        self._input_names = {inp.name for inp in session.get_inputs()}

    def predict(self, pairs: list[tuple[str, str]]) -> list[float]:
        if not pairs:
            return []
        self._ensure_loaded()
        scores: list[float] = []
        micro_batch = 1
        for start in range(0, len(pairs), micro_batch):
            batch = pairs[start:start + micro_batch]
            encoded = self._tokenizer.encode_batch(batch)
            max_len = max(1, max(len(e.ids) for e in encoded))
            ids = np.zeros((len(encoded), max_len), dtype=np.int64)
            mask = np.zeros((len(encoded), max_len), dtype=np.int64)
            tt = np.zeros((len(encoded), max_len), dtype=np.int64)
            for idx, enc in enumerate(encoded):
                n = len(enc.ids)
                ids[idx, :n] = enc.ids
                mask[idx, :n] = enc.attention_mask
                tt[idx, :n] = enc.type_ids
            feeds = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self._input_names:
                feeds["token_type_ids"] = tt
            logits = self._session.run(None, feeds)[0].reshape(-1)
            scores.extend(float(x) for x in logits)
        return scores


def _content_terms(text: str) -> list[str]:
    tokens = []
    for tok in _WORD.findall((text or "").lower()):
        if len(tok) > 3 and tok.endswith("s"):
            tok = tok[:-1]
        if tok not in _STOPWORDS:
            tokens.append(tok)
    return tokens


def _lexical_score(query: str, window_text: str) -> float:
    q_terms = _content_terms(query)
    if not q_terms:
        return 0.0
    w_terms = set(_content_terms(window_text))
    if not w_terms:
        return 0.0
    uniq_q = set(q_terms)
    coverage = sum(1 for t in uniq_q if t in w_terms) / len(uniq_q)
    lower_w = (window_text or "").lower()
    lower_q = " ".join(q_terms)
    phrase_bonus = 0.15 if len(q_terms) >= 2 and lower_q in lower_w else 0.0
    return min(1.0, coverage + phrase_bonus)


def _lite_predict(input_query: str, windows: list[str]) -> list[float]:
    if not windows:
        return []
    lex_scores = [_lexical_score(input_query, w) for w in windows]

    has_key = bool((os.getenv("GEMINI_API_KEY") or "").strip() or (os.getenv("GEMINI_API_KEY_2") or "").strip())
    in_test = bool(os.getenv("PYTEST_CURRENT_TEST")) or (os.getenv("APP_ENV") or "").strip().lower() == "test"
    if has_key and not in_test:
        try:
            from retrieval.embeddings import GeminiEmbeddings

            embedder = GeminiEmbeddings()
            qv = np.array(embedder.embed_query(input_query), dtype="float32")
            w_vecs = np.array(embedder.embed_documents(windows), dtype="float32")
            sims = w_vecs @ qv
            scores = []
            for sim, lex in zip(sims, lex_scores):
                logit_like = (float(sim) - 0.70) * 65.0 + float(lex) * 5.0
                scores.append(max(-15.0, min(12.0, logit_like)))
            return scores
        except Exception:
            pass

    return [max(-15.0, min(12.0, (lex - 0.35) * 20.0)) for lex in lex_scores]


class Reranker:
    def __init__(self, model_name="cross-encoder/ms-marco-MiniLM-L-6-v2", mode=None):
        self.model_name = model_name
        self.mode = mode or _rerank_mode()
        self.model = None
        if self.mode == "local":
            from sentence_transformers import CrossEncoder

            self.model = CrossEncoder(self.model_name)
        elif self.mode == "onnx":
            self.model = OnnxCrossEncoder(self.model_name)

    def __call__(self, input_query, retrived_docs, top_k=3):
        scored = self.rerank_scored(input_query, retrived_docs, top_k=top_k)
        return [doc for doc, _ in scored]

    def rerank_scored(self, input_query, docs, top_k=None):
        """Same ranking as __call__ but keeps the scores: [(doc, float)] best-first
        (all candidates when top_k is None). Scores include the boilerplate penalty."""
        triples = self.rerank_scored_with_raw(input_query, docs, top_k=top_k)
        return [(d, s) for d, s, _ in triples]

    def rerank_scored_with_raw(self, input_query, docs, top_k=None):
        """[(doc, ranking_score, raw_cross_encoder_score)] best-first.
        ranking_score has the boilerplate penalty applied (used for ORDER);
        raw score is the cross-encoder relevance (used by the answer GATE, so a
        relevant syllabus/terms chunk is not refused just because it was demoted)."""
        if not docs:
            return []
        # Max-passage scoring: long chunks are scored in overlapping windows and keep their
        # best window. Scoring a whole chunk let noise at its start (a table of contents before
        # an abstract) bury the one relevant paragraph, and the cross-encoder reads only ~512
        # tokens, so text near the end of a 2,200-char section was never seen at all.
        pairs, owner = [], []
        for i, d in enumerate(docs):
            for w in passage_windows(d.page_content):
                pairs.append((input_query, w))
                owner.append(i)
        raw = self.model.predict(pairs) if self.model is not None else _lite_predict(input_query, [p[1] for p in pairs])
        best = [float("-inf")] * len(docs)
        for i, s in zip(owner, raw):
            best[i] = max(best[i], float(s))
        ranked = list(zip(docs, best))

        # Check if query asks for boilerplate / rules / instructions
        q_words = set(re.findall(r"[a-z0-9]+", input_query.lower()))
        asks_for_boilerplate = bool(q_words & BOILERPLATE_QUERY_WORDS)

        adjusted = []
        for d, s in ranked:
            meta = getattr(d, "metadata", {}) or {}
            is_bp = meta.get("is_boilerplate", False)
            if not is_bp:
                path = meta.get("section_path", "").lower()
                is_bp = any(b in path for b in ("instruction", "terms", "condition", "refund", "helpline", "disclaimer", "cancellation"))

            if is_bp and not asks_for_boilerplate:
                adjusted.append((d, s - 3.0, s))
            else:
                adjusted.append((d, s, s))

        adjusted.sort(key=lambda x: x[1], reverse=True)
        return adjusted if top_k is None else adjusted[:top_k]

