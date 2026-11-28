import re
from sentence_transformers import CrossEncoder

BOILERPLATE_QUERY_WORDS = {
    "rule", "rules", "refund", "cancel", "cancellation", "instruction", "instructions",
    "terms", "condition", "conditions", "helpline", "penalty", "id proof", "id",
    "complaint", "toll free", "faq"
}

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
        scores = self.model.predict([(input_query, d.page_content) for d in docs])
        ranked = list(zip(docs, (float(s) for s in scores)))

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

