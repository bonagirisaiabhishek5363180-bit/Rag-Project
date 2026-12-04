# DocSage --- Structure-Aware RAG Engine

### An intelligent document question-answering system built for reliable retrieval, grounded generation, and hallucination mitigation.

DocSage is a full-stack Retrieval-Augmented Generation (RAG) platform
designed to improve question-answering reliability across technical
documents, academic syllabi, presentations, and structured files.

Unlike conventional RAG pipelines that rely heavily on fixed-size text
chunking, DocSage introduces **Structure-Aware Information Retrieval
(STAIR)**, hierarchical document representation, confidence-gated
retrieval, and multi-layer hallucination defenses.

The system combines hybrid search, cross-encoder reranking,
document-level routing, subject-anchor verification, and post-generation
fact-checking to produce more reliable, context-grounded answers.

------------------------------------------------------------------------

## Project Highlights

  Metric                                                                   Result
  ----------------------------------------------- -------------------------------
  Answerable-question accuracy                                          **94.0%**
  Comprehensive evaluation size                                 **300 questions**
  Measured hallucination rate                                            **0.3%**
  Invented or misattributed facts                   **0 / 191 generated answers**
  False refusals                                            Reduced from 20 to 10
  Backend unit & integration tests                                **156 passing**
  Frontend unit tests                                              **32 passing**
  Mean end-to-end latency (retrieval benchmark)                  **4.94 seconds**

> **Evaluation note:** The 94.0% accuracy is measured on 200 answerable
> questions. The 0.3% hallucination rate is measured across all 300
> questions. These are different evaluation metrics.

------------------------------------------------------------------------

## Why DocSage?

Traditional RAG systems can struggle when documents contain:

-   Tables and multi-column information.
-   Hierarchical sections and subsections.
-   Academic syllabi and structured course units.
-   Information distributed across multiple documents.
-   Queries requiring precise source attribution.

Fixed-size chunking can split related information across multiple
chunks, resulting in incomplete retrieval context. This can lead to
unnecessary answer refusals, missing information, incorrect document
attribution, and unsupported generated statements.

**DocSage addresses these challenges through structure-aware retrieval
and layered verification mechanisms.**

------------------------------------------------------------------------

## Core Technical Contributions

### 1. Structure-Aware Retrieval (STAIR)

Implemented a retrieval strategy that preserves document hierarchy and
semantic boundaries instead of relying exclusively on conventional
fixed-size chunking.

Key components:

-   Section-focused retrieval.
-   Hierarchical document representation.
-   Breadcrumb preservation.
-   Structure-aware handling of Markdown tables and academic units.
-   Global hybrid retrieval.
-   Cross-encoder reranking.

### 2. Hybrid Information Retrieval

Combines lexical and semantic retrieval to improve relevant document
discovery.

**Pipeline:**

1.  BM25 lexical retrieval.
2.  Dense vector search (Neon PostgreSQL `pgvector` in production; ChromaDB locally).
3.  Reciprocal Rank Fusion (RRF).
4.  Cross-encoder reranking.
5.  Document-scoped context selection.

**Retrieval components:**

-   `sentence-transformers/all-MiniLM-L6-v2` embeddings (quantized `INT8` ONNX Runtime in production; Sentence Transformers locally).
-   Neon PostgreSQL `pgvector` (production) / ChromaDB (local).
-   BM25 (`rank-bm25`).
-   Reciprocal Rank Fusion (RRF).
-   `cross-encoder/ms-marco-MiniLM-L-6-v2` cross-encoder reranker (quantized `INT8` ONNX Runtime in production; PyTorch CrossEncoder locally).

### 3. Confidence-Gated Retrieval

Implemented a two-pronged confidence gate to identify weak or ambiguous
retrieval results before invoking the generation model.

The gate uses:

-   `ABSTAIN_MIN_SCORE = -11.37` *(default in `render.yaml` / `.env.example`; `-3.0` was evaluated in strict gate calibration sweeps)*
-   `ROUTE_MARGIN = 3.5`

Queries that fail the configured confidence criteria can be rejected
before generation. This helps reduce unnecessary LLM calls and prevents
weak retrieval evidence from automatically becoming generated answers.

