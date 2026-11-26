"""
Held-out check with FROZEN gate settings. Do not re-tune after seeing the results.

  1. Write evaluation/heldout_questions.jsonl  (see heldout_questions_template.jsonl)
  2. python evaluation/run_heldout.py            -> runs them, writes heldout_review.csv
  3. Open heldout_review.csv, fill the `label` column with: correct | wrong | refused
        answerable question, right answer       -> correct
        answerable question, wrong/unsupported  -> wrong
        any question, system refused/abstained  -> refused
        UNANSWERABLE question, system answered  -> wrong   (it invented an answer)
  4. python evaluation/run_heldout.py --score    -> prints the table for your README
"""
import argparse
import csv
import json
import math
import os
import sys
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent
QUESTIONS = BASE / "heldout_questions.jsonl"
RAW = BASE / "heldout_results.json"
REVIEW = BASE / "heldout_review.csv"
FROZEN = {"USE_STAIR": "1", "GENERATOR": "gemini", "ROUTE_MARGIN": "3.5", "ABSTAIN_MIN_SCORE": "-3.0"}
LABELS = {"correct", "wrong", "refused"}
KINDS = {"answerable", "unanswerable"}


def wilson(k, n, z=1.96):
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def load_questions(path=QUESTIONS):
    rows = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    if not rows:
        raise SystemExit("heldout_questions.jsonl is empty")
    for r in rows:
        if any("<" in str(r.get(k, "")) for k in ("question", "golden_answer", "source_doc")):
            raise SystemExit(f"{r.get('id')}: still contains a <placeholder>; fill it in")
        if r.get("kind") not in KINDS:
            raise SystemExit(f"{r.get('id')}: kind must be answerable or unanswerable")
    return rows


def run_questions(rag_run, questions, existing=None):
    done = {r["id"]: r for r in (existing or []) if not r.get("error")}
    out = list(done.values())
    for q in questions:
        if q["id"] in done:
            continue
        try:
            res = rag_run(q["question"])
            rec = {"id": q["id"], "kind": q["kind"], "question": q["question"],
                   "golden_answer": q.get("golden_answer", ""), "source_doc": q.get("source_doc", ""),
                   "answer": res["answer"], "model": res["model"], "gate": res.get("gate", {}).get("decision"),
                   "sources": res.get("sources", []), "contexts": res.get("contexts", [])}
        except Exception as e:  # keep going; re-run later resumes failed ids
            rec = {"id": q["id"], "kind": q["kind"], "question": q["question"], "error": repr(e)}
        out.append(rec)
        print(q["id"], rec.get("gate") or rec.get("error", "")[:60])
    return sorted(out, key=lambda r: r["id"])


def write_review(results, path=REVIEW):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["id", "kind", "question", "golden_answer", "answer", "gate", "model", "label", "note"])
        for r in results:
            w.writerow([r["id"], r["kind"], r["question"], r.get("golden_answer", ""),
                        r.get("answer", r.get("error", "")), r.get("gate", ""), r.get("model", ""), "", ""])


def score(rows):
    """rows: dicts with kind + label. Returns dict of counts and a printable text."""
    for r in rows:
        if r["label"] not in LABELS:
            raise SystemExit(f"{r['id']}: label must be one of {sorted(LABELS)} (got {r['label']!r})")
    cnt = {k: Counter(r["label"] for r in rows if r["kind"] == k) for k in KINDS}
    a, u = cnt["answerable"], cnt["unanswerable"]
    na, nu = sum(a.values()), sum(u.values())
    wrong = a["wrong"] + u["wrong"]
    answered = a["correct"] + a["wrong"] + u["wrong"] + u["correct"]
    lo, hi = wilson(wrong, answered)
    ilo, ihi = wilson(u["wrong"], nu)
    lines = [
        "| Held-out (frozen gate) | n | correct | wrong | refused |", "|---|---|---|---|---|",
        f"| Answerable | {na} | {a['correct']} | {a['wrong']} | {a['refused']} |",
        f"| Unanswerable (not in docs) | {nu} | - | {u['wrong']} (invented) | {u['refused']} |",
        "",
        f"Coverage on answerable questions: {a['correct']}/{na}",
        f"Invented answers on unanswerable questions: {u['wrong']}/{nu} (95% CI {ilo:.3f}-{ihi:.3f})",
        f"Wrong among all answered: {wrong}/{answered} = {wrong / answered if answered else float('nan'):.3f} (95% CI {lo:.3f}-{hi:.3f})",
        "Target <= 0.07 " + ("established" if answered and hi <= 0.07 else "NOT established") + f" (upper bound {hi:.3f})",
    ]
    return {"wrong": wrong, "answered": answered, "ci": (lo, hi)}, "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--allow-override", action="store_true", help="run with settings different from the frozen ones")
    args = ap.parse_args()

    if args.score:
        rows = list(csv.DictReader(open(REVIEW, encoding="utf-8-sig")))
        for r in rows:
            r["label"] = r["label"].strip().lower()
        print(score(rows)[1])
        return

    sys.path.insert(0, str(ROOT))
    questions = load_questions()
    import rag_pipe_line  # loads .env (override=True), so check settings AFTER this import
    bad = {k: (os.environ.get(k), v) for k, v in FROZEN.items() if os.environ.get(k) != v}
    if bad and not args.allow_override:
        raise SystemExit("Settings differ from the frozen ones (env/.env actual vs frozen): "
                         f"{bad}\nFix .env or pass --allow-override (and say so in the README).")
    existing = json.load(open(RAW, encoding="utf-8")) if RAW.exists() else []
    results = run_questions(rag_pipe_line.rag_run, questions, existing)
    json.dump(results, open(RAW, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    write_review(results)
    errs = [r["id"] for r in results if r.get("error")]
    print("\nmodels:", dict(Counter(r.get("model") for r in results if not r.get("error"))))
    print("gate  :", dict(Counter(r.get("gate") for r in results if not r.get("error"))))
    print("errors:", errs or "none", "(re-run the same command to retry failed ids)" if errs else "")
    print(f"\nNow fill the `label` column in {REVIEW.name}, then run with --score")


if __name__ == "__main__":
    main()
