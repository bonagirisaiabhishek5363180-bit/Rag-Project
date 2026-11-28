
import sys
import os
import json
import asyncio
import csv
import math
from pathlib import Path
from collections import defaultdict

try:
    sys.stdout.reconfigure(line_buffering=True)
    sys.stderr.reconfigure(line_buffering=True)
except Exception:
    pass

from openai import AsyncOpenAI
from dotenv import load_dotenv

from ragas.llms import llm_factory
from ragas.embeddings import HuggingFaceEmbeddings
from ragas.metrics.collections import (
    Faithfulness,
    AnswerRelevancy,
    ContextPrecisionWithReference,
    ContextRecall,
)


# ============================================================
# 1. CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR.parent / ".env", override=False)

VARIANT = os.getenv("RAG_VARIANT", "hybrid")  # hybrid (baseline) | stair
RESULTS_FILE = BASE_DIR / (
    "rag_results.json" if VARIANT == "hybrid" else f"rag_results_{VARIANT}.json"
)
REFERENCE_DATASET_FILE = BASE_DIR / os.getenv("GOLDEN_DATASET", "golden_dataset_50_disambiguated.jsonl")

JSON_OUTPUT = BASE_DIR / f"ragas_results_{VARIANT}.json"
CSV_OUTPUT = BASE_DIR / f"ragas_results_{VARIANT}.csv"
SUMMARY_OUTPUT = BASE_DIR / f"ragas_summary_{VARIANT}.json"

GEMINI_MODEL = os.getenv(
    "GEMINI_MODEL",
    "gemini-3.5-flash-lite"
)

GROQ_MODEL = os.getenv(
    "GROQ_MODEL",
    "openai/gpt-oss-20b"
)

EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

METRIC_NAMES = [
    "faithfulness",
    "answer_relevancy",
    "context_precision",
    "context_recall",
]

# TEST MODE:
# 1 = evaluate only Q001
# None = evaluate all 50 records
LIMIT_RECORDS = int(os.getenv("LIMIT_RECORDS")) if os.getenv("LIMIT_RECORDS") else None
EVAL_PRIMARY = os.getenv("EVAL_PRIMARY", "gemini").lower()


# ============================================================
# 2. LOAD DATASET
# ============================================================