### 4. Multi-Layer Hallucination Defense

DocSage implements multiple verification mechanisms:

  -----------------------------------------------------------------------
  Mechanism                           Purpose
  ----------------------------------- -----------------------------------
  Subject Anchor Verification         Checks whether important query
                                      entities appear in retrieved
                                      evidence

  LLM Fact-Checking                   Validates generated assertions
                                      against retrieved context

  List Continuation Expansion         Retrieves subsequent chunks when an
                                      enumerated list is incomplete

  Document-Scoped Routing             Restricts context to the selected
                                      document

  Confidence Gate                     Rejects insufficiently supported
                                      retrieval results
  -----------------------------------------------------------------------

The post-generation verification layer checks generated claims against
retrieved evidence and can remove unsupported claims or abstain.

### 5. Production Resilience

Designed the LLM provider integration to handle API failures and rate
limits.

Implemented:

-   Primary and secondary Gemini API key rotation.
-   Failed-key caching.
-   Automatic Groq provider fallback.
-   Exponential backoff for rate-limit errors.
-   Retry handling.
-   Unit tests for provider failover.

------------------------------------------------------------------------

## System Architecture

``` mermaid
flowchart TD
    A[User Query] --> B[Hybrid Retrieval]
    B --> C[BM25 Search]
    B --> D[Dense Vector Search]
    C --> E[Reciprocal Rank Fusion]
    D --> E
    E --> F[Cross-Encoder Reranking]
    F --> G[Confidence Gate]
    G -->|Insufficient Evidence| H[Abstain]
    G -->|Sufficient Evidence| I[Document-Scoped Context]
    I --> J[LLM Generation]
    J --> K[Subject Anchor Verification]
    K --> L[List Continuation]
    L --> M[LLM Fact-Checking]
    M --> N[Grounded Answer with Citations]
```

### Full-Stack Application Architecture

``` mermaid
flowchart LR
    A["React 18 + Vite (Vercel)"] --> B["FastAPI Backend (Render)"]
    B --> C[RAG Engine]
    B --> D[Neon Auth]
    B --> E[Neon PostgreSQL + pgvector]
    B --> F[Neon Object Storage]
    C --> E
    C --> G["ChromaDB (Local Dev)"]
    C --> H[LLM Providers]
```

### Application Capabilities

-   Authenticated document uploads (`.pdf`, `.pptx`, `.ppt`, `.docx`, `.doc`, `.txt`, `.md`, `.csv`; up to `25 MB` per file / `100 MB` per workspace).
-   User-isolated knowledge bases persisted in Neon PostgreSQL `pgvector` (`rag_documents` & `rag_chunks`).
-   Document question-answering with empty-workspace and unsupported-format guards.
-   Interactive RAG Studio.
-   Dashboard and profile management.
-   Email verification and password reset.
-   Google OAuth.
-   Per-user document metadata and storage.

------------------------------------------------------------------------

## Technology Stack

  Category               Technologies
  ---------------------- ---------------------------------------------------------------
  Programming Language   Python 3.11
  Backend                FastAPI, Uvicorn
  Frontend               React 18, Vite 6, React Router v7
  Database               Neon Serverless PostgreSQL + `pgvector`
  Authentication         Neon Auth (Better Auth), HTTP-only session cookies
  Object Storage         Neon Object Storage, S3-compatible API, `boto3`
  Vector Database        Neon PostgreSQL `pgvector` (Production), ChromaDB (Local)
  Retrieval              BM25, STAIR Hybrid Search, RRF, MMR
  Embeddings             `all-MiniLM-L6-v2` (ONNX Runtime INT8 / Sentence Transformers)
  Reranking              `ms-marco-MiniLM-L-6-v2` Cross-Encoder (ONNX INT8 / PyTorch)
  LLM Providers          Google Gemini (`gemini-3.5-flash-lite`), Groq (`openai/gpt-oss-20b` fallback)
  Deployment             Vercel (Frontend), Render Free Tier (Backend), Neon
  Testing                Pytest (`156` tests), Vitest (`32` tests), Playwright
  Database Migrations    Alembic

------------------------------------------------------------------------

