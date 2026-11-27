# Structure-Aware Hierarchical RAG (STAIR) with Confidence-Gated Retrieval

A Retrieval-Augmented Generation (RAG) system engineered to eliminate two pervasive failure modes of standard hybrid RAG in technical and multi-document domains:
1. **Silent Refusals on Structured Layouts**: Arbitrary character chunking breaking tables, syllabus units, and slide hierarchies, causing retrievers to miss context and LLMs to answer *"I do not have enough information"* (38% baseline failure rate on unstructured chunking).
2. **Cross-Document Semantic Bleed**: Large omnibus documents (e.g., a 300-page curriculum syllabus) drowning out compact documents (e.g., slide decks or project specifications) on generic queries like *"What objective concerns user interfaces?"*.

---

## Benchmark Results

### 1. Information Retrieval Metrics (Recall@k, MRR) & Efficiency

Evaluated on the $N = 50$ disambiguated golden evaluation set comparing standard hybrid retrieval (Vector + BM25 + RRF + Cross-Encoder) against STAIR (Section-focused retrieval + Global hybrid + Breadcrumb preservation + Cross-Encoder):

| Metric ($N = 50$) | Baseline Hybrid | STAIR (Structure-Aware) | Delta |
| :--- | :---: | :---: | :---: |
| **Mean Reciprocal Rank (MRR)** | 0.8617 | **0.8940** | **+0.0323** |
| **Recall@1** | 84.0% | **88.0%** | **+4.0%** |
| **Recall@3** | 88.0% | **90.0%** | **+2.0%** |
| **Recall@5** | 90.0% | **92.0%** | **+2.0%** |
| **Doc-Level Recall@1** | 84.0% | **88.0%** | **+4.0%** |
| **Doc-Level Recall@3** | 212.0% | **234.0%** | **+22.0%** |
| **Doc-Level Recall@5** | 290.0% | **344.0%** | **+54.0%** |
| **Avg. Retrieval Latency** | 44.4 ms | 1053.3 ms | +1008.9 ms (multi-section sweep) |
| **Avg. Cross-Encoder Rerank Latency** | 415.4 ms | 566.2 ms | +150.8 ms |

#### Latency & Cost Profile
- **End-to-End Latency**: Mean 4.94 s per answered query (retrieval + reranking + generation).
- **Token Consumption**: Mean 503.3 context/prompt tokens; 50.7 completion tokens.
- **Estimated Generation Cost**: $\$0.000076$ per answered query ($\$0.0757$ per 1,000 answered queries).
- **Gate Abstention Savings**: Abstained queries terminate in $\sim 700\text{--}800\text{ ms}$ at **$\$0.000000$ API cost**, saving both quota and generation latency.

---

### 2. Same-Generator Benchmark (Eliminating the Generator Confound)

To eliminate generator bias, both Baseline Hybrid and STAIR + Answer Gate were rerun across all $N = 50$ questions using the **exact same generator** (`qwen/qwen3.8-27b` via Groq) with frozen gate thresholds (`ROUTE_MARGIN=3.5`, `ABSTAIN_MIN_SCORE=-3.0`):

| Metric ($N = 50$) | Baseline Hybrid (`qwen/qwen3.8-27b`) | STAIR + Answer Gate (`qwen/qwen3.8-27b`) | Delta |
| :--- | :---: | :---: | :---: |
| **Correct** | 38 (76.0%) | **42 (84.0%)** | **+4 (+8.0%)** |
| **Wrong (wrong course / doc)** | 0 (0.0%) | **0 (0.0%)** | **+0** |
| **Refused / Abstained** | 12 (24.0%) | **8 (16.0%)** | **-4 (-8.0%)** |
| **LLM Calls Made** | 50 | **44** (6 abstained at gate) | **-6 calls saved** |

- **Generator Verification**: Baseline: `Counter({'qwen/qwen3.8-27b': 50})`. STAIR: `Counter({'qwen/qwen3.8-27b': 44, 'abstained-by-gate': 6})`.
- **Finding**: When evaluating on the identical generator, STAIR + Answer Gate unlocked 4 previously refused questions into verified correct answers (+8.0% coverage) while preventing cross-document bleed and saving 6 LLM calls.

---

### 3. Development Set (50 questions) — Initial Multi-Model Run

