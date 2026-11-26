"""
Makes golden questions self-contained so they have ONE correct answer.

Many questions ("What is the main focus of Unit IV?") only make sense for one
course/deck/project, but the knowledge base holds several courses, so a retriever
cannot know which one is meant. This appends the source name to such questions and
writes golden_dataset_50_disambiguated.jsonl. The original file is untouched.
Use the SAME file for the baseline and the STAIR run.

    python evaluation/disambiguate_golden.py
Edit SCOPES if your documents change.
"""
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent
SRC = BASE / "golden_dataset_50.jsonl"
OUT = BASE / "golden_dataset_50_disambiguated.jsonl"

# source_doc prefix -> (keywords that already identify the source, suffix to append)
# Only the syllabus PDF is scoped by default: it holds many courses that all have a
# "Unit I..V", so questions like "What is the main focus of Unit IV?" have no single
# correct answer. Scoping the other documents too would mostly make the benchmark
# easier, so those are left commented out.
SCOPES = {
    "DOC-": (("green building", "green-building"), " in the Green Buildings course"),
    # "OS.pptx": (("wearable",), " in the Wearable Device Operating Systems presentation"),
    # "dt documentation": (("house price", "predictor"), " in the House Price Predictor AI project"),
}


def main():
    changed = 0
    rows = []
    for line in open(SRC, encoding="utf-8"):
        if not line.strip():
            continue
        rec = json.loads(line)
        for prefix, (keys, suffix) in SCOPES.items():
            if rec["source_doc"].startswith(prefix):
                q = rec["question"]
                if not any(k in q.lower() for k in keys):
                    rec["question_original"] = q
                    rec["question"] = q.rstrip("?").rstrip() + suffix + "?"
                    changed += 1
        rows.append(rec)
    with open(OUT, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"{changed}/{len(rows)} questions disambiguated -> {OUT.name}")
    for r in rows:
        if "question_original" in r:
            print(f"  {r['id']}: {r['question']}")


if __name__ == "__main__":
    main()
