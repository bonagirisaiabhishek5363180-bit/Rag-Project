"""
Answer gate: decide, from reranker scores, whether to answer or abstain.

Pure functions (no models), driven by two optional env thresholds that are OFF
until you calibrate them with evaluation/calibrate_gate.py:

  ABSTAIN_MIN_SCORE  abstain when the best chunk's cross-encoder score is below this
  ROUTE_MARGIN       if the best chunk of the top document beats the best chunk of
                     the runner-up document by at least this much -> answer from the
                     top document only (routing); otherwise -> "ambiguous", abstain
                     and ask which document is meant

Why both: a wrong-document answer is usually NOT low-confidence (the wrong chunk is
relevant to the words of the question), so a score floor alone will not catch it;
the cross-document margin is the signal for that case.
"""
import math
import os


def source_of(doc) -> str:
    return str(doc.metadata.get("source", "unknown"))


def _norm(name) -> str:
    return os.path.basename(str(name).replace("\\", "/")).lower().strip().rstrip(".")


def match_sources(names, known):
    """Map user-facing names ('OS.pptx', 'DOC-20260729-WA0002.') to indexed source paths."""
    out = []
    for name in names or []:
        n = _norm(name)
        hits = [k for k in known if _norm(k) == n] or [
            k for k in known if _norm(k).startswith(n) or n in _norm(k)
        ]
        out += [h for h in hits if h not in out]
    return out


def best_by_source(scored):
    best = {}
    for doc, score in scored:
        s = source_of(doc)
        if s not in best or score > best[s]:
            best[s] = score
    return best


def decide(scored, min_score=None, margin=None):
    """scored: [(doc, score)] sorted best-first (all candidates).
    Returns dict(decision in ok|low_score|ambiguous|empty, top_score, top_source,
    runner_up, margin)."""
    if not scored:
        return {"decision": "empty", "top_score": None, "top_source": None,
                "runner_up": None, "margin": None}
    best = best_by_source(scored)
    ranked = sorted(best.items(), key=lambda kv: kv[1], reverse=True)
    top_source, top_score = ranked[0]
    runner_up, gap = (None, math.inf)
    if len(ranked) > 1:
        runner_up, gap = ranked[1][0], top_score - ranked[1][1]
    decision = "ok"
    if min_score is not None and top_score < min_score:
        decision = "low_score"
    elif margin is not None and runner_up is not None and gap < margin:
        decision = "ambiguous"
    return {"decision": decision, "top_score": float(top_score), "top_source": top_source,
            "runner_up": runner_up, "margin": None if gap == math.inf else float(gap)}


def abstain_message(info) -> str:
    # must keep this prefix: compare_ragas.py counts refusals by it
    text = "I could not find enough information in the provided documents to answer this question confidently."
    if info.get("decision") == "ambiguous":
        names = [_norm(info["top_source"]), _norm(info["runner_up"])]
        text += f" Your question matches more than one document ({names[0]}, {names[1]}); please say which one you mean."
    return text