## Evaluation & Benchmark Results

A central engineering objective of DocSage was to evaluate retrieval
quality, answer correctness, hallucination behavior, and refusal rates
rather than relying only on subjective demonstrations.

### Comprehensive 300-Question Evaluation

The original configuration was compared against the final production
configuration using four public technical documents.

  Evaluation Metric                        Original           Final
  ------------------------------------- ----------- ---------------
  Answerable questions correct            177 / 200   **188 / 200**
  Answerable accuracy                         88.5%       **94.0%**
  Hallucinations across 300 questions             2           **1**
  Hallucination rate                           0.7%        **0.3%**
  Invented or misattributed facts                 1           **0**
  False refusals                                 20          **10**

### Retrieval Evaluation

  Metric       Baseline Hybrid        STAIR
  ---------- ----------------- ------------
  MRR                   0.8617   **0.8940**
  Recall@1               84.0%    **88.0%**
  Recall@3               88.0%    **90.0%**
  Recall@5               90.0%    **92.0%**

### Same-Generator Comparison

To isolate retrieval and confidence-gating improvements from generator
variation, both configurations were tested with the same Qwen generator
across 50 questions.

  Metric                  Baseline   STAIR + Answer Gate
  --------------------- ---------- ---------------------
  Correct answers          38 / 50           **42 / 50**
  Correctness                  76%               **84%**
  Refused / abstained           12                 **8**
  LLM calls                     50                **44**

### Evaluation Limitations

The project also includes held-out and hard near-miss benchmarks. The
evaluation identified several limitations:

-   Answerable-query coverage dropped to 60% on a 10-question held-out
    answerable subset with frozen gate thresholds.
-   One hard near-miss query passed the confidence gate and produced a
    distractor answer.
-   One hallucination was observed in the final 300-question audit due
    to cross-document evidence bleed.
-   The 300-question evaluation does not establish a universal
    hallucination guarantee.

These findings informed the next engineering priorities: query
expansion, improved document-scoped routing, and better retrieval
coverage.

### Render Free Tier Production Parity (`512 MB` RAM)

To run DocSage cleanly inside Render Free Tier's `512 MB` RAM limit without losing document persistence when the container sleeps:

-   **Persistent Vectors & Documents (`RAG_VECTOR_STORE=pgvector`)**: Document records (`rag_documents`) and `384`-dimensional embeddings (`rag_chunks`) are stored per-user in Neon PostgreSQL `pgvector`, eliminating ephemeral disk data loss across Render restarts.
-   **Zero-PyTorch ONNX Runtime Inference (`EMBED_PROVIDER=onnx`, `RERANK_MODE=onnx`)**: Production uses the quantized `INT8` ONNX weights (`onnx/model_quint8_avx2.onnx`) of the exact same `sentence-transformers/all-MiniLM-L6-v2` and `cross-encoder/ms-marco-MiniLM-L-6-v2` models pre-cached during build (`requirements-render.txt`, `render.yaml`), avoiding ~`450 MB` of PyTorch runtime overhead and Gemini free-tier embedding rate limits.
-   **Verified Parity & Memory**: Locally measured `0.991–0.995` embedding cosine agreement and `0.002–0.297` CrossEncoder logit difference versus PyTorch FP32, matching PyTorch baseline behavior across a 20-question `eval300` verification subset while keeping peak RSS at **`254.1 MB`** (down from **`702.3 MB`** with PyTorch).

------------------------------------------------------------------------

## Security & Reliability

Implemented security and reliability measures across the application:

-   Content Security Policy without `unsafe-eval`.
-   Secure HTTP-only `SameSite=None` cross-origin session cookies in production (`Vercel` + `Render`).
-   HTTPS-conditional HSTS and cross-site `Origin` CSRF validation.
-   Request rate limiting.
-   Upload size restrictions (`25 MB` max file / `100 MB` max workspace) and magic-byte / zip-bomb inspection.
-   Unsupported upload extension rejection (`415`) and empty-workspace query guard (`400`).
-   Filename sanitization and path traversal protection.
-   EXIF metadata stripping from uploaded avatars.
-   User-isolated document storage (`owner_id` / SHA-256 profile store isolation).
-   Provider fallback (`GEMINI_API_KEY` → `GEMINI_API_KEY_2` → `GROQ_API_KEY`) and Neon cold-start retry handling.

