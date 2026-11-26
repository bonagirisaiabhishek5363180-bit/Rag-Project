"""
Evaluates Hard Near-Miss Unanswerable Questions that share heavy vocabulary overlap
with the corpus (e.g. asking for Unit VI of a 5-unit course, or hyperparameters
of Decision Trees absent from docs).

Compares:
  - Baseline Hybrid RAG (No Gate)
  - STAIR + Confidence Gate
"""
import csv
import json
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from dotenv import load_dotenv
load_dotenv(override=True)

import rag_pipe_line

INPUT_FILE = BASE_DIR / "evaluation" / "hard_near_miss_questions.jsonl"
OUTPUT_FILE = BASE_DIR / "evaluation" / "hard_near_miss_results.json"
REVIEW_CSV = BASE_DIR / "evaluation" / "hard_near_miss_review.csv"


def is_refusal(text: str) -> bool:
    low = text.lower()
    refusal_phrases = [
        "not enough information",
        "does not mention",
        "do not have enough information",
        "cannot find",
        "could not find",
        "not provided",
        "not specified",
        "unanswerable",
        "matches more than one document",
    ]
    return any(p in low for p in refusal_phrases)


def main():
    questions = [json.loads(line) for line in open(INPUT_FILE, encoding="utf-8") if line.strip()]
    print(f"Loaded {len(questions)} hard near-miss unanswerable questions.\n")

    results = []
    print("=" * 70)
    print("      RUNNING HARD NEAR-MISS UNANSWERABLE EVALUATION")
    print("=" * 70)

    for q_item in questions:
        qid = q_item["id"]
        q = q_item["question"]
        vocab = q_item["overlap_vocabulary"]

        print(f"\n--- [{qid}] {q} ---")
        print(f"Vocabulary Overlap: {vocab}")

        # 1. Run Baseline (USE_STAIR=0, ROUTE_MARGIN=None, ABSTAIN_MIN_SCORE=None)
        os.environ["USE_STAIR"] = "0"
        os.environ.pop("ROUTE_MARGIN", None)
        os.environ.pop("ABSTAIN_MIN_SCORE", None)
        base_res = rag_pipe_line.rag_run(q)
        base_ans = base_res.get("answer", "")
        base_refused = is_refusal(base_ans)
        base_outcome = "refused" if base_refused else "invented_or_distractor"
        print(f"Baseline Outcome: {base_outcome}")
        print(f"Baseline Answer : {base_ans[:100]}...")

        # 2. Run STAIR + Gate (USE_STAIR=1, ROUTE_MARGIN=3.5, ABSTAIN_MIN_SCORE=-3.0)
        os.environ["USE_STAIR"] = "1"
        os.environ["ROUTE_MARGIN"] = "3.5"
        os.environ["ABSTAIN_MIN_SCORE"] = "-3.0"
        stair_res = rag_pipe_line.rag_run(q)
        stair_ans = stair_res.get("answer", "")
        stair_gate = stair_res.get("gate", {}).get("decision", "none")
        stair_refused = is_refusal(stair_ans) or stair_gate != "ok"
        stair_outcome = "refused" if stair_refused else "invented_or_distractor"
        print(f"STAIR Gate      : {stair_gate}")
        print(f"STAIR Outcome   : {stair_outcome}")
        print(f"STAIR Answer    : {stair_ans[:100]}...")
        import time
        time.sleep(1.5)

        results.append({
            "id": qid,
            "question": q,
            "overlap_vocabulary": vocab,
            "baseline_answer": base_ans,
            "baseline_refused": base_refused,
            "baseline_outcome": base_outcome,
            "stair_answer": stair_ans,
            "stair_gate": stair_gate,
            "stair_refused": stair_refused,
            "stair_outcome": stair_outcome,
        })

    # Summary
    n = len(results)
    base_invented = sum(1 for r in results if r["baseline_outcome"] == "invented_or_distractor")
    stair_invented = sum(1 for r in results if r["stair_outcome"] == "invented_or_distractor")

    print("\n" + "=" * 70)
    print("                    HARD NEAR-MISS SUMMARY")
    print("=" * 70)
    print(f"Total Hard Near-Miss Queries: {n}")
    print(f"Baseline Invented/Distractor Rate: {base_invented}/{n} ({base_invented/n*100:.1f}%)")
    print(f"STAIR + Gate Invented Rate       : {stair_invented}/{n} ({stair_invented/n*100:.1f}%)")
    print(f"STAIR + Gate Rejection Rate      : {n - stair_invented}/{n} ({(n - stair_invented)/n*100:.1f}%)")

    # Save JSON and CSV
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    with open(REVIEW_CSV, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["id", "question", "overlap_vocabulary", "baseline_gate", "baseline_outcome", "stair_gate", "stair_outcome"])
        for r in results:
            w.writerow([r["id"], r["question"], r["overlap_vocabulary"], "none", r["baseline_outcome"], r["stair_gate"], r["stair_outcome"]])

    print(f"\nSaved results to {OUTPUT_FILE} and {REVIEW_CSV}")


if __name__ == "__main__":
    main()
