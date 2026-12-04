"""Lightweight cloud embeddings via the Gemini Embeddings API (zero PyTorch)."""
from __future__ import annotations

from collections import OrderedDict
import math
import os
import threading
import time
from typing import List, Optional

from dotenv import load_dotenv

load_dotenv(override=False)

EMBED_DIM = 384
DEFAULT_GEMINI_EMBED_MODEL = "gemini-embedding-001"
_MAX_BATCH = 64
_QUERY_CACHE_SIZE = 128


class EmbeddingServiceError(RuntimeError):
    """Raised when document or query embeddings cannot be generated."""


def _normalize_vector(values) -> List[float]:
    vec = [float(x) for x in values]
    norm = math.sqrt(sum(x * x for x in vec))
    if norm > 0.0:
        return [x / norm for x in vec]
    return vec


def _is_retryable_embed_error(exc: Exception) -> bool:
    status = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if status in (408, 429, 500, 502, 503, 504):
        return True
    text = str(exc).lower()
    return any(tok in text for tok in ("429", "503", "rate limit", "quota", "timeout", "timed out", "unavailable"))


class GeminiEmbeddings:
    """Drop-in LangChain-compatible embeddings adapter backed by Google Gemini."""

    def __init__(self, model_name: Optional[str] = None, dimensions: int = EMBED_DIM):
        self.model_name = (
            model_name
            or os.getenv("GEMINI_EMBED_MODEL", DEFAULT_GEMINI_EMBED_MODEL).strip()
            or DEFAULT_GEMINI_EMBED_MODEL
        )
        self.dimensions = int(dimensions)
        self._cache: OrderedDict[tuple[str, str], List[float]] = OrderedDict()
        self._lock = threading.RLock()

    def _api_keys(self) -> List[str]:
        keys = []
        for name in ("GEMINI_API_KEY", "GEMINI_API_KEY_2"):
            val = (os.getenv(name) or "").strip()
            if val and val not in keys:
                keys.append(val)
        return keys

    def _timeout_ms(self) -> int:
        try:
            sec = float((os.getenv("GEN_TIMEOUT_S") or "30").strip())
        except ValueError:
            sec = 30.0
        return max(1000, int(sec * 1000))

    def _embed_batch(self, texts: List[str], task_type: str) -> List[List[float]]:
        if not texts:
            return []
        keys = self._api_keys()
        if not keys:
            raise EmbeddingServiceError("GEMINI_API_KEY is required for cloud embeddings.")

        from google import genai
        from google.genai import types

        config = types.EmbedContentConfig(
            output_dimensionality=self.dimensions,
            task_type=task_type,
        )
        timeout_ms = self._timeout_ms()
        last_error: Optional[Exception] = None

        for key in keys:
            try:
                client = genai.Client(
                    api_key=key,
                    http_options=types.HttpOptions(timeout=timeout_ms),
                )
            except TypeError:
                client = genai.Client(api_key=key)

            for attempt in range(2):
                try:
                    response = client.models.embed_content(
                        model=self.model_name,
                        contents=texts,
                        config=config,
                    )
                    vectors = getattr(response, "embeddings", None) or []
                    if len(vectors) != len(texts):
                        raise EmbeddingServiceError("Gemini returned an unexpected number of embeddings.")
                    return [_normalize_vector(item.values) for item in vectors]
                except Exception as exc:
                    last_error = exc
                    if attempt == 0 and _is_retryable_embed_error(exc):
                        time.sleep(0.8)
                        continue
                    break

        raise EmbeddingServiceError(
            f"All Gemini embedding attempts failed ({type(last_error).__name__ if last_error else 'unknown'})."
        )

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []

        results: List[Optional[List[float]]] = [None] * len(texts)
        non_empty_idx: List[int] = []
        non_empty_texts: List[str] = []

        for idx, raw in enumerate(texts):
            text = (raw or "").strip()
            if not text:
                results[idx] = [0.0] * self.dimensions
            else:
                non_empty_idx.append(idx)
                non_empty_texts.append(text[:8000])

        for start in range(0, len(non_empty_texts), _MAX_BATCH):
            batch_texts = non_empty_texts[start:start + _MAX_BATCH]
            batch_vecs = self._embed_batch(batch_texts, task_type="RETRIEVAL_DOCUMENT")
            for offset, vec in enumerate(batch_vecs):
                results[non_empty_idx[start + offset]] = vec

        return [v if v is not None else [0.0] * self.dimensions for v in results]

    def embed_query(self, text: str) -> List[float]:
        cleaned = (text or "").strip()[:8000]
        if not cleaned:
            return [0.0] * self.dimensions

        cache_key = (self.model_name, cleaned)
        with self._lock:
            cached = self._cache.get(cache_key)
            if cached is not None:
                self._cache.move_to_end(cache_key)
                return list(cached)

        vec = self._embed_batch([cleaned], task_type="RETRIEVAL_QUERY")[0]
        with self._lock:
            self._cache[cache_key] = vec
            if len(self._cache) > _QUERY_CACHE_SIZE:
                self._cache.popitem(last=False)
        return list(vec)


