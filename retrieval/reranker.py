import re
from sentence_transformers import CrossEncoder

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


class Reranker:
    def __init__(self, model_name="cross-encoder/ms-marco-MiniLM-L-6-v2"):
        self.model_name = model_name
        self.model = CrossEncoder(self.model_name)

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
        raw = self.model.predict(pairs)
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

