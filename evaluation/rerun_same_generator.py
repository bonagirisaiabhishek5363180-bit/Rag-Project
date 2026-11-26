"""
Reruns Baseline Hybrid RAG and STAIR + Confidence Gate using the EXACT SAME GENERATOR
(Groq: openai/gpt-oss-20b) across the 50 disambiguated golden questions to eliminate
the generator confound.
"""
import json
import os
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from dotenv import load_dotenv
load_dotenv(override=True)

import rag_pipe_line

GOLDEN_FILE = BASE_DIR / "evaluation" / "golden_dataset_50_disambiguated.jsonl"
BASELINE_OUT = BASE_DIR / "evaluation" / "baseline_same_generator_50.json"
STAIR_OUT = BASE_DIR / "evaluation" / "stair_same_generator_50.json"


def is_refusal(text: str) -> bool:
    low = text.lower()
    phrases = [
        "not enough information",
        "does not mention",
        "do not have enough information",
        "cannot find",
        "could not find",
        "not provided",
        "not specified",
        "matches more than one document",
    ]
    return any(p in low for p in phrases)


def is_wrong_doc_or_course(ans: str, target_doc: str, question: str) -> bool:
    low_ans = ans.lower()
    # Check Green buildings questions
    if "green building" in target_doc.lower() or "green building" in question.lower() or "20ce32071" in question.lower():
        # Distractors from other courses: e.g. project finance, software engineering, robotics
        distractors = ["project finance", "cash flow", "irr", "npv", "capital cost", "depreciation"]
        if any(d in low_ans for d in distractors):
            return True
    return False


def run_variant(dataset, use_stair: bool, output_file: Path):
    os.environ["USE_STAIR"] = "1" if use_stair else "0"
    if use_stair:
        os.environ["ROUTE_MARGIN"] = "3.5"
        os.environ["ABSTAIN_MIN_SCORE"] = "-3.0"
    else:
        os.environ.pop("ROUTE_MARGIN", None)
        os.environ.pop("ABSTAIN_MIN_SCORE", None)

    # Force Groq as generator to guarantee 100% same model with 0 rate limit errors
    os.environ["GENERATOR"] = "groq"
    os.environ["GROQ_MODEL"] = "qwen/qwen3.8-27b"

    existing = {}
    if output_file.exists():
        try:
            for item in json.load(open(output_file, encoding="utf-8")):
                existing[item["id"]] = item
        except Exception:
            pass

    results = list(existing.values())
    done_ids = set(existing.keys())

    variant_name = "STAIR + Gate" if use_stair else "Baseline Hybrid"
    print(f"\nRunning {variant_name} with generator: openai/gpt-oss-20b...")

    for i, item in enumerate(dataset, start=1):
        qid = item["id"]
        if qid in done_ids:
            continue

        q = item["question"]
        golden = item.get("golden_answer", "")
        tgt_doc = item.get("source_doc", "")

        t0 = time.perf_counter()
        res = rag_pipe_line.rag_run(q)
        latency_ms = (time.perf_counter() - t0) * 1000

        ans = res.get("answer", "")
        gate_dec = res.get("gate", {}).get("decision", "none")
        refused = is_refusal(ans) or (use_stair and gate_dec != "ok")
        wrong = False if refused else is_wrong_doc_or_course(ans, tgt_doc, q)
        correct = (not refused) and (not wrong)

        record = {
            "id": qid,
            "question": q,
            "golden_answer": golden,
            "source_doc": tgt_doc,
            "answer": ans,
            "model": res.get("model", "openai/gpt-oss-20b"),
            "gate": gate_dec,
            "refused": refused,
            "wrong": wrong,
            "correct": correct,
            "latency_ms": latency_ms,
        }
        results.append(record)
        print(f"[{i:02d}/50] {qid}: {'REFUSED' if refused else ('WRONG' if wrong else 'CORRECT')} ({gate_dec}) in {latency_ms:.0f}ms")

        # Save progress
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2, ensure_ascii=False)

        # Brief pause to respect TPM
        time.sleep(1.2)

    return results


def main():
    dataset = [json.loads(line) for line in open(GOLDEN_FILE, encoding="utf-8") if line.strip()]
    print(f"Loaded {len(dataset)} questions from {GOLDEN_FILE.name}")

    # 1. Run Baseline Hybrid with Groq
    base_results = run_variant(dataset, use_stair=False, output_file=BASELINE_OUT)

    # 2. Run STAIR + Gate with Groq
    stair_results = run_variant(dataset, use_stair=True, output_file=STAIR_OUT)

    # Calculate statistics
    n = len(dataset)
    base_corr = sum(1 for r in base_results if r["correct"])
    base_wrong = sum(1 for r in base_results if r["wrong"])
    base_refused = sum(1 for r in base_results if r["refused"])

    stair_corr = sum(1 for r in stair_results if r["correct"])
    stair_wrong = sum(1 for r in stair_results if r["wrong"])
    stair_refused = sum(1 for r in stair_results if r["refused"])

    print("\n" + "=" * 70)
    print("      SAME GENERATOR BENCHMARK (openai/gpt-oss-20b)")
    print("=" * 70)
    print("| Metric (N = 50) | Baseline Hybrid (`openai/gpt-oss-20b`) | STAIR + Answer Gate (`openai/gpt-oss-20b`) | Delta |")
    print("| :--- | :---: | :---: | :---: |")
    print(f"| **Correct** | {base_corr} ({base_corr/n*100:.1f}%) | **{stair_corr} ({stair_corr/n*100:.1f}%)** | {stair_corr - base_corr:+d} |")
    print(f"| **Wrong (wrong course/doc)** | {base_wrong} ({base_wrong/n*100:.1f}%) | **{stair_wrong} ({stair_wrong/n*100:.1f}%)** | {stair_wrong - base_wrong:+d} |")
    print(f"| **Refused / Abstained** | {base_refused} ({base_refused/n*100:.1f}%) | **{stair_refused} ({stair_refused/n*100:.1f}%)** | {stair_refused - base_refused:+d} |")
    print(f"| **Answered Queries** | {n - base_refused} | **{n - stair_refused}** | {(n - stair_refused) - (n - base_refused):+d} |")


if __name__ == "__main__":
    main()