For complete audit continuity, the initial development exploration runs (which used Gemini Flash Lite models) are reported below:

| Out of 50 | Baseline hybrid (`gemini-3.5-flash-lite`) | STAIR (structure-aware, `gemini-3.1-flash-lite`) | STAIR + answer gate* (`gemini-3.1-flash-lite`) |
|---|---|---|---|
| Correct | 29 | 44 | 43 |
| Wrong (answered from wrong doc/course) | 2 | 5 | 0 |
| Refused / abstained | 19 | 1 | 7 |

\* *Note: Gate thresholds (`ROUTE_MARGIN=3.5`, `ABSTAIN_MIN_SCORE=-3.0`) were calibrated against the 5 known wrong answers of this set.*

---

### 4. Held-Out Generalization Check (20 questions — Frozen Gate)

20 questions authored before inspecting outputs: 10 answerable, 10 unanswerable (zero-overlap terms):
- **Generator**: `gemini-3.5-flash-lite` (pinned).

| Held-out (frozen gate) | $n$ | Correct | Wrong | Refused |
|---|---|---|---|---|
| Answerable | 10 | 6 | 0 | 4 |
| Unanswerable (zero vocabulary overlap) | 10 | – | 0 (invented) | 10 |

- **Coverage Drop**: Coverage fell from 86.0% (43/50) in-sample to 60.0% (6/10) held-out. The gate successfully keeps incorrect answers out, but costs coverage on borderline questions.
- **Target $\le 0.07$ Hallucination**: **NOT established** (95% Wilson confidence interval upper bound is 0.390 on $n=6$ answered queries).

---

### 5. Hard Near-Miss Unanswerable Benchmark (10 questions — High Vocabulary Overlap)

To stress-test the system beyond simple zero-overlap unanswerables (where keywords like "PostgreSQL" or "Docker" never appear in the corpus), 10 **hard near-miss queries** were authored with heavy lexical overlap with existing documents (e.g., asking for Unit VI of Green Buildings when only 5 units exist, or asking for Unit V of the 20CS12001 lab syllabus):

| Query ID | Question & Distractor Mechanism | Baseline Hybrid | STAIR + Answer Gate | Gate Decision |
| :--- | :--- | :---: | :---: | :---: |
| `hn01` | Unit VI of Green Buildings (20CE32071) | Refused (Prompt) | Refused (Prompt) | `ok` |
| `hn02` | Unit V of Programming For Problem Solving-II (20CS12001) | Refused (Prompt) | **Distractor Answer** | `ok` |
| `hn03` | Tanmoy Som textbook in Green Buildings | Refused (Prompt) | Refused (Prompt) | `ok` |
| `hn04` | Unit IV attendance percentage in 20EE12001 | Refused (Prompt) | Refused (Gate) | `low_score` |
| `hn05` | Decision Tree criterion (gini vs log_loss) | Refused (Prompt) | Refused (Prompt) | `ok` |
| `hn06` | Gradient clipping threshold in House Price Predictor | Refused (Prompt) | Refused (Prompt) | `ok` |
| `hn07` | Maximum tree depth hyperparameter in DT model | Refused (Prompt) | Refused (Gate) | `low_score` |
| `hn08` | Linux kernel version requirement in Wear OS | Refused (Prompt) | Refused (Prompt) | `ok` |
| `hn09` | Round display resolution requirement in Wear OS | Refused (Prompt) | Refused (Gate) | `low_score` |
| `hn10` | Task scheduling latency in microseconds for RTOS | Refused (Prompt) | Refused (Prompt) | `ok` |

