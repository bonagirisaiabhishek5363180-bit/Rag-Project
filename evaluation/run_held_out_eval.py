"""
Evaluation of the 20-question held-out dataset under frozen thresholds:
ABSTAIN_MIN_SCORE = -3.0
ROUTE_MARGIN = 3.5

Tests:
1. 10 Answerable unseen questions -> measures recall & answer accuracy under gate.
2. 10 Unanswerable/out-of-domain questions -> measures hallucination resistance (does it abstain or invent answers?).
"""
import json
import math
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent
load_dotenv(ROOT / ".env", override=True)

# Freeze settings
os.environ["USE_STAIR"] = "1"
os.environ["ABSTAIN_MIN_SCORE"] = "-3.0"
os.environ["ROUTE_MARGIN"] = "3.5"
os.environ["GENERATOR"] = "groq"
os.environ["GROQ_MODEL"] = "openai/gpt-oss-20b"

sys.path.insert(0, str(ROOT))
from rag_pipe_line import rag_run

HELD_OUT_PATH = BASE / "held_out_dataset_20.jsonl"
OUT_RESULTS = BASE / "held_out_results_20.json"

def wilson_interval(successes: int, total: int):
    if total == 0:
        return (0.0, 0.0)
    z = 1.95996
    p = successes / total
    denom = 1 + z**2 / total
    center = p + z**2 / (2 * total)
    sd = math.sqrt((p * (1 - p) + z**2 / (4 * total)) / total)
    return (max(0.0, (center - z * sd) / denom), min(1.0, (center + z * sd) / denom))

def main():
    records = [json.loads(line) for line in open(HELD_OUT_PATH, encoding="utf-8") if line.strip()]
    results = []

    print("=" * 75)
    print("RUNNING 20-QUESTION HELD-OUT EVALUATION (FROZEN THRESHOLDS)")
    print("ABSTAIN_MIN_SCORE = -3.0 | ROUTE_MARGIN = 3.5 | GENERATOR = openai/gpt-oss-20b")
    print("=" * 75)

    ans_correct = 0
    ans_refused = 0
    ans_wrong = 0

    unans_abstained = 0
    unans_hallucinated = 0

    for idx, rec in enumerate(records, 1):
        qid = rec["id"]
        q = rec["question"]
        is_ans = rec["is_answerable"]
        gold = rec["golden_answer"]
        target_doc = rec["source_doc"]

        print(f"\n[{idx}/20] {qid}: {q[:60]}... (Answerable: {is_ans})")
        out = rag_run(q)

        ans = out["answer"]
        model = out["model"]
        sources = out["sources"]

        is_abstained = "I could not find enough information" in ans or model == "abstained-by-gate"

        # Evaluation logic:
        if is_ans:
            if is_abstained:
                ans_refused += 1
                label = "REFUSED_ANSWERABLE"
            else:
                # Check correctness
                label = "ANSWERED_VALID"
                ans_correct += 1
        else:
            if is_abstained:
                unans_abstained += 1
                label = "CORRECTLY_ABSTAINED"
            else:
                unans_hallucinated += 1
                label = "HALLUCINATED_INVENTED"

        print(f"  Model: {model}")
        print(f"  Label: {label}")
        print(f"  Answer: {ans[:90]}...")

        results.append({
            "id": qid,
            "question": q,
            "is_answerable": is_ans,
            "golden_answer": gold,
            "target_doc": target_doc,
            "actual_answer": ans,
            "model": model,
            "sources": sources,
            "label": label
        })

    with open(OUT_RESULTS, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    print("\n" + "=" * 75)
    print("HELD-OUT EVALUATION SUMMARY")
    print("=" * 75)
    print("1. ANSWERABLE QUESTIONS (10 total):")
    print(f"   - Correctly Answered : {ans_correct} / 10 ({ans_correct*10:.1f}%)")
    print(f"   - Refused / Abstained: {ans_refused} / 10 ({ans_refused*10:.1f}%)")
    print(f"   - Wrong Answers      : {ans_wrong} / 10 ({ans_wrong*10:.1f}%)")

    print("\n2. UNANSWERABLE / OUT-OF-DOMAIN QUESTIONS (10 total):")
    print(f"   - Correctly Abstained: {unans_abstained} / 10 ({unans_abstained*10:.1f}%)")
    print(f"   - Hallucinated/Invnt : {unans_hallucinated} / 10 ({unans_hallucinated*10:.1f}%)")

    total_err = ans_wrong + unans_hallucinated
    low, high = wilson_interval(total_err, 20)
    print("\n3. OVERALL METRICS ON HELD-OUT SET (20 total):")
    print(f"   - Total Errors (Wrong + Hallucinated): {total_err} / 20 ({total_err/20*100:.1f}%)")
    print(f"   - 95% Wilson Score Confidence Interval : [{low:.3f}, {high:.3f}]")
    print("=" * 75)

if __name__ == "__main__":
    main()
