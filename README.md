# Structure-Aware Hierarchical RAG (STAIR) with Confidence-Gated Retrieval

A Retrieval-Augmented Generation (RAG) system designed to solve two pervasive failure modes of standard hybrid RAG in technical and multi-document domains:
1. **Silent Refusals on Structured Layouts**: Arbitrary character chunking breaking tables, syllabus units, and slide hierarchies, causing retrievers to miss context and LLMs to answer *"I do not have enough information"* (38% baseline failure rate).
2. **Cross-Document Semantic Bleed**: Large omnibus documents (e.g., a 300-page curriculum syllabus) drowning out compact documents (e.g., slide decks or project specifications) on generic queries like *"What objective concerns user interfaces?"*.

---

## Results

### Development set (50 questions) — in-sample

These 50 questions were used to build, debug and tune the system, so the numbers below are
development results, not an unbiased estimate.
- **Generators**: Baseline hybrid was evaluated with `gemini-3.5-flash-lite` (50 queries). STAIR and STAIR + answer gate were evaluated with `gemini-3.1-flash-lite` (44 queries answered, 6 abstained by gate; pinned, no fallback).
- Correctness was labelled by hand against the source documents, verified by hand.

| Out of 50 | Baseline hybrid (`gemini-3.5-flash-lite`) | STAIR (structure-aware, `gemini-3.1-flash-lite`) | STAIR + answer gate* (`gemini-3.1-flash-lite`) |
|---|---|---|---|
| Correct | 29 | 44 | 43 |
| Wrong (answered from the wrong document/course) | 2 | 5 | 0 |
| Refused / abstained | 19 | 1 | 7 |

\* The gate thresholds (`ROUTE_MARGIN=3.5`, `ABSTAIN_MIN_SCORE=-3.0`) were chosen using the 5 known wrong
answers of this same set, so "0 wrong" is an in-sample result.

What the data supports: structure-aware retrieval removed most false refusals (19 → 1) and
fixed course mix-ups inside the multi-course syllabus (Green Buildings: 5/10 failures → 0/10).
It did **not** reduce wrong answers by itself (2 → 5): four of the five new wrong answers were
questions the baseline refused. The gate was added to convert those back into refusals.

### Held-out check (thresholds frozen before running)

20 new questions written before looking at any output: 10 answerable, 10 whose answer is not in any document.
- **Generator**: `gemini-3.5-flash-lite` (pinned, no fallback; switched from `gemini-3.1-flash-lite` as the daily free-tier quota of 500 requests was exhausted).

| Held-out (frozen gate) | n | correct | wrong | refused |
|---|---|---|---|---|
| Answerable | 10 | 6 | 0 | 4 |
| Unanswerable (answer not in docs) | 10 | – | 0 (invented) | 10 |

- **Coverage drop**: Coverage fell from 86.0% (43/50) in-sample to 60.0% (6/10) held-out. The gate keeps wrong answers out, but costs usefulness.
- **Invented answers on unanswerable questions**: 0/10 (95% CI 0.000–0.278)
- **Wrong among all answered**: 0/6 = 0.000 (95% CI 0.000–0.390). Zero wrong in 6 answered indicates no observed failures in a small sample, not a proven low error rate.
- **Target $\le 0.07$**: **NOT established** (95% upper bound 0.390)

---

## Limitations

- **Small evaluation sets (50 + 20)**: Confidence intervals are wide. A hallucination rate of $\le 0.07$ is **not** established.
- **Gate thresholds were calibrated on the development set**: The held-out check above is the only out-of-sample evidence.
- **Unanswerable benchmark was the easy case**: The unanswerable queries used terms (e.g., XGBoost, Docker, PostgreSQL, Passivhaus) that appear nowhere in the source files. Because these yield very low reranker scores, the score floor catches them automatically. Near-misses that share extensive vocabulary with the target documents would present a more challenging test.
- **Held-out generation and labelling methodology**: The held-out questions were formulated and hand-labelled by the AI agent after observing the system's development behavior, making it weaker evidence than an independent, human-blinded benchmark.
- **Structure extraction is heuristic and tuned to three documents**: Other layouts fall back to flat chunking, and gate thresholds must be re-calibrated when new documents are introduced.
- **Ragas faithfulness limitations**: Automated Ragas faithfulness cannot detect answers that are faithful to the wrong document; hand-labelled correctness against source texts is the primary metric.
- **Quota constraints**: Runs operate on free API tiers; quota limits (500 requests/day on Gemini Flash Lite) constrained how many evaluation iterations were possible.

---

## Core Architecture

