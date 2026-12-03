"""
Before/after comparison: baseline (hybrid) vs STAIR, same 50-question dataset.

    python evaluation/compare_ragas.py                 # hybrid vs stair
    python evaluation/compare_ragas.py hybrid stair

Reports the four Ragas metrics plus what Ragas hides:
  * refusal rate ("I could not find enough information...")
  * answered-only faithfulness and hallucination (1 - faithfulness), because a
    refusal has no claims and gets a noisy 0/1 faithfulness
  * per-source-document breakdown
  * a matched-judge subset (records scored by the same evaluator in both runs)
Writes evaluation/comparison_<before>_vs_<after>.md
"""
import json
import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
METRICS = ["faithfulness", "answer_relevancy", "context_precision", "context_recall"]
REFUSAL = "I could not find enough information"
TARGET_HALLUCINATION = 0.07


def load(variant):
    rows = json.load(open(BASE / f"ragas_results_{variant}.json", encoding="utf-8"))
    return {r["id"]: r for r in rows if all(isinstance(r.get(m), (int, float)) for m in METRICS)}


def gold():
    out = {}
    dataset_name = os.getenv("GOLDEN_DATASET", "golden_dataset_50_disambiguated.jsonl")
    for line in open(BASE / dataset_name, encoding="utf-8"):
        if line.strip():
            g = json.loads(line)
            out[g["id"]] = g
    return out


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else float("nan")


def stats(rows):
    rows = list(rows)
    answered = [r for r in rows if not r["response"].startswith(REFUSAL)]
    s = {m: mean(r[m] for r in rows) for m in METRICS}
    s["n"] = len(rows)
    s["refusal_rate"] = 1 - len(answered) / len(rows) if rows else float("nan")
    s["faith_answered"] = mean(r["faithfulness"] for r in answered)
    s["halluc_answered"] = 1 - s["faith_answered"]
    s["halluc_overall"] = 1 - s["faithfulness"]
    return s


def fmt(x):
    return "n/a" if x != x else f"{x:.3f}"


def table(title, a, b, la, lb):
    keys = METRICS + ["refusal_rate", "faith_answered", "halluc_answered", "halluc_overall"]
    out = [f"### {title}  (n={a['n']} vs {b['n']})", "",
           f"| metric | {la} | {lb} | delta |", "|---|---|---|---|"]
    for k in keys:
        d = b[k] - a[k]
        out.append(f"| {k} | {fmt(a[k])} | {fmt(b[k])} | {d:+.3f} |")
    return "\n".join(out)


def main():
    la, lb = (sys.argv[1], sys.argv[2]) if len(sys.argv) >= 3 else ("hybrid", "stair")
    A, B = load(la), load(lb)
    G = gold()
    common = sorted(set(A) & set(B))
    parts = [table("All matched records", stats(A[i] for i in common),
                   stats(B[i] for i in common), la, lb)]

    same_judge = [i for i in common if A[i].get("provider") == B[i].get("provider")]
    if same_judge and len(same_judge) != len(common):
        parts.append(table("Same-judge subset", stats(A[i] for i in same_judge),
                           stats(B[i] for i in same_judge), la, lb))

    docs = sorted({G[i]["source_doc"] for i in common if i in G})
    for d in docs:
        ids = [i for i in common if i in G and G[i]["source_doc"] == d]
        parts.append(table(f"Source: {d}", stats(A[i] for i in ids), stats(B[i] for i in ids), la, lb))

    sb = stats(B[i] for i in common)
    verdict = (f"Target hallucination <= {TARGET_HALLUCINATION}: "
               f"answered-only = {sb['halluc_answered']:.3f}, overall = {sb['halluc_overall']:.3f} "
               f"({'MET' if sb['halluc_answered'] <= TARGET_HALLUCINATION else 'not met'} on answered-only)")
    text = "\n\n".join(parts) + "\n\n" + verdict + "\n"
    out = BASE / f"comparison_{la}_vs_{lb}.md"
    out.write_text(text, encoding="utf-8")
    print(text)
    print("saved:", out)


if __name__ == "__main__":
    main()
