"""
Before/after comparison of the answer-generation fix, same retriever, same generator, same data.

    python evaluation/compare_answer_fix.py                 # both configs, all datasets
    python evaluation/compare_answer_fix.py --limit 10      # quick smoke run
    python evaluation/compare_answer_fix.py --only after

"before" reproduces the pre-audit behaviour through env switches only (old prompt qa_2, top-3
excerpts, ambiguous -> abstain, gate on penalised scores, no second look). "after" is the new
default. Both runs use whatever GENERATOR / keys / USE_STAIR your .env sets, so the generator is
held constant.

Datasets: golden_dataset_50_disambiguated (answerable), held_out_dataset_20 (10 answerable +
10 unanswerable), hard_near_miss_questions (10 unanswerable, high vocabulary overlap).

Metrics (all automatic, reproducible):
  answerable_refusal_rate     refused although the question is answerable (unnecessary refusals)
  unanswerable_abstain_rate   correctly refused unanswerable questions
  unanswerable_answered       answered an unanswerable question (= hallucination proxy)
  invalid_citation_rate       answers citing an excerpt number that does not exist
  unsupported_number_rate     answers containing a number that appears in no excerpt
  mean_support_score          lexical claim-support score of answered questions
  golden_token_recall         share of golden-answer content words present in the answer (accuracy proxy)
  fallback_rate               answers produced by a provider other than the first attempted
  latency p50 / p95 (ms)

Automatic metrics are proxies. The script also writes evaluation/answer_fix_review.csv with both
answers side by side: label `correct` / `partial` / `wrong` / `refused` by hand for the real
accuracy and hallucination numbers.
"""
import argparse
import csv
import json
import os
import statistics
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
load_dotenv(override=False)  # real environment variables (and the test suite's safe DB URL) win over .env

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE.parent))

CONFIGS = {
    "before": {"PROMPT_FILE": "prompts/qa_2_basic_prompt.yaml", "RERANK_TOP_K": "3",
               "GATE_AMBIGUOUS_ACTION": "abstain", "GATE_SCORE": "ranked", "REFUSAL_RETRY": "0",
               "VERIFY_STRICT": "0", "ANCHOR_CHECK": "0", "VERIFY_LLM": "0", "LIST_CONTINUATION": "0"},
    "after": {"PROMPT_FILE": "prompts/qa_4_grounded_reasoning.yaml", "RERANK_TOP_K": "8",
              "GATE_AMBIGUOUS_ACTION": "answer", "GATE_SCORE": "raw", "REFUSAL_RETRY": "1",
              "VERIFY_STRICT": "0", "ANCHOR_CHECK": "1", "VERIFY_LLM": "1", "LIST_CONTINUATION": "1"},
}


def load_questions(limit=None):
    rows = []
    for line in open(BASE / "golden_dataset_50_disambiguated.jsonl", encoding="utf-8"):
        if line.strip():
            g = json.loads(line)
            rows.append({"id": g["id"], "set": "golden50", "question": g["question"],
                         "answerable": True, "golden": g["golden_answer"]})
    for line in open(BASE / "held_out_dataset_20.jsonl", encoding="utf-8"):
        if line.strip():
            g = json.loads(line)
            rows.append({"id": g["id"], "set": "heldout20", "question": g["question"],
                         "answerable": bool(g.get("is_answerable")), "golden": g.get("golden_answer", "")})
    for line in open(BASE / "hard_near_miss_questions.jsonl", encoding="utf-8"):
        if line.strip():
            g = json.loads(line)
            rows.append({"id": g["id"], "set": "nearmiss10", "question": g["question"],
                         "answerable": False, "golden": ""})
    return rows[:limit] if limit else rows


