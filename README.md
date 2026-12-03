# DocSage: Structure-Aware Hierarchical RAG (STAIR) with Confidence-Gated Retrieval

DocSage is a Retrieval-Augmented Generation (RAG) system engineered to reduce silent refusals on structured layouts (tables, syllabi, slides) and mitigate cross-document semantic bleed in technical and multi-document domains.
The system implements Structure-Aware Information Retrieval (STAIR) principles (inspired by hierarchical document representation research, e.g., Chen et al., *STAIR: Structure-Aware Information Retrieval*) paired with a two-stage cross-encoder confidence gate to balance grounded retrieval precision with generation coverage.

---

## Executive Benchmark Summary

| Evaluation Benchmark | Sample Size ($N$) | Generator Model | Baseline Hybrid | STAIR + Answer Gate | Primary Finding |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Information Retrieval (Recall@5)** | 50 | N/A (Retriever only) | 90.0% | **92.0%** (+2.0%) | Top-5 retrieval is strong in both systems; STAIR preserves logical section boundaries. |
| **Same-Generator End-to-End** | 50 | `qwen/qwen3.8-27b` | 38/50 (76.0%) correct | **42/50 (84.0%)** correct | +4 correct answers (+8.0%), which is modest and well within noise on $N=50$. Saved 6 LLM calls. |
| **Development Exploration (Multi-Model)** | 50 | `gemini-3.1-flash-lite` | 29/50 (58.0%) correct | **43/50 (86.0%)** correct | *Not directly comparable.* Baseline suffered 19 prompt refusals on fragmented chunks. |
| **Held-Out Generalization (Frozen Gate)** | 20 | `gemini-3.1-flash-lite` | — | 6/10 answerable correct (60.0%) | Gate prevented hallucinations on unanswerable queries, but answerable coverage dropped from 86% to 60%. |
| **Hard Near-Miss Unanswerable** | 10 | `gemini-3.1-flash-lite` | 10/10 refused (prompt) | 9/10 refused (3 gate, 6 prompt) | Gate rejected 3 vocabulary-sparse queries early; 1 vocabulary-dense query passed gate and caused a distractor answer (`hn02`). |
| **Combined 80-Question Benchmark** | 80 | `gemini-3.5-flash-lite` + Groq | 68/80 sound (6.7% refusal) | **71/80 sound (1.7% refusal)** | False refusals dropped from 6.7% to 1.7% with 0 hallucinations across all 20 unanswerable questions. |
| **Comprehensive 300-Question Final Audit** | 300 | `gemini-3.5-flash-lite` | 177/200 (88.5%) correct | **188/200 (94.0%) correct** | **0.3% hallucination rate** (1 in 300, 95% CI 0.1–1.9%). **0 / 191** invented facts. Overall Audit Score: **7.8 / 10**. |

