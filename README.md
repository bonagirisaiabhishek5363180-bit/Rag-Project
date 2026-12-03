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
  Backend integration tests                                       **107 passing**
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
2.  Dense vector search using ChromaDB.
3.  Reciprocal Rank Fusion (RRF).
4.  Cross-encoder reranking.
5.  Document-scoped context selection.

**Retrieval components:**

-   Sentence Transformers MiniLM-L6-v2 embeddings.
-   ChromaDB vector database.
-   BM25.
-   Reciprocal Rank Fusion (RRF).
-   MS MARCO MiniLM-L-6-v2 cross-encoder.

### 3. Confidence-Gated Retrieval

Implemented a two-pronged confidence gate to identify weak or ambiguous
retrieval results before invoking the generation model.

The gate uses:

-   `ABSTAIN_MIN_SCORE = -3.0`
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
    A[React 18 + Vite] --> B[FastAPI Backend]
    B --> C[RAG Engine]
    B --> D[Neon Auth]
    B --> E[Neon PostgreSQL]
    B --> F[Neon Object Storage]
    C --> G[ChromaDB]
    C --> H[LLM Providers]
```

### Application Capabilities

-   Authenticated document uploads.
-   User-isolated knowledge bases.
-   Document question-answering.
-   Interactive RAG Studio.
-   Dashboard and profile management.
-   Email verification and password reset.
-   Google OAuth.
-   Per-user document metadata and storage.

------------------------------------------------------------------------

## Technology Stack

  Category               Technologies
  ---------------------- -----------------------------------------------
  Programming Language   Python
  Backend                FastAPI
  Frontend               React 18, Vite
  Database               Neon Serverless PostgreSQL
  Authentication         Neon Auth, Better Auth
  Object Storage         Neon Object Storage, S3-compatible API, boto3
  Vector Database        ChromaDB
  Retrieval              BM25, Hybrid Search, RRF
  Embeddings             Sentence Transformers, MiniLM-L6-v2
  Reranking              Cross-Encoder, MS MARCO MiniLM
  LLM Providers          Google Gemini, Groq
  Testing                Pytest, Vitest, Playwright
  Database Migrations    Alembic
  Frontend Routing       React Router v7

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

------------------------------------------------------------------------

## Security & Reliability

Implemented security and reliability measures across the application:

-   Content Security Policy without `unsafe-eval`.
-   Secure HTTP-only session cookies.
-   HTTPS-conditional HSTS.
-   Request rate limiting.
-   Upload size restrictions.
-   Filename sanitization.
-   Path traversal protection.
-   EXIF metadata stripping from uploaded avatars.
-   User-isolated document storage.
-   Guarded retrieval for empty indexes.
-   Provider fallback and retry handling.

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
```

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