def run_config(name, questions, pause):
    os.environ.update(CONFIGS[name])
    import rag_pipe_line as rp
    rp.PROMPT_TEMPLATE = rp.load_prompt_template()
    out = []
    for i, q in enumerate(questions, 1):
        t = time.perf_counter()
        try:
            res = rp.rag_run(q["question"])
            err = None
        except Exception as e:  # recorded, never hidden
            res, err = {}, type(e).__name__
        rec = {**q, "config": name, "answer": res.get("answer", ""), "model": res.get("model", ""),
               "gate": (res.get("gate") or {}).get("action"), "verification": res.get("verification") or {},
               "trace": res.get("generation_trace") or [], "contexts": res.get("contexts") or [],
               "latency_ms": (time.perf_counter() - t) * 1000, "error": err}
        out.append(rec)
        print(f"[{name}] {i}/{len(questions)} {q['id']}: {'ERROR ' + err if err else rec['answer'][:70]!r}")
        time.sleep(pause)
    return out


def summarize(records):
    from retrieval.verify import _content_words, is_refusal, verify_answer
    ans = [r for r in records if r["answerable"] and not r["error"]]
    una = [r for r in records if not r["answerable"] and not r["error"]]
    answered = [r for r in records if not r["error"] and not is_refusal(r["answer"])]

    def rate(xs, pred):
        return round(sum(1 for x in xs if pred(x)) / len(xs), 3) if xs else None

    def ver(r):
        return verify_answer(r["answer"], r["contexts"])

    lat = sorted(r["latency_ms"] for r in records if not r["error"])
    recall = []
    for r in ans:
        g = _content_words(r["golden"])
        if g and not is_refusal(r["answer"]):
            recall.append(len(g & _content_words(r["answer"])) / len(g))
        elif g:
            recall.append(0.0)
    return {
        "n": len(records), "errors": sum(1 for r in records if r["error"]),
        "answerable_n": len(ans), "unanswerable_n": len(una),
        "answerable_refusal_rate": rate(ans, lambda r: is_refusal(r["answer"])),
        "unanswerable_abstain_rate": rate(una, lambda r: is_refusal(r["answer"])),
        "unanswerable_answered": sum(1 for r in una if not is_refusal(r["answer"])),
        "invalid_citation_rate": rate(answered, lambda r: bool(ver(r)["invalid_citations"])),
        "unsupported_number_rate": rate(answered, lambda r: bool(ver(r)["unsupported_numbers"])),
        "mean_support_score": round(statistics.mean(ver(r)["support_score"] for r in answered), 3) if answered else None,
        "golden_token_recall": round(statistics.mean(recall), 3) if recall else None,
        "fallback_rate": rate(answered, lambda r: len([t for t in r["trace"] if "provider" in t]) > 1),
        "latency_p50_ms": round(lat[len(lat) // 2], 1) if lat else None,
        "latency_p95_ms": round(lat[min(len(lat) - 1, int(round(0.95 * (len(lat) - 1))))], 1) if lat else None,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    ap.add_argument("--only", choices=list(CONFIGS))
    ap.add_argument("--pause", type=float, default=float(os.getenv("EVAL_PAUSE_S", "1.0")))
    args = ap.parse_args()
    questions = load_questions(args.limit)
    if args.limit:
        print(f"WARNING: --limit {args.limit}: smoke run only, not a valid before/after measurement")
    names = [args.only] if args.only else list(CONFIGS)
    results = {n: run_config(n, questions, args.pause) for n in names}

    summary = {n: summarize(r) for n, r in results.items()}
    (BASE / "answer_fix_results.json").write_text(json.dumps(
        {"summary": summary, "records": {n: [{k: v for k, v in r.items() if k != "contexts"} for r in rs]
                                         for n, rs in results.items()}}, indent=2), encoding="utf-8")
    with open(BASE / "answer_fix_review.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "set", "answerable", "question", "golden"] + [f"{n}_answer" for n in names]
                   + [f"{n}_label" for n in names])
        for i, q in enumerate(questions):
            w.writerow([q["id"], q["set"], q["answerable"], q["question"], q["golden"]]
                       + [results[n][i]["answer"] for n in names] + ["" for _ in names])
    print(json.dumps(summary, indent=2))
    print("\nWrote evaluation/answer_fix_results.json and evaluation/answer_fix_review.csv")


if __name__ == "__main__":
    main()