### Quick Links
- [Detailed Benchmark Results](#detailed-benchmark-results)
  - [1. Information Retrieval Metrics & Efficiency](#1-information-retrieval-metrics-recallk-mrr--efficiency)
  - [2. Same-Generator Benchmark](#2-same-generator-benchmark-controlling-for-the-generator)
  - [3. Development Exploration Runs](#3-development-exploration-runs-50-questions--exploratory-multi-model)
  - [4. Held-Out Generalization Check](#4-held-out-generalization-check-20-questions--frozen-gate)
  - [5. Hard Near-Miss Unanswerable Benchmark](#5-hard-near-miss-unanswerable-benchmark-10-questions--high-vocabulary-overlap)
  - [6. Full 80-Question Benchmark with Multi-Layer Hallucination Defense](#6-full-80-question-benchmark-with-multi-layer-hallucination-defense)
  - [7. Comprehensive 300-Question Final Audit Benchmark](#7-comprehensive-300-question-final-audit-benchmark)
- [Production Resilience: Failover & Fallback Architecture](#production-resilience-failover--fallback-architecture)
- [Limitations & Honest Discussion](#limitations--honest-discussion)
- [Core Architecture](#core-architecture)
- [Reproduction & Verification Commands](#reproduction--verification-commands)
- [Full-Stack Web Application (DocSage)](#full-stack-web-application-docsage)
- [Quickstart Guide](#quickstart-guide)

---

## Detailed Benchmark Results

### 1. Information Retrieval Metrics (Recall@k, MRR) & Efficiency

Evaluated on the $N = 50$ disambiguated golden evaluation set comparing standard hybrid retrieval (Vector + BM25 + RRF + Cross-Encoder) against STAIR (Section-focused retrieval + Global hybrid + Breadcrumb preservation + Cross-Encoder):

| Metric ($N = 50$) | Baseline Hybrid | STAIR (Structure-Aware) | Delta |
| :--- | :---: | :---: | :---: |
| **Mean Reciprocal Rank (MRR)** | 0.8617 | **0.8940** | **+0.0323** |
| **Recall@1** | 84.0% | **88.0%** | **+4.0%** |
| **Recall@3** | 88.0% | **90.0%** | **+2.0%** |
| **Recall@5** | 90.0% | **92.0%** | **+2.0%** |
| **Avg. Retrieval Latency** | 44.4 ms | 1053.3 ms | +1008.9 ms (multi-section sweep) |
| **Avg. Cross-Encoder Rerank Latency** | 415.4 ms | 566.2 ms | +150.8 ms |

#### Defining a Retrieval "Hit" vs. Why the Baseline Refused
- **"Hit" Definition**: In this retrieval benchmark, a "hit" is defined as any candidate chunk in the top-$k$ that originates from the gold target document and section. Under this definition, standard hybrid retrieval already achieves a high **90.0% Recall@5**.
- **Resolving the Apparent Contradiction**: If baseline retrieval placed relevant chunks in the top 5 for 90% of questions, why did the baseline end-to-end pipeline refuse 24–38% of questions depending on the generator?
  - Empirical error analysis reveals that refusals were **not primarily caused by retriever misses**.
  - Rather, refusals were driven by the generation prompt's hyper-strict refusal clause: *"If the retrieved context does not contain enough information to fully answer the question, respond EXACTLY with: 'I could not find enough information...'"*.
  - When naive fixed-size character chunking splits a table, course unit, or slide across chunk boundaries, the retriever returns a partial fragment. Even though the fragment counts as a retrieval "hit", the LLM strictly adheres to the prompt constraint and refuses to answer because key columns or concluding sentences are missing.
  - STAIR addresses this problem by keeping structural units (Markdown tables, syllabus units, section breadcrumbs) intact so the LLM receives complete semantic units.

#### Latency & Cost Profile
- **End-to-End Latency**: Mean 4.94 s per answered query (retrieval + reranking + generation).
- **Token Consumption**: Mean 503.3 context/prompt tokens; 50.7 completion tokens.
- **Estimated Generation Cost**: $\$0.000076$ per answered query ($\$0.0757$ per 1,000 answered queries).
- **Gate Abstention Savings**: Abstained queries terminate in $\sim 700\text{--}800\text{ ms}$ at **$\$0.000000$ API cost**, saving both quota and generation latency.

---

### 2. Same-Generator Benchmark (Controlling for the Generator)

To isolate retrieval and gating performance from model variance, both Baseline Hybrid and STAIR + Answer Gate were evaluated across all $N = 50$ questions using the **exact same generator** (`qwen/qwen3.8-27b` via Groq) with frozen gate thresholds (`ROUTE_MARGIN=3.5`, `ABSTAIN_MIN_SCORE=-3.0`):

| Metric ($N = 50$) | Baseline Hybrid (`qwen/qwen3.8-27b`) | STAIR + Answer Gate (`qwen/qwen3.8-27b`) | Delta |
| :--- | :---: | :---: | :---: |
| **Correct** | 38 (76.0%) | **42 (84.0%)** | **+4 (+8.0%)** |
| **Wrong (wrong course / doc)** | 0 (0.0%) | **0 (0.0%)** | **+0** |
| **Refused / Abstained** | 12 (24.0%) | **8 (16.0%)** | **-4 (-8.0%)** |
| **LLM Calls Made** | 50 | **44** (6 abstained at gate) | **-6 calls saved** |

- **Generator Verification**: Baseline: `Counter({'qwen/qwen3.8-27b': 50})`. STAIR: `Counter({'qwen/qwen3.8-27b': 44, 'abstained-by-gate': 6})`.
- **Honest Finding on Generator Impact**:
  - The choice of generator had a larger impact on correctness than the retrieval method: switching the baseline generator from `gemini-3.1-flash-lite` to `qwen/qwen3.8-27b` raised correct answers from 29 to 38 (+9).
  - On the same Qwen generator, STAIR plus the gate added 4 more correct answers (42 vs 38), which is modest and well within sample noise on 50 questions.
  - Both systems had 0 wrong answers on this run (0.0%), so this test did not demonstrate a difference in cross-document bleed on this particular dataset; the primary gain was unlocking 4 answers previously refused due to fragmented chunks while saving 6 LLM calls via early gate abstention.

---

### 3. Development Exploration Runs (50 questions — Exploratory Multi-Model)

> **Note**: *The runs in this table are not directly comparable due to differing generator models and development iterations. They are preserved for historical audit continuity.*

| Out of 50 | Baseline hybrid (`gemini-3.1-flash-lite`) | STAIR (`gemini-3.1-flash-lite`) | STAIR + answer gate* (`gemini-3.1-flash-lite`) |
|---|---|---|---|
| Correct | 29 | 44 | 43 |
| Wrong (answered from wrong doc/course) | 2 | 5 | 0 |
| Refused / abstained | 19 | 1 | 7 |

\* *Gate thresholds (`ROUTE_MARGIN=3.5`, `ABSTAIN_MIN_SCORE=-3.0`) were calibrated against the 5 known wrong answers of this initial exploration set.*

---

### 4. Held-Out Generalization Check (20 questions — Frozen Gate)

20 questions authored before inspecting outputs: 10 answerable, 10 unanswerable (zero-overlap terms), evaluated with `gemini-3.1-flash-lite` and frozen gate thresholds:

| Held-out (frozen gate) | $n$ | Correct | Wrong | Refused |
|---|---|---|---|---|
| Answerable | 10 | 6 | 0 | 4 |
| Unanswerable (zero vocabulary overlap) | 10 | – | 0 (invented) | 10 |

- **Coverage Drop**: Coverage fell from 86.0% (43/50) in-sample to 60.0% (6/10) on held-out answerable questions. While the gate prevented hallucinations, it rejected borderline answerable queries.
- **Target $\le 0.07$ Hallucination**: **NOT established** (the 95% Wilson confidence interval upper bound is 0.390 on $n=6$ answered queries).

---

### 5. Hard Near-Miss Unanswerable Benchmark (10 questions — High Vocabulary Overlap)

To test system boundaries beyond zero-overlap queries, 10 **hard near-miss queries** were authored with high lexical overlap to existing documents (e.g., requesting "Unit VI" of a 5-unit syllabus):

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
  - Baseline Hybrid: **10/10 (100.0%)** rejected via prompt constraint (*"I could not find enough information..."*).
  - STAIR + Confidence Gate: **9/10 (90.0%)** rejected (3 caught early by the gate's score floor with **0 LLM calls**, 6 refused by prompt).
- **Empirical Failure Analysis (`hn02`)**:
  - On `hn02`, STAIR retrieved course outcome text from an adjacent course syllabus section mentioning environmental sustainability. Because the cross-encoder assigned the section an acceptable score, it passed the gate and the LLM synthesized an answer attributing that outcome to Unit V.
  - **Key Insight**: Score-floor gates reliably intercept vocabulary-sparse questions ($<-6.0$). For vocabulary-dense near-misses, the gate allows candidates through, shifting the defense to negative prompt constraints and strict grounding.

---

### 6. Full 80-Question Benchmark with Multi-Layer Hallucination Defense

To eliminate false refusals while stopping semantic bleed on near-miss queries, the production pipeline incorporates three post-generation defense mechanisms:
1. **Subject Anchor Verification (`ANCHOR_CHECK=1`)**: Extracts explicit subject entities from queries (course codes like `20CE32071`, unit indicators, Title Case topics) and verifies they exist in cited or top-level section excerpts.
2. **Post-Generation LLM Fact-Checking (`VERIFY_LLM=1`)**: Second-pass LLM audit that validates every generated assertion sentence-by-sentence against retrieved context, stripping unsupported claims or abstaining entirely.
3. **List Continuation Expansion (`LIST_CONTINUATION=1`)**: Dynamically attaches subsequent chunks when a retrieved excerpt concludes with an incomplete list introducer (`"... includes:"`), ensuring complete enumeration.

Evaluated across the entire combined benchmark suite ($N = 80$: 50 Golden Disambiguated + 20 Held-Out + 10 Hard Near-Miss):

| Metric ($N = 80$) | Pre-Audit Baseline | Post-Audit + Hallucination Defense | Delta |
| :--- | :---: | :---: | :---: |
| **Answerable Refusal Rate** | 6.7% (4/60) | **1.7% (1/60)** | **-5.0%** (False refusals resolved) |
| **Unanswerable Abstain Rate** | 100.0% (20/20) | **100.0% (20/20)** | **0.0%** (**0 hallucinations**) |
| **Unanswerable Answered (Bleed)**| 0 / 20 | **0 / 20** | **0.0%** |
| **Invalid Citation Rate** | 0.0% | **0.0%** | Strict citation formatting maintained |
| **Mean Lexical Support Score** | 0.974 | **0.984** | **+0.010** |
| **Golden Token Recall** | 80.9% | **88.6%** | **+7.7%** (Substantially more complete answers) |
| **Sound Outcomes (Correct + Refusals)** | 68 / 80 (85.0%) | **71 / 80 (88.8%)** | **+3 answers** (51 correct, 6 partial, 20 correct refusals) |

---

### 7. Comprehensive 300-Question Final Audit Benchmark

Conducted on a 300-question benchmark across four public technical documents using `gemini-3.5-flash-lite` comparing original pre-audit settings against final production settings:

| Measure | Original Settings | Final Settings | Delta |
| :--- | :---: | :---: | :---: |
| **Hallucination Rate (all 300 questions)** | 2 (0.7%) | **1 (0.3%)** | **-0.4%** (95% CI: 0.1–1.9%) |
| **Invented or Misattributed Facts** | 1 of 181 | **0 of 191 (0.0%)** | **-1 (0 fabricated claims)** |
| **Unanswerable Questions Answered** | 1 of 100 | **1 of 100** | Strict boundary enforcement |
| **Answerable Questions Correct** | 177 / 200 (88.5%) | **188 / 200 (94.0%)** | **+11 correct (+5.5%)** |
| **Answerable Questions Refused** | 20 | **10** | **-10 false refusals (-50%)** |
| **Median Answer Latency** | 2.0 s | 2.9 s | +0.9 s (LLM verify & anchor overhead) |

#### Overall Project Rating: 7.8 / 10
*Independent Evaluation Rubric (Report: `DocSage_300Q_Evaluation.pdf` / `final_review_300.csv`)*

| Evaluation Area | Score | Assessment |
| :--- | :---: | :--- |
| **Hallucination Control** | **9.5 / 10** | 0.3% hallucination rate across 300 questions; 0 fabricated facts in 191 generated answers. |
| **Accuracy** | **8.5 / 10** | 94.0% correct on answerable questions; verified by manual spot-checks. |
| **Engineering and Tests** | **8.0 / 10** | 107 passing backend integration tests, robust fallback, clean test separation. |
| **Retrieval** | **7.0 / 10** | Primary remaining bottleneck: 6/10 remaining refusals failed to retrieve relevant evidence. |
| **Reliability** | **6.5 / 10** | Zero fatal crashes; seamless provider fallback from primary Gemini to secondary and Groq. |
| **Security** | **6.5 / 10** | Secure session cookies, Neon proxying, CSP headers, rate-limiting, and upload sanitization. |
| **Production Operations** | **4.0 / 10** | Logging, distributed tracing, automated deployment workflows, and metrics instrumentation remain as future work. |

#### Analysis of Remaining Failure Modes & Roadmap
- **The Sole Hallucination (`u045`)**: Asked how the API Top 10 handles serverless security, the system quoted real text from the adjacent ASVS document rather than declining on the missing topic. Nothing was invented, but cross-document bleed occurred.
- **Retrieval Bottleneck**: In 6 of the 10 remaining refusals, the relevant passage never made it into the top reranked chunks. Reworded queries with low literal keyword overlap were the most challenging (44/49 correct).
- **Next Engineering Priorities**:
  1. *Query Rewriting & Expansion*: Generate synonym-expanded queries prior to BM25 and vector search.
  2. *Document-Scoped Routing*: Explicitly constrain chunk candidates to the named document when queries explicitly specify the source (eliminating cross-document leaks like `u045`).

---

## Production Resilience: Failover & Fallback Architecture

To operate reliably on free-tier APIs without unexpected crashes or silent hangs, `rag_pipe_line.py` implements a multi-tier fallback architecture:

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
4. **Verified by Unit Tests**: Covered under [tests/test_provider_failover.py](tests/test_provider_failover.py).

---

## Limitations & Honest Discussion

- **Small Sample Sizes ($N = 50 + 20 + 10$)**: Wilson confidence intervals remain wide. A hallucination rate of $\le 0.07$ is **not established**.
- **Coverage vs. Precision Trade-off**: The confidence gate reduces wrong answers in-sample, but held-out coverage dropped to 60.0% (6/10) because borderline answerable questions were refused.
- **Vulnerability to Vocabulary-Dense Near-Misses**: As demonstrated in `hn02`, queries with high lexical overlap can bypass cross-encoder score floors, placing reliance on LLM prompt adherence.
- **In-Sample Gate Tuning**: `ROUTE_MARGIN=3.5` and `ABSTAIN_MIN_SCORE=-3.0` were tuned on the 5 known wrong answers from the 50-question dev set.
- **Layout-Specific Heuristics**: STAIR's section extraction is tailored to academic syllabi, slide decks, and markdown specs. Documents with differing structures fall back to standard chunking.
- **Testing Scope**: Verified across backend pytest integration/security suites, frontend Vitest component/render suites, and headless Playwright E2E specs (`e2e/`).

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
                                                          │
                                                          ▼
                                            [ Hallucination Guardrails ]
                                       1. Subject Anchors (retrieval/anchors.py)
                                       2. List Continuation (retrieval/continuation.py)
                                       3. LLM Fact-Checker (retrieval/llm_verify.py)
                                                          │
                                                          ▼
                                               [ Final Grounded Output ]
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

# 7. Run full 80-question before/after audit evaluation
python evaluation/compare_answer_fix.py
```

---

## Full-Stack Web Application (DocSage)

In addition to the core RAG research and evaluation engine, DocSage includes a full-stack web application powered by **Neon Serverless PostgreSQL**, **Neon Auth (Managed Better Auth)**, and **Neon Object Storage**:

```
                       [ DocSage Web Platform ]
                                   │
         ┌─────────────────────────┴─────────────────────────┐
         ▼                                                   ▼
[ React 18 + Vite Frontend ]                        [ FastAPI Backend Server ]
(Dark Glassmorphism UI, React Router v7,            (REST API, Auth Proxy, S3,
 Scrub Journey, Dashboard, RAG Studio)               Session Cookies, RAG Engine)
         │                                                   │
         ├─────────────────────────┬─────────────────────────┤
         ▼                         ▼                         ▼
    [ Neon Auth ]          [ Neon PostgreSQL ]       [ Neon Object Storage ]
 (Better Auth SDK:        (PostgreSQL 16+,          (S3-compatible bucket
  OTP Verify, Reset Link,  Alembic migrations,       'uploads', boto3
  Google OAuth)            per-user metadata)        presigned URLs)
```

### Full-Stack Architecture & Security Features
- **Frontend SPA**: React 18 with Vite, React Router v7, custom obsidian + electric lime (`#D7FF4F`) dark glassmorphism theme ([tokens.css](frontend/src/styles/tokens.css), [glassmorphism.css](frontend/src/styles/glassmorphism.css)), 3D camera-scrubbed Home landing experience, interactive pipeline explorer, authenticated workspace Dashboard, Profile settings, and live **RAG Studio** (`/try`).
- **Neon Auth & Session Synchronization**: Managed email verification OTP codes (`/verify-email`), password reset links (`/forgot-password`, `/reset-password`), and Google OAuth powered by `@neon/auth` via the backend proxy (`/api/neon-auth/*`), synchronized into HttpOnly backend session cookies (`docsage_session` via `/api/auth/oauth-sync`).
- **Per-User Isolated Knowledge Base**: Authenticated uploads (`.pdf`, `.pptx`, `.docx`, `.txt`, `.md`) are isolated per user profile under `chroma_db` and synchronized with Neon Object Storage (`uploads` bucket) via boto3 with short-lived presigned URLs.
- **Security Controls**:
  - Content-Security-Policy without `'unsafe-eval'`, `nosniff`, `DENY` frame options, HTTPS-conditional HSTS, and strict referrer policy.
  - Dual-key sliding window rate-limiting (IP + Account Email) on auth endpoints, and IP-based rate limiting on `/api/query`.
  - Automatic EXIF metadata stripping from uploaded avatars via Pillow re-encoding to 512x512 WebP.
  - Path traversal containment (`is_relative_to`) and filename sanitization.
  - Streaming request caps (5 MB general, 2 MB avatars) to prevent chunked transfer encoding DoS.
  - Zero-state guarded BM25 and Cross-Encoder retrieval preventing empty-index failures.

### Quality & Audit Verification

DocSage verification, security audit findings, and evaluation benchmarks are documented in the repository:

- **Backend Pytest Suite**: Full API, auth/Neon proxy, tenant isolation, provider failover, and RAG pipeline tests (`pytest tests/ -v --tb=short`)
- **Frontend Vitest Suites**: Component and rendering tests across auth forms, Dashboard, Marketing/Docs pages, Profile avatar, RAG history, and reset flows (`npm test --prefix frontend`)
- **Playwright E2E Suite**: End-to-end browser verification in `e2e/` (`npx playwright test`)
- **Audit Reports**:
  - Comprehensive 300-Question Evaluation Report (2026-11-30): [docs/DocSage_300Q_Evaluation.pdf](docs/DocSage_300Q_Evaluation.pdf) & [evaluation/eval300/results/final_review_300.csv](evaluation/eval300/results/final_review_300.csv)
  - Comprehensive Audit Report (2026-11-28): [docs/DocSage_RAG_Audit_Report_2026-11-28.pdf](docs/DocSage_RAG_Audit_Report_2026-11-28.pdf) & [docs/AUDIT_NOTES.md](docs/AUDIT_NOTES.md)
  - Historical Baseline Report: [docs/audit_report.md](docs/audit_report.md)

---

## Quickstart Guide

### 1. Interactive Control Launcher
Double-click `start.bat` or run from terminal:
```bash
# Interactive menu:
start.bat

# Or direct commands:
start.bat 1   # Production + Vite App (FastAPI :8000 + Frontend :5173)
start.bat 2   # Development Mode (Backend API :8000 + Vite HMR :5173)
start.bat 3   # Run Automated Tests (Backend Pytest + Frontend Vitest)
start.bat 4   # System Health Diagnostic (scripts.doctor)
start.bat 5   # Database Migrations (scripts.migrate)
start.bat 6   # Interactive RAG CLI (predict.py)
start.bat 7   # Rebuild Frontend Production Bundle (npm run build)
start.bat 8   # Start Original HTML Website (lets-scroll-main at :8080)
start.bat 0   # Run Playwright E2E Tests (e2e/)
start.bat 9   # Exit
```

### 2. Development & Test Scripts
```bash
# Run automated test suites
pytest tests/ -v --tb=short   # Backend pytest integration & unit tests
npm test --prefix frontend    # Frontend Vitest suites
npx playwright test           # End-to-end Playwright suite

# Run development servers
python server.py              # Backend API & SPA host at :8000
npm run dev --prefix frontend # Frontend Vite dev server at :5173

# Rebuild frontend production bundle
npm run build --prefix frontend

# System diagnostics & migrations
python -m scripts.doctor      # Comprehensive architecture diagnostic
python -m scripts.migrate     # Apply latest PostgreSQL migrations
```