def load_dataset():

    if not RESULTS_FILE.exists():
        raise FileNotFoundError(
            f"RAG results not found: {RESULTS_FILE}. "
            "Generate evaluation run results first."
        )

    if not REFERENCE_DATASET_FILE.exists():
        raise FileNotFoundError(
            f"Reference dataset not found: {REFERENCE_DATASET_FILE}"
        )

    with open(RESULTS_FILE, "r", encoding="utf-8") as file:
        results = json.load(file)

    if not isinstance(results, list):
        raise ValueError("RAG results file must contain a JSON list.")

    references = {}

    with open(REFERENCE_DATASET_FILE, "r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue

            try:
                reference = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(
                    f"Invalid reference JSON on line {line_number}: {error}"
                ) from error

            references[reference["id"]] = reference

    data = []

    for index, result in enumerate(results):
        if not isinstance(result, dict):
            raise ValueError(
                f"RAG result {index} must be a JSON object."
            )

        record_id = result.get("id")
        reference = references.get(record_id)
        if reference is None:
            raise ValueError(
                f"No reference data found for RAG result {record_id!r}."
            )

        if result.get("status") != "completed":
            raise ValueError(
                f"RAG result {record_id!r} is not completed."
            )

        data.append({
            "id": record_id,
            "user_input": result["question"],
            "response": result["answer"],
            "retrieved_contexts": result["contexts"],
            "reference": result["expected"],
            "reference_contexts": [reference["evidence"]],
            "model": result["model"],
        })

    if not data:
        raise ValueError("RAG results file contains no completed records.")

    print(f"Loaded {len(data)} evaluation records.")

    return data


# ============================================================
# 3. GEMINI PRIMARY EVALUATOR
# ============================================================

def configure_gemini_evaluator(api_key_name="GEMINI_API_KEY"):

    api_key = os.getenv(api_key_name)

    if not api_key:
        raise EnvironmentError(
            f"{api_key_name} is not configured."
        )

    client = AsyncOpenAI(
        api_key=api_key,
        base_url=(
            "https://generativelanguage.googleapis.com/"
            "v1beta/openai/"
        ),
        timeout=60.0,
        max_retries=2,
    )

    evaluator = llm_factory(
        GEMINI_MODEL,
        provider="openai",
        client=client,
    )

    print(
        "Gemini async evaluator configured:",
        GEMINI_MODEL,
        "using",
        api_key_name,
    )

    return evaluator


# ============================================================
# 4. GROQ FALLBACK EVALUATOR
# ============================================================

def configure_groq_evaluator():

    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        print(
            "Groq fallback disabled: "
            "GROQ_API_KEY is not configured."
        )
        return None

    client = AsyncOpenAI(
        api_key=api_key,
        base_url="https://api.groq.com/openai/v1",
        timeout=60.0,
        max_retries=2,
    )

    evaluator = llm_factory(
        GROQ_MODEL,
        provider="openai",
        client=client,
    )

    print(
        "Groq async fallback configured:",
        GROQ_MODEL
    )

    return evaluator


# ============================================================
# 5. LOCAL EMBEDDINGS
# ============================================================

def configure_embeddings():

    embeddings = HuggingFaceEmbeddings(
        model=EMBEDDING_MODEL,
        device="cpu",
    )

    print(
        "Embedding model loaded:",
        EMBEDDING_MODEL
    )

    return embeddings


# ============================================================
# 6. CONFIGURE FOUR METRICS
# ============================================================

def configure_metrics(evaluator_llm, embeddings):

    return {

        "faithfulness": Faithfulness(
            llm=evaluator_llm
        ),

        "answer_relevancy": AnswerRelevancy(
            llm=evaluator_llm,
            embeddings=embeddings,
            strictness=1,
        ),

        "context_precision": ContextPrecisionWithReference(
            llm=evaluator_llm
        ),

        "context_recall": ContextRecall(
            llm=evaluator_llm
        ),
    }


# ============================================================
# 7. RETRYABLE ERROR DETECTION
# ============================================================

def is_retryable_error(error):

    # Handle incomplete structured output from Instructor.
    if error.__class__.__name__ == "IncompleteOutputException":
        return True

    status = (
        getattr(error, "status_code", None)
        or getattr(error, "code", None)
    )

    response = getattr(error, "response", None)

    if response is not None:
        status = status or getattr(
            response,
            "status_code",
            None
        )

    try:
        status = int(status)
    except (TypeError, ValueError):
        status = None

    if status in (408, 429, 500, 502, 503, 504):
        return True

    message = str(error).lower()

    if any(code in message for code in ("503", "429", "500", "502", "504")):
        return True

    retryable_terms = [
        "rate limit",
        "rate_limit",
        "resource_exhausted",
        "quota exceeded",
        "temporarily unavailable",
        "service unavailable",
        "unavailable",
        "high demand",
        "deadline exceeded",
        "timeout",
        "connection error",
        "server error",
        "overloaded",
    ]

    return any(
        term in message
        for term in retryable_terms
    )

# ============================================================
# 8. PREPARE METRIC INPUTS
# ============================================================

def get_metric_inputs(record):

    return {

        "faithfulness": {
            "user_input": record["user_input"],
            "response": record["response"],
            "retrieved_contexts": record["retrieved_contexts"],
        },

        "answer_relevancy": {
            "user_input": record["user_input"],
            "response": record["response"],
        },

        "context_precision": {
            "user_input": record["user_input"],
            "reference": record["reference"],
            "retrieved_contexts": record["retrieved_contexts"],
        },

        "context_recall": {
            "user_input": record["user_input"],
            "reference": record["reference"],
            "retrieved_contexts": record["retrieved_contexts"],
        },
    }


# ============================================================
# 9. EVALUATE ALL FOUR METRICS USING ONE PROVIDER
# ============================================================

async def evaluate_record_with_provider(
    record,
    metrics,
    provider_name,
):

    result = {
        "id": record["id"],
        "user_input": record["user_input"],
        "model": record["model"],
        "response": record["response"],
        "provider": provider_name,
        "evaluators": {},
        "errors": {},
    }

    metric_inputs = get_metric_inputs(record)

    for metric_name in METRIC_NAMES:

        print(
            f"  Evaluating {metric_name} "
            f"with {provider_name}..."
        )

        success = False
        last_error = None

        for attempt in range(6):
            try:
                score = await metrics[metric_name].ascore(
                    **metric_inputs[metric_name]
                )

                value = float(score.value)

                if not math.isfinite(value):
                    raise ValueError(
                        f"Invalid score returned for {metric_name}: {value}"
                    )

                result[metric_name] = value
                result["evaluators"][metric_name] = provider_name

                print(
                    f"  {metric_name}: {value:.4f} "
                    f"[{provider_name}]",
                    flush=True,
                )
                success = True
                await asyncio.sleep(4.5)  # pace requests to strictly stay under 15 RPM limit
                break

            except Exception as error:
                last_error = error
                if is_retryable_error(error) and attempt < 5:
                    wait_time = min(60, (attempt + 1) * 15)  # 15s, 30s, 45s, 60s, 60s backoff
                    print(
                        f"  {metric_name} rate/server error ({error.__class__.__name__}); "
                        f"retrying in {wait_time}s (attempt {attempt + 1}/5)...",
                        flush=True,
                    )
                    await asyncio.sleep(wait_time)
                else:
                    break

        if not success:
            error_details = repr(last_error)
            print(
                f"  {metric_name} failed with "
                f"{provider_name}: {error_details}"
            )
            result[metric_name] = None
            result["errors"][metric_name] = error_details

            # Stop immediately. Do not mix provider scores.
            return result, last_error

    return result, None


# ============================================================
# 10. RECORD-LEVEL GEMINI KEY ROTATION -> GROQ FAILOVER
# ============================================================

async def evaluate_record(
    record,
    existing,
    primary_metrics,
    fallback_metrics,
    primary_model=None,
    secondary_metrics=None,
    primary_key_name=None,
    secondary_key_name=None,
):

    record_id = record["id"]
    primary_name = primary_model or (GROQ_MODEL if EVAL_PRIMARY == "groq" else GEMINI_MODEL)

    print(f"\nStarting record: {record_id}")

    primary_attempts = [
        (primary_metrics, primary_name, primary_key_name)
    ]
    if secondary_metrics is not None:
        primary_attempts.append(
            (secondary_metrics, primary_name, secondary_key_name)
        )

    primary_errors = []
    for attempt_index, (metrics, model_name, key_name) in enumerate(
        primary_attempts
    ):
        attempt_name = key_name or model_name
        role = "primary" if attempt_index == 0 else "secondary"
        print(f"\nTrying {role} evaluator: {model_name} ({attempt_name})")

        result, error = await evaluate_record_with_provider(
            record,
            metrics,
            model_name,
        )

        if error is None:
            print(
                f"\nRecord {record_id} completed "
                f"using {model_name}."
            )
            return result

        primary_errors.append((attempt_name, error))
        if attempt_index + 1 < len(primary_attempts):
            next_key_name = primary_attempts[attempt_index + 1][2]
            print(
                f"Gemini failed using {attempt_name}; "
                f"trying {next_key_name}."
            )

    gemini_error = primary_errors[-1][1]

    # --------------------------------------------------------
    # USE GROQ AFTER ANY GEMINI FAILURE
    # --------------------------------------------------------

    print("\n" + "=" * 55)

    failure_kind = (
        "retryable" if is_retryable_error(gemini_error) else "non-retryable"
    )
    print(
        f"GEMINI FAILED WITH A {failure_kind.upper()} ERROR; "
        "TRYING THE GROQ FALLBACK."
    )

    print("=" * 55)

    if fallback_metrics is None:
        print(
            "Groq fallback is disabled because "
            "GROQ_API_KEY is not configured; "
            "this record will remain pending."
        )
        groq_result = None
        groq_error = EnvironmentError(
            "GROQ_API_KEY is not configured."
        )
    else:
        print(
            "Restarting the COMPLETE record using Groq."
        )
        groq_result, groq_error = (
            await evaluate_record_with_provider(
                record,
                fallback_metrics,
                GROQ_MODEL,
            )
        )

    if groq_error is None and groq_result is not None:

        print(
            f"\nRecord {record_id} completed "
            f"using Groq."
        )

        return groq_result

    # --------------------------------------------------------
    # NEITHER AVAILABLE PROVIDER COMPLETED THE RECORD
    # --------------------------------------------------------

    if fallback_metrics is None:
        print(
            f"\nGemini failed and Groq fallback is unavailable "
            f"for {record_id}."
        )
    else:
        print(
            f"\nBoth providers failed for {record_id}."
        )

    print(
        "This record will remain pending."
    )

    # Do not retain partial scores from either provider.
    # A future run can retry the complete record.
    failed_result = {
        "id": record["id"],
        "user_input": record["user_input"],
        "model": record["model"],
        "response": record["response"],
        "provider": None,
        "evaluators": {},
        "errors": {
            "gemini": "; ".join(
                f"{key_name}: {error!r}"
                for key_name, error in primary_errors
            ),
            "groq": repr(groq_error),
        },
    }

    for metric_name in METRIC_NAMES:
        failed_result[metric_name] = None

    return failed_result


# ============================================================
# 11. LOAD EXISTING RESULTS
# ============================================================

def load_existing_results():

    if not JSON_OUTPUT.exists():
        return {}

    with open(
        JSON_OUTPUT,
        "r",
        encoding="utf-8"
    ) as file:

        existing = json.load(file)

    result_map = {
        row["id"]: row
        for row in existing
        if "id" in row
    }

    print(
        f"Found {len(result_map)} previously saved records."
    )

    return result_map


# ============================================================
# 12. CHECK WHETHER A RECORD IS COMPLETE
# ============================================================

def is_record_complete(result):

    scores_valid = all(
        isinstance(result.get(metric), (int, float))
        and math.isfinite(result[metric])
        for metric in METRIC_NAMES
    )

    if not scores_valid:
        return False

    provider = result.get("provider")

    if not provider:
        return False

    # All four metrics must belong to the same provider.
    evaluators = result.get("evaluators", {})

    return all(
        evaluators.get(metric) == provider
        for metric in METRIC_NAMES
    )


# ============================================================
# 13. SAVE JSON
# ============================================================

def save_json(results):

    with open(
        JSON_OUTPUT,
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            results,
            file,
            indent=4,
            ensure_ascii=False,
            allow_nan=False,
        )

    print("JSON saved:", JSON_OUTPUT)


# ============================================================
# 14. SAVE CSV
# ============================================================

def save_csv(results):

    if not results:
        return

    fieldnames = [
        "id",
        "user_input",
        "model",
        "response",
        "provider",
        *METRIC_NAMES,
        "evaluators",
        "errors",
    ]

    with open(
        CSV_OUTPUT,
        "w",
        newline="",
        encoding="utf-8-sig",
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=fieldnames,
        )

        writer.writeheader()

        for row in results:

            csv_row = row.copy()

            csv_row["evaluators"] = json.dumps(
                row.get("evaluators", {}),
                ensure_ascii=False,
            )

            csv_row["errors"] = json.dumps(
                row.get("errors", {}),
                ensure_ascii=False,
            )

            writer.writerow(csv_row)

    print("CSV saved:", CSV_OUTPUT)


# ============================================================
# 15. CALCULATE AVERAGE
# ============================================================

def calculate_average(values):

    valid = [
        value
        for value in values
        if isinstance(value, (int, float))
        and math.isfinite(value)
    ]

    if not valid:
        return None

    return round(
        sum(valid) / len(valid),
        4
    )


# ============================================================
# 16. GENERATE SUMMARY
# ============================================================

def save_summary(results):

    summary = {
        "total_records": len(results),
        "completed_records": 0,
        "pending_records": 0,
        "overall": {},
        "evaluated_records": {},
        "by_evaluator": {},
        "by_generation_model": {},
    }

    # --------------------------------------------------------
    # COMPLETED / PENDING RECORDS
    # --------------------------------------------------------

    for row in results:

        if is_record_complete(row):
            summary["completed_records"] += 1
        else:
            summary["pending_records"] += 1

    # --------------------------------------------------------
    # OVERALL METRICS
    # --------------------------------------------------------

    for metric in METRIC_NAMES:

        valid_values = [
            row.get(metric)
            for row in results
            if isinstance(row.get(metric), (int, float))
            and math.isfinite(row[metric])
        ]

        summary["overall"][metric] = (
            calculate_average(valid_values)
        )

        summary["evaluated_records"][metric] = (
            len(valid_values)
        )

    # --------------------------------------------------------
    # EVALUATOR-WISE SCORES
    # --------------------------------------------------------

    evaluator_groups = defaultdict(
        lambda: defaultdict(list)
    )

    for row in results:

        if not is_record_complete(row):
            continue

        provider = row["provider"]

        for metric in METRIC_NAMES:

            evaluator_groups[provider][metric].append(
                row[metric]
            )

    for provider, metric_groups in evaluator_groups.items():

        summary["by_evaluator"][provider] = {}

        for metric in METRIC_NAMES:

            values = metric_groups[metric]

            summary["by_evaluator"][provider][metric] = {
                "count": len(values),
                "average": calculate_average(values),
            }

    # --------------------------------------------------------
    # ORIGINAL RAG GENERATION MODEL SCORES
    # --------------------------------------------------------

    generation_groups = defaultdict(list)

    for row in results:
        generation_groups[row["model"]].append(row)

    for model, records in generation_groups.items():

        summary["by_generation_model"][model] = {
            "total_records": len(records),
            "scores": {},
        }

        for metric in METRIC_NAMES:

            summary["by_generation_model"][model]["scores"][
                metric
            ] = calculate_average(
                [row.get(metric) for row in records]
            )

    # --------------------------------------------------------
    # SAVE SUMMARY
    # --------------------------------------------------------

    with open(
        SUMMARY_OUTPUT,
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            summary,
            file,
            indent=4,
            ensure_ascii=False,
            allow_nan=False,
        )

    print("\n========== EVALUATION SUMMARY ==========")

    print("Total records:", summary["total_records"])
    print("Completed records:", summary["completed_records"])
    print("Pending records:", summary["pending_records"])

    print("\n========== OVERALL SCORES ==========")

    for metric in METRIC_NAMES:

        print(
            f"{metric}: {summary['overall'][metric]} "
            f"({summary['evaluated_records'][metric]}/{len(results)})"
        )

    print("\n========== PROVIDER-WISE SCORES ==========")

    for provider, metrics in summary["by_evaluator"].items():

        print(f"\n{provider}")

        for metric, details in metrics.items():

            print(
                f"  {metric}: {details['average']} "
                f"({details['count']} records)"
            )

    print("\nSummary saved:", SUMMARY_OUTPUT)


# ============================================================
# 17. MAIN EVALUATION PIPELINE
# ============================================================

async def run_evaluation():

    # Load the complete original dataset.
    all_data = load_dataset()

    # Load previous scores.
    existing_results = load_existing_results()

    # Build a complete result map for all records.
    # This ensures test mode does not delete other records.
    results_map = {}

    for record in all_data:

        record_id = record["id"]
        previous = existing_results.get(record_id, {})

        results_map[record_id] = {
            "id": record_id,
            "user_input": record["user_input"],
            "model": record["model"],
            "response": record["response"],
            "provider": previous.get("provider"),
            "evaluators": previous.get("evaluators", {}),
            "errors": previous.get("errors", {}),
            **{
                metric: (
                    previous.get(metric)
                    if isinstance(previous.get(metric), (int, float))
                    and math.isfinite(previous.get(metric))
                    else None
                )
                for metric in METRIC_NAMES
            },
        }

    # Select records for this run.
    if LIMIT_RECORDS is None:
        records_to_process = all_data
    else:
        records_to_process = all_data[:LIMIT_RECORDS]

    # Configure providers.
    if EVAL_PRIMARY == "groq":
        primary_llm = configure_groq_evaluator()
        secondary_llm = None
        primary_key_name = None
        secondary_key_name = None
        fallback_llm = None
        primary_name = GROQ_MODEL
    else:
        gemini_key_names = [
            key_name
            for key_name in ("GEMINI_API_KEY", "GEMINI_API_KEY_2")
            if os.getenv(key_name)
        ]
        if not gemini_key_names:
            raise EnvironmentError(
                "Neither GEMINI_API_KEY nor GEMINI_API_KEY_2 is configured."
            )

        primary_key_name = os.getenv("PRIMARY_KEY_NAME") or gemini_key_names[0]
        remaining_keys = [k for k in gemini_key_names if k != primary_key_name]
        secondary_key_name = remaining_keys[0] if remaining_keys else None
        primary_llm = configure_gemini_evaluator(primary_key_name)
        secondary_llm = (
            configure_gemini_evaluator(secondary_key_name)
            if secondary_key_name
            else None
        )
        fallback_llm = (
            None
            if os.getenv("DISABLE_GROQ_FALLBACK") == "1"
            else configure_groq_evaluator()
        )
        primary_name = GEMINI_MODEL

    # Configure local embeddings.
    embeddings = configure_embeddings()

    # Create separate metric sets.
    primary_metrics = configure_metrics(
        primary_llm,
        embeddings,
    )

    secondary_metrics = (
        configure_metrics(secondary_llm, embeddings)
        if secondary_llm is not None
        else None
    )

    fallback_metrics = (
        configure_metrics(fallback_llm, embeddings)
        if fallback_llm is not None
        else None
    )

    print(
        "\n========== STARTING RECORD-LEVEL HYBRID EVALUATION =========="
    )

    print("Primary:", primary_name)
    print(
        "Fallback:",
        GROQ_MODEL if fallback_llm is not None else "disabled",
    )
    if EVAL_PRIMARY != "groq":
        print(
            "Secondary Gemini key:",
            secondary_key_name or "not configured",
        )
    print("Total dataset records:", len(all_data))
    print("Records selected this run:", len(records_to_process))
    print("Concurrency: 1")

    # --------------------------------------------------------
    # PROCESS RECORDS
    # --------------------------------------------------------

    for index, record in enumerate(
        records_to_process,
        start=1
    ):

        record_id = record["id"]

        print(
            f"\n========== [{index}/{len(records_to_process)}] "
            f"{record_id} =========="
        )

        previous = results_map[record_id]

        # Skip only records that have all four valid scores
        # from exactly one provider.
        if is_record_complete(previous):

            print(
                f"Skipping {record_id}: already completed "
                f"using {previous['provider']}."
            )

            continue

        # Re-evaluate the complete record.
        # Do not preserve partial or mixed-provider scores.
        evaluated = await evaluate_record(
            record,
            previous,
            primary_metrics,
            fallback_metrics,
            primary_model=primary_name,
            secondary_metrics=secondary_metrics,
            primary_key_name=primary_key_name,
            secondary_key_name=secondary_key_name,
        )

        results_map[record_id] = evaluated

        # Save ALL dataset rows, even in test mode.
        results = [
            results_map[item["id"]]
            for item in all_data
        ]

        save_json(results)
        save_csv(results)
        save_summary(results)
        await asyncio.sleep(4)

    # --------------------------------------------------------
    # FINAL SUMMARY
    # --------------------------------------------------------

    results = [
        results_map[item["id"]]
        for item in all_data
    ]

    save_json(results)
    save_csv(results)
    save_summary(results)

    pending = sum(
        1
        for row in results
        if not is_record_complete(row)
    )

    completed = len(results) - pending

    print("\n========== EVALUATION FINISHED ==========")

    print("Total dataset records:", len(results))
    print("Completed records:", completed)
    print("Pending records:", pending)

    if pending:

        print(
            "\nSome records remain pending. "
            "Run the script again to retry them."
        )

    else:

        print(
            "\nAll records have four scores "
            "from a single evaluator per record."
        )


# ============================================================
# 18. EXECUTION
# ============================================================

if __name__ == "__main__":

    try:

        asyncio.run(run_evaluation())

    except KeyboardInterrupt:

        print(
            "\nEvaluation interrupted. "
            "Previously saved results are preserved."
        )

    except Exception as error:

        print("\nEvaluation failed:")
        print(repr(error))

        raise