class OnnxMiniLMEmbeddings:
    """Zero-PyTorch sentence-transformers/all-MiniLM-L6-v2 embeddings via ONNX Runtime INT8."""

    _ONNX_CANDIDATES = (
        "onnx/model_quint8_avx2.onnx",
        "onnx/model_qint8_avx512.onnx",
        "onnx/model.onnx",
    )

    def __init__(self, repo_id: str = "sentence-transformers/all-MiniLM-L6-v2", dimensions: int = EMBED_DIM):
        self.repo_id = repo_id
        self.dimensions = int(dimensions)
        self._lock = threading.RLock()
        self._session = None
        self._tokenizer = None
        self._input_names: set[str] = set()
        self._cache: OrderedDict[str, List[float]] = OrderedDict()

    @staticmethod
    def _fetch_file(repo_id: str, filename: str) -> str:
        from huggingface_hub import hf_hub_download

        try:
            return hf_hub_download(repo_id, filename, local_files_only=True)
        except Exception:
            return hf_hub_download(repo_id, filename)

    def _ensure_loaded(self) -> None:
        with self._lock:
            if self._session is not None and self._tokenizer is not None:
                return
            import onnxruntime as ort
            from tokenizers import Tokenizer

            tok_path = self._fetch_file(self.repo_id, "tokenizer.json")
            tokenizer = Tokenizer.from_file(tok_path)
            tokenizer.enable_truncation(max_length=256)
            tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")

            so = ort.SessionOptions()
            so.intra_op_num_threads = 1
            so.inter_op_num_threads = 1
            so.enable_cpu_mem_arena = False
            so.enable_mem_pattern = False
            so.enable_mem_reuse = True

            last_exc: Optional[Exception] = None
            session = None
            for filename in self._ONNX_CANDIDATES:
                try:
                    onnx_path = self._fetch_file(self.repo_id, filename)
                    session = ort.InferenceSession(onnx_path, sess_options=so, providers=["CPUExecutionProvider"])
                    break
                except Exception as exc:
                    last_exc = exc
            if session is None:
                raise EmbeddingServiceError(
                    f"Could not initialize ONNX embedding model ({type(last_exc).__name__ if last_exc else 'unknown'})."
                )

            self._tokenizer = tokenizer
            self._session = session
            self._input_names = {inp.name for inp in session.get_inputs()}

    def _encode_batch(self, texts: List[str]) -> List[List[float]]:
        import numpy as np

        self._ensure_loaded()
        out_vecs: List[List[float]] = []
        micro_batch = 4
        for start in range(0, len(texts), micro_batch):
            chunk = [t[:4000] if t and t.strip() else " " for t in texts[start:start + micro_batch]]
            encoded = self._tokenizer.encode_batch(chunk)
            max_len = max(1, max(len(e.ids) for e in encoded))
            ids = np.zeros((len(encoded), max_len), dtype=np.int64)
            mask = np.zeros((len(encoded), max_len), dtype=np.int64)
            tt = np.zeros((len(encoded), max_len), dtype=np.int64)
            for row_idx, enc in enumerate(encoded):
                n = len(enc.ids)
                ids[row_idx, :n] = enc.ids
                mask[row_idx, :n] = enc.attention_mask
                tt[row_idx, :n] = enc.type_ids

            feeds = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self._input_names:
                feeds["token_type_ids"] = tt
            hidden = self._session.run(None, feeds)[0]
            mask_f = mask[..., None].astype(np.float32)
            pooled = (hidden * mask_f).sum(axis=1) / np.clip(mask_f.sum(axis=1), 1e-9, None)
            norms = np.linalg.norm(pooled, axis=1, keepdims=True)
            normalized = pooled / np.where(norms == 0.0, 1.0, norms)
            out_vecs.extend(normalized.astype(float).tolist())
        return out_vecs

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        return self._encode_batch(list(texts))

    def embed_query(self, text: str) -> List[float]:
        cleaned = (text or "").strip()
        if not cleaned:
            return [0.0] * self.dimensions
        with self._lock:
            cached = self._cache.get(cleaned)
            if cached is not None:
                self._cache.move_to_end(cleaned)
                return list(cached)
        vec = self._encode_batch([cleaned])[0]
        with self._lock:
            self._cache[cleaned] = vec
            if len(self._cache) > _QUERY_CACHE_SIZE:
                self._cache.popitem(last=False)
        return list(vec)


_DEFAULT_EMBEDDINGS = None
_EMBED_LOCK = threading.RLock()


def _onnx_available() -> bool:
    import importlib.util

    return (
        importlib.util.find_spec("onnxruntime") is not None
        and importlib.util.find_spec("tokenizers") is not None
        and importlib.util.find_spec("huggingface_hub") is not None
    )


def get_cloud_embeddings():
    global _DEFAULT_EMBEDDINGS
    with _EMBED_LOCK:
        if _DEFAULT_EMBEDDINGS is None:
            provider = (os.getenv("EMBED_PROVIDER") or "auto").strip().lower()
            if provider == "gemini":
                _DEFAULT_EMBEDDINGS = GeminiEmbeddings()
            elif provider == "onnx" or (provider == "auto" and _onnx_available()):
                _DEFAULT_EMBEDDINGS = OnnxMiniLMEmbeddings()
            else:
                _DEFAULT_EMBEDDINGS = GeminiEmbeddings()
        return _DEFAULT_EMBEDDINGS