```
                                  [ User Query ]
                                         │
                   ┌─────────────────────┴─────────────────────┐
                   ▼                                           ▼
         [ Leaf Section Index ]                      [ Dense Vector Search ]
         BM25 + Path Embeddings                      ChromaDB (MiniLM-L6-v2)
                   │                                           │
                   └─────────────────────┬─────────────────────┘
                                         ▼
                            [ Reciprocal Rank Fusion ]
                           Top candidates pool (RRF_K=60)
                                         │
                                         ▼
                         [ Cross-Encoder Reranker ]
                      (ms-marco-MiniLM-L-6-v2 scoring)
                                         │
                                         ▼
                       [ Two-Pronged Confidence Gate ]
                      Score Floor: ABSTAIN_MIN_SCORE = -3.0
                      Margin Gap:  ROUTE_MARGIN = 3.5
                                   /           \
                 Top score < floor OR          Top score >= floor AND
                 Top doc margin < 3.5          Top doc margin >= 3.5
                         /                               \
                        ▼                                 ▼
           [ Gate Abstention Message ]            [ Document-Routed Context ]
           (0 LLM API calls, saves quota)         (Filtered to winner document)
                                                          │
                                                          ▼
                                                  [ LLM Generation ]
                                                  Grounded Answer + Citations
```

### A. Hierarchical Structure-Aware Chunking (`retrieval/structure.py`)
- Standard chunkers break documents at arbitrary character boundaries, slicing parameter tables and disconnecting sub-headings from their parent documents.
- STAIR parses document layout into semantic sections and prepends contextual breadcrumbs to chunk text:
  ```
  [DOC-20260729-WA0002 | 20CE32071 Green Buildings > Unit IV: Building Hydrologic System and Material Loops]
  Energy policy act of 1992 - High performance building hydrologic strategy...
  ```
- **Real-World Impact**: In baseline chunking, Unit IV in *Green Buildings* collided with Unit IV in *Project Management & Financing* (`q045`), answering with project financing terms. STAIR's course-code extractor isolated all 69 courses across 754 discrete leaf sections with **zero course collisions**.

### B. Two-Pronged Confidence Gate (`retrieval/gate.py`)
When queries are ambiguous across multiple documents (e.g., *"What objective concerns user interfaces?"*), rerankers often assign a moderately positive score to an irrelevant document simply because both mention "user interfaces".
STAIR addresses this without fine-tuning:
1. **Score Floor (`ABSTAIN_MIN_SCORE = -3.0`)**: Abstains when the best candidate chunk fails minimum semantic alignment with the query.
2. **Document Margin Gap (`ROUTE_MARGIN = 3.5`)**: Compares the top reranker score of the winning document against the runner-up document.
   - If `top_score - runner_up_score >= 3.5`: The system routes strictly to the winning document, stripping out distractor chunks from runner-up documents.
   - If `top_score - runner_up_score < 3.5`: The query is flagged as cross-document ambiguous. The gate immediately returns:
     > *"I could not find enough information in the provided documents to answer this question confidently. Your question matches more than one document (dt documentation.pdf, doc-20260729-wa0002.pdf); please say which one you mean."*
3. **Zero-Quota Cost**: Abstained queries skip the LLM generation stage entirely, preventing hallucination while preserving API quotas.

---

## Calibration & Trade-Off Curve (`evaluation/calibrate_gate.py`)

The gate thresholds were swept locally with zero API calls by evaluating the candidate reranker scores on the 50-question calibration set:

```
ABSTAIN_MIN_SCORE sweep (abstain if top score < threshold)
 threshold | wrong caught | answerable refused (coverage lost)
     -6.29 |     3/5      |     0/45                          
     -2.12 |     4/5      |     0/45                          
      1.07 |     5/5      |     5/45                          

ROUTE_MARGIN sweep (abstain as 'ambiguous' if margin < threshold)
 threshold | wrong caught | answerable refused (coverage lost)
      0.00 |     0/5      |     0/45                          
      2.00 |     1/5      |     1/45                          
      3.50 |     5/5      |     1/45                          
      6.00 |     4/5      |     4/45                          
```

Setting `ABSTAIN_MIN_SCORE = -3.0` and `ROUTE_MARGIN = 3.5` eliminated all 5 known wrong-document answers in-sample while sacrificing only 1 answerable question (`q014`, which was genuinely ambiguous between two documents), achieving **86.0% coverage with 0 wrong answers**.

---

## Reproduction & Setup

### Environment Configuration (`.env`)
```bash
GEMINI_API_KEY="your-api-key"
GEMINI_GEN_MODEL="gemini-3.5-flash-lite"
GENERATOR=gemini
USE_STAIR=1
ROUTE_MARGIN=3.5
ABSTAIN_MIN_SCORE=-3.0
```

### Running the Evaluations
```bash
# 1. Run local gate calibration sweep (no LLM calls)
python evaluation/calibrate_gate.py

# 2. Run held-out evaluation runner (thresholds frozen)
python evaluation/run_heldout.py

# 3. Score held-out benchmark
python evaluation/run_heldout.py --score
```
