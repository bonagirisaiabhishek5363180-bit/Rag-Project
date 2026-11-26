"""
Calibrate the answer gate WITHOUT any LLM calls (local retrieval + reranker only).

    python evaluation/calibrate_gate.py

For every golden question it runs STAIR retrieval + the cross-encoder and records
  top_score   best reranker score
  margin      best score of the top document minus best score of the runner-up document
  route_ok    does the top-scoring document match the question's gold source_doc?
and sweeps ABSTAIN_MIN_SCORE and ROUTE_MARGIN against evaluation/hand_labels.json:
how many known-WRONG answers each setting would turn into refusals, and how many
answerable questions it would also refuse (coverage lost).

Caveat: thresholds are tuned on the same 50 questions, so the result is optimistic.
Check the chosen values on new questions (add ~20 more) before trusting them.
"""
import csv
import json
import math
import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent
DATASET = BASE / "golden_dataset_50_disambiguated.jsonl"
if not DATASET.exists():
    DATASET = BASE / "golden_dataset_50.jsonl"
LABELS = BASE / "hand_labels.json"
OUT_CSV = BASE / "gate_calibration.csv"


def _norm(name):
    return os.path.basename(str(name).replace("\\", "/")).lower().strip().rstrip(".")


def sweep(rows, key, thresholds, abstain_if):
    """abstain_if(value, threshold) -> bool. Returns table rows."""
    wrong = [r for r in rows if r["wrong"]]
    right = [r for r in rows if not r["wrong"]]
    table = []
    for t in thresholds:
        caught = sum(1 for r in wrong if abstain_if(r[key], t))
        lost = sum(1 for r in right if abstain_if(r[key], t))
        table.append({"threshold": t, "wrong_caught": caught, "wrong_total": len(wrong),
                      "answerable_lost": lost, "answerable_total": len(right)})
    return table


def _print(title, table):
    print(f"\n{title}")
    print(f"{'threshold':>10} | {'wrong caught':>12} | {'answerable refused (coverage lost)':>34}")
    for t in table:
        print(f"{t['threshold']:>10.2f} | {t['wrong_caught']:>5}/{t['wrong_total']:<6} | "
              f"{t['answerable_lost']:>5}/{t['answerable_total']:<28}")


def main():
    sys.path.insert(0, str(ROOT))
    os.environ.setdefault("USE_STAIR", "1")
    from rag_pipe_line import rerank_documents_scored, retrieve_documents
    from retrieval.gate import decide

    wrong_ids = set(json.load(open(LABELS, encoding="utf-8"))["wrong"])
    records = [json.loads(l) for l in open(DATASET, encoding="utf-8") if l.strip()]

    rows = []
    for rec in records:
        docs = retrieve_documents(rec["question"])
        info = decide(rerank_documents_scored(rec["question"], docs))
        gold = _norm(rec["source_doc"])
        rows.append({
            "id": rec["id"], "question": rec["question"],
            "top_score": info["top_score"] if info["top_score"] is not None else -99.0,
            "margin": info["margin"] if info["margin"] is not None else math.inf,
            "top_source": _norm(info["top_source"]) if info["top_source"] else "",
            "gold_source": gold,
            "route_ok": bool(info["top_source"]) and _norm(info["top_source"]).startswith(gold),
            "wrong": rec["id"] in wrong_ids,
        })

    with open(OUT_CSV, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows({k: ("inf" if v == math.inf else v) for k, v in r.items()} for r in rows)

    print(f"{len(rows)} questions, {len(wrong_ids)} labelled wrong. Per-question table: {OUT_CSV.name}")
    print(f"Top document matches the gold document: {sum(r['route_ok'] for r in rows)}/{len(rows)}")
    bad = [r["id"] for r in rows if not r["route_ok"]]
    print("Top document differs from gold for:", bad)

    scores = sorted(r["top_score"] for r in rows)
    taus = sorted({round(scores[int(q * (len(scores) - 1))], 2) for q in (0.05, 0.1, 0.2, 0.3, 0.4, 0.5)})
    _print("ABSTAIN_MIN_SCORE sweep (abstain if top score < threshold)",
           sweep(rows, "top_score", taus, lambda v, t: v < t))
    _print("ROUTE_MARGIN sweep (abstain as 'ambiguous' if margin < threshold)",
           sweep(rows, "margin", [0.0, 0.5, 1.0, 2.0, 3.0, 4.0, 6.0], lambda v, t: v < t))
    print("\nPick the smallest setting that catches the wrong answers at an acceptable coverage loss,")
    print("then run with e.g.  set ROUTE_MARGIN=2.0   set ABSTAIN_MIN_SCORE=-3.0")


if __name__ == "__main__":
    main()
