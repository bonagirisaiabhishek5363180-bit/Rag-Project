
import os
import json
import sys
import traceback
from pathlib import Path
from datetime import datetime

# --------------------------------------------------
# PATH CONFIGURATION
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATASET_FILE = PROJECT_ROOT / "evaluation" / os.getenv("GOLDEN_DATASET", "golden_dataset_50_disambiguated.jsonl")
# RAG_VARIANT=hybrid (baseline, keeps rag_results.json) | stair
import os
VARIANT = os.getenv("RAG_VARIANT", "hybrid")
if VARIANT == "stair":
    os.environ["USE_STAIR"] = "1"
RESULTS_FILE = PROJECT_ROOT / "evaluation" / (
    "rag_results.json" if VARIANT == "hybrid" else f"rag_results_{VARIANT}.json"
)

# Ensure root project directory is available for imports
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from rag_pipe_line import rag_run


# --------------------------------------------------
# FILE HANDLING
# --------------------------------------------------

def load_dataset():
    """Load the 50-question JSONL dataset."""

    if not DATASET_FILE.exists():
        raise FileNotFoundError(
            f"Dataset not found: {DATASET_FILE}"
        )

    records = []

    with open(DATASET_FILE, "r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue

            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as error:
                raise ValueError(
                    f"Invalid JSON on line {line_number}: {error}"
                ) from error

    return records


def load_existing_results():
    """Load previously completed results."""

    if not RESULTS_FILE.exists():
        return {}

    try:
        with open(RESULTS_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)

        if not isinstance(data, list):
            raise ValueError("Results file must contain a JSON list.")

        results = {}

        for item in data:
            if not isinstance(item, dict):
                continue

            record_id = item.get("id")

            if record_id and item.get("answer"):
                results[record_id] = item

        return results

    except (json.JSONDecodeError, ValueError) as error:
        raise RuntimeError(
            f"Cannot safely load existing results: {error}. "
            "Back up the file before replacing it."
        ) from error


def save_results(results):
    """Save results atomically after every successful question."""

    RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)

    temporary_file = RESULTS_FILE.with_suffix(".tmp")

    ordered_results = list(results.values())

    with open(temporary_file, "w", encoding="utf-8") as file:
        json.dump(
            ordered_results,
            file,
            indent=4,
            ensure_ascii=False
        )

    temporary_file.replace(RESULTS_FILE)


# --------------------------------------------------
# RESULT NORMALIZATION
# --------------------------------------------------

def normalize_result(dataset_record, rag_output):
    """Convert rag_run output into a consistent result format."""

    if isinstance(rag_output, str):
        rag_output = {"answer": rag_output}

    if not isinstance(rag_output, dict):
        raise TypeError(
            "rag_run() must return a dictionary or answer string."
        )

    answer = rag_output.get("answer")

    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("rag_run() returned an empty answer.")

    contexts = rag_output.get("contexts", [])
    sources = rag_output.get("sources", [])

    if contexts is None:
        contexts = []

    if sources is None:
        sources = []

    if not isinstance(contexts, list):
        contexts = [contexts]

    if not isinstance(sources, list):
        sources = [sources]

    return {
        "id": dataset_record.get("id"),
        "question": dataset_record["question"],
        "answer": answer.strip(),
        "expected": dataset_record["golden_answer"],
        "contexts": contexts,
        "sources": sources,
        "model": rag_output.get("model", "unknown"),
        "status": "completed",
        "evaluated_at": datetime.now().isoformat(timespec="seconds")
    }


# --------------------------------------------------
# MAIN FULL DATASET TEST
# --------------------------------------------------

def run_full_dataset():

    dataset = load_dataset()
    results = load_existing_results()

    total = len(dataset)

    remaining = [
        record for record in dataset
        if record.get("id") not in results
    ]

    print("\n" + "=" * 65)
    print("             FULL DATASET RAG EVALUATION")
    print("=" * 65)

    print(f"Total questions     : {total}")
    print(f"Already completed   : {len(results)}")
    print(f"Remaining questions : {len(remaining)}")
    print("=" * 65)

    if not remaining:
        print("\nAll questions are already completed.")
        print(f"Results: {RESULTS_FILE}")
        return

    successful = 0
    failed = 0

    for index, record in enumerate(remaining, start=1):

        question_id = record.get("id", f"question_{index}")
        question = record["question"]
        expected = record["golden_answer"]

        print("\n" + "-" * 65)
        print(f"Question {index}/{len(remaining)} | ID: {question_id}")
        print("-" * 65)

        print(f"\nQUESTION:\n{question}")

        try:
            # Run the existing RAG pipeline.
            # Retrieval and generation logic remain unchanged.
            srcs = [record["source_doc"]] if os.getenv("ORACLE_SCOPE") == "1" else None
            rag_output = rag_run(question, sources=srcs)

            result = normalize_result(record, rag_output)

            # Save immediately after every successful question.
            results[question_id] = result
            save_results(results)

            successful += 1

            print(f"\nANSWER:\n{result['answer']}")
            print(f"\nEXPECTED ANSWER:\n{expected}")
            print(f"\nMODEL: {result['model']}")
            print(f"CONTEXTS: {len(result['contexts'])}")
            print(f"SOURCES: {len(result['sources'])}")
            print("\nSTATUS: SUCCESS - SAVED")

        except Exception as error:

            failed += 1

            print(f"\nERROR for {question_id}: {error}")
            traceback.print_exc()

            print(
                "\nThis question was NOT marked completed. "
                "It can be retried when the script runs again."
            )

            # Continue to the next question.
            continue

    # --------------------------------------------------
    # FINAL SUMMARY
    # --------------------------------------------------

    completed_count = sum(
        1 for record in dataset
        if record.get("id") in results
    )

    pending_count = total - completed_count

    print("\n" + "=" * 65)
    print("                 EVALUATION RUN FINISHED")
    print("=" * 65)

    print(f"Total questions      : {total}")
    print(f"Successful this run  : {successful}")
    print(f"Failed this run      : {failed}")
    print(f"Completed overall    : {completed_count}")
    print(f"Pending              : {pending_count}")

    print(f"\nResults saved at:\n{RESULTS_FILE}")
    print("=" * 65)


# --------------------------------------------------
# ENTRY POINT
# --------------------------------------------------

if __name__ == "__main__":
    run_full_dataset()