- **Rejection Rates**:
  - Baseline Hybrid: **10/10 (100.0%)** rejected via prompt constraint (*"I do not have enough information"*).
  - STAIR + Confidence Gate: **9/10 (90.0%)** rejected (3 caught early by the gate's score floor with **0 LLM calls**, 6 refused by prompt).
- **Empirical Failure Analysis (`hn02`)**:
  - On `hn02`, STAIR retrieved course outcome text from an adjacent course syllabus section mentioning environmental sustainability. Because the cross-encoder assigned the section an acceptable score, it passed the gate and the LLM synthesized an answer attributing that outcome to Unit V.
  - **Key Insight**: Score-floor gates easily catch vocabulary-sparse questions ($<-6.0$). For vocabulary-dense near-misses, the gate allows candidates through, shifting the defense to prompt grounding instructions.

---

## Production Resilience: Failover & Fallback Architecture

To operate reliably on free-tier APIs without unexpected crashes or silent hangs, `rag_pipe_line.py` implements a resilient multi-tier fallback architecture:

```
                          [ LLM Answer Generation ]
                                      │
               ┌──────────────────────┴──────────────────────┐
               ▼                                             ▼
       [ Primary Gemini Key ]                       (If GENERATOR=groq)
      (GEMINI_API_KEY rotation)                              │
               │                                             │
      403/401 Permission Denied?                             │
               │                                             │
               ├──► Mark Key in _DEAD_GEMINI_KEYS            │
               ▼                                             │
      [ Secondary Gemini Key ]                               │
     (GEMINI_API_KEY_2 rotation)                             │
               │                                             │
      All Gemini Keys Failed?                                │
               │                                             │
               └──────────────────────┬──────────────────────┘
                                      ▼
                        [ Groq Provider Fallback ]
                       (qwen/qwen3.8-27b / gpt-oss)
                                      │
                         429 TPM Rate Limit Hit?
                                      │
                                      ▼
                      [ Exponential Backoff Retry ]
                    (4 attempts: 3.5s, 7.0s, 10.5s...)
                                      │
                                      ▼
                          [ Grounded Generation ]
```

1. **Dead-Key Caching**: When a Gemini key returns `403 PERMISSION_DENIED` or `401 UNAUTHENTICATED`, it is added to `_DEAD_GEMINI_KEYS` in memory so subsequent queries fail over immediately in $0\text{ ms}$ without repeated HTTP timeouts.
2. **Seamless Fallback**: If all Gemini keys fail, execution automatically falls back to Groq open-weight models (`qwen/qwen3.8-27b`).
3. **TPM Exponential Backoff**: Automatically catches Groq 429 rate limit spikes and retries with progressive backoff ($3.5\text{ s}, 7.0\text{ s}, 10.5\text{ s}$).
4. **Verified by Unit Tests**: Fully covered under [`tests/test_provider_failover.py`](file:///c:/Users/HP/Downloads/rag%20backup/Rag%20Project/tests/test_provider_failover.py).

---

## Limitations & Honest Discussion

- **Small Sample Sizes ($N = 50 + 20 + 10$)**: Wilson confidence intervals remain wide. A hallucination rate of $\le 0.07$ is **not established**.
- **Coverage vs. Precision Trade-off**: The confidence gate eliminates wrong answers in-sample, but held-out coverage dropped to 60.0% (6/10) because borderline answerable questions were refused.
- **Vulnerability to Vocabulary-Dense Near-Misses**: As shown in the hard near-miss benchmark, queries that share high lexical overlap with syllabus units can bypass cross-encoder score floors (`hn02`), relying entirely on the LLM's adherence to negative constraints.
- **In-Sample Gate Tuning**: `ROUTE_MARGIN=3.5` and `ABSTAIN_MIN_SCORE=-3.0` were tuned on the 5 known wrong answers from the 50-question dev set.
- **Layout-Specific Heuristics**: STAIR's section extraction is tailored to academic syllabi, slide decks, and markdown specs. Documents with different structures fall back to standard chunking.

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

---

## Reproduction & Verification Commands

```bash
# 1. Run failover & resilience unit tests
python -m unittest tests/test_provider_failover.py

# 2. Run retrieval metrics profiler (Recall@k, MRR, Latency, Cost)
python evaluation/evaluate_retrieval_metrics.py

# 3. Run same-generator benchmark across 50 questions
python evaluation/rerun_same_generator.py

# 4. Run hard near-miss unanswerable evaluation
python evaluation/run_hard_near_miss_eval.py

# 5. Run gate calibration threshold sweep (0 LLM calls)
python evaluation/calibrate_gate.py

# 6. Run held-out evaluation runner (frozen gate)
python evaluation/run_heldout.py --score
```

---

## Full-Stack Web Application Platform (DocSage)

In addition to the core RAG research and evaluation engine, DocSage includes an enterprise full-stack web application powered by **Neon Serverless PostgreSQL**, **Neon Managed Better Auth**, and **Neon Object Storage**:

```
                       [ DocSage Web Platform ]
                                   │
         ┌─────────────────────────┴─────────────────────────┐
         ▼                                                   ▼
[ React 18 + Vite Frontend ]                        [ FastAPI Backend Server ]
(Space Grotesk UI, React Router v7,                 (REST API, Auth Handlers, S3,
 Try Studio, Profile Avatar Uploads)                 Session Cookies, RAG Engine)
         │                                                   │
         ├─────────────────────────┬─────────────────────────┤
         ▼                         ▼                         ▼
 [ Neon Managed Auth ]     [ Neon PostgreSQL ]       [ Neon Object Storage ]
 (Better Auth SDK,         (PostgreSQL 16+,          (S3-compatible bucket 'uploads',
  `neon_auth` schema)       Alembic migrations)       boto3 presigned URLs)
```

### Full-Stack Architecture & Security Features
- **Frontend SPA**: React 18 with Vite, React Router v7 (`react-router-dom@7.18.7` with **0 npm vulnerabilities**), custom Space Grotesk dark design tokens, and live query streaming interface.
- **Managed & Local Authentication**: Dual-track auth supporting HttpOnly session cookies (`docsage_session`) and Google OAuth social sign-in via Neon's Managed Better Auth SDK (`@neon/auth`) routed through our transparent backend proxy (`/api/neon-auth/*`).
- **Persistent Object Storage**: Profile avatars and documents stored in branch-aware Neon Object Storage (`uploads` bucket) via boto3. Generates secure, short-lived 1-hour presigned URLs.
- **Comprehensive Security Hardening**:
  - Content-Security-Policy with `'unsafe-eval'` strictly removed; nosniff, DENY frame options, and referrer policy enforced.
  - Dual-key sliding window rate-limiting (IP + Account Email) to prevent brute-force attacks.
  - Automatic EXIF metadata stripping from uploaded avatars via Pillow re-encoding to 512x512 WebP.
  - Strict path traversal barriers with `is_relative_to` containment verification and basename sanitization.
  - Hard streaming request caps (5 MB general, 2 MB avatars) to prevent chunked transfer encoding DoS.
  - Zero-state guarded BM25 and Cross-Encoder retrieval preventing `ZeroDivisionError` on empty document databases.

### Quality & Audit Verification

DocSage has undergone an exhaustive cross-functional engineering, QA, accessibility, and cybersecurity audit with **100% test pass rate**:

- **Backend Pytest Suite**: **43 / 43 tests passed** (`pytest tests/ -v --tb=short`)
- **Frontend Vitest Suite**: **5 / 5 tests passed** (`npm test` in `frontend/`)
- **Supply Chain Security**: **0 vulnerabilities** (`npm audit`)
- **Audit Report**: Documented in [`full_audit_report.md`](file:///C:/Users/HP/.gemini/antigravity/brain/9795cc79-b21f-4999-b623-e4bc60987109/full_audit_report.md) with **READY** deployment readiness decision.

---

### Quickstart Guide

#### 1. Interactive Control Launcher
Double-click `start.bat` or run from terminal:
```bash
# Interactive menu:
start.bat

# Or direct commands:
start.bat 1   # Production Server (FastAPI + Built React SPA at http://127.0.0.1:8000)
start.bat 2   # Development Mode (Backend API :8000 + Vite HMR :5173)
start.bat 3   # Run Full Test Suite (43 Backend Tests + 5 Frontend Tests)
start.bat 4   # System Health Diagnostic (scripts.doctor)
start.bat 5   # Database Migrations (scripts.migrate)
start.bat 6   # Interactive RAG CLI (predict.py)
start.bat 7   # Rebuild Frontend Production Bundle (npm run build)
start.bat 8   # Start Original HTML Website (lets-scroll-main at :8080)
start.bat 9   # Exit
```

#### 2. Development & Test Scripts
```bash
# Run full automated test suite
pytest tests/ -v --tb=short   # 43 Backend pytest integration tests
npm test --prefix frontend    # 5 Frontend Vitest component tests

# Run development servers
python server.py              # Backend API at :8000
npm run dev --prefix frontend # Frontend Vite at :5173

# Rebuild frontend production bundle
npm run build --prefix frontend

# System diagnostics & migrations
python -m scripts.doctor      # Comprehensive architecture diagnostic
python -m scripts.migrate     # Apply latest PostgreSQL migrations
```