------------------------------------------------------------------------

## Testing & Verification

The project includes automated testing across backend, frontend, and
end-to-end workflows.

**Backend**

``` bash
pytest tests/ -v --tb=short
```

**Frontend**

``` bash
npm test --prefix frontend
npm run build --prefix frontend
```

**Cloud Production Deployment (`Vercel` + `Render Free Tier`)**

-   **Frontend (Vercel)**: Set Root Directory to `frontend` and configure `VITE_API_URL=https://<your-render-service>.onrender.com`. SPA routing is handled via `frontend/vercel.json`.
-   **Backend (Render Blueprint `render.yaml`)**: Deploys natively on Python 3.11 using `requirements-render.txt` (`RAG_VECTOR_STORE=pgvector`, `EMBED_PROVIDER=onnx`, `RERANK_MODE=onnx`, `WARMUP_RAG=0`). Set `DATABASE_URL`, `DATABASE_URL_UNPOOLED`, `FRONTEND_ORIGIN`, `NEON_AUTH_BASE_URL`, `NEON_AUTH_JWKS_URL`, `GEMINI_API_KEY`, and `GROQ_API_KEY` in the Render dashboard.

**End-to-End**

``` bash
npx playwright test
```

**Provider Failover**

``` bash
python -m unittest tests/test_provider_failover.py
```

**Retrieval Evaluation**

``` bash
python evaluation/evaluate_retrieval_metrics.py
```

Additional evaluation scripts cover same-generator comparisons, held-out
queries, near-miss queries, confidence-gate calibration, and benchmark
comparisons.

------------------------------------------------------------------------

## Getting Started

### Prerequisites

-   Python
-   Node.js and npm
-   Configured database and storage services
-   Configured LLM provider credentials

### Run the Application

For the Windows launcher:

``` bash
start.bat
```

Available launcher options:

  Option   Description
  -------- -------------------------------
  1        Production + Vite Application
  2        Development Mode
  3        Automated Tests
  4        System Health Diagnostic
  5        Database Migrations
  6        Interactive RAG CLI
  7        Rebuild Frontend
  0        Playwright E2E Tests

Alternative development commands:

**Backend**

``` bash
python server.py
```

**Frontend**

``` bash
npm run dev --prefix frontend
```

> Configure the required environment variables and external services
> before starting the application. Refer to the repository's
> configuration files for the exact setup.

------------------------------------------------------------------------

## Engineering Learnings

Building DocSage involved working through several practical AI
engineering challenges:

1.  Understanding the limitations of fixed-size chunking in structured
    documents.
2.  Combining lexical and semantic retrieval.
3.  Evaluating retrieval separately from generation.
4.  Balancing hallucination prevention against answer coverage.
5.  Designing confidence-based abstention mechanisms.
6.  Handling cross-document semantic contamination.
7.  Building reliable LLM provider fallback mechanisms.
8.  Developing automated evaluation and regression-testing workflows.
9.  Integrating an AI pipeline into a full-stack authenticated
    application.

------------------------------------------------------------------------

## Future Improvements

Based on the observed evaluation failures, the next priorities are:

-   Query rewriting and synonym expansion.
-   Improved document-scoped retrieval.
-   Better held-out answerable-query coverage.
-   Stronger defenses against vocabulary-dense near-miss queries.
-   Improved logging and distributed tracing.
-   Production metrics and operational monitoring.

------------------------------------------------------------------------

## Project Summary

DocSage demonstrates an end-to-end approach to AI engineering, combining
information retrieval, RAG architecture, LLM integration, hallucination
mitigation, automated evaluation, and full-stack application
development.

The primary focus is not simply generating answers from documents, but
engineering a system that can retrieve relevant evidence, evaluate its
confidence, verify generated claims, and recognize when sufficient
evidence is unavailable.

**Key areas:** Retrieval-Augmented Generation · Information Retrieval ·
NLP · LLM Engineering · AI Evaluation · Python Backend Engineering ·
Full-Stack Development
