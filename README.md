<div align="center">

# DocSage
### Structure-Aware Retrieval-Augmented Generation

**Turn complex documents into grounded, evidence-backed answers.**

A full-stack RAG platform engineered around document structure, hybrid retrieval, confidence-gated generation, and multi-layer answer verification.

<br/>

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Visit%20DocSage-CBFF4A?style=for-the-badge&logo=vercel&logoColor=111111)](https://docsage-ai.vercel.app)
[![Python](https://img.shields.io/badge/Python-3.11-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-18-61DAFB?style=for-the-badge&logo=react&logoColor=111111)](https://react.dev/)

<br/>

**94.0% Answerable Accuracy** &nbsp;·&nbsp; **0.3% Audited Hallucination Rate** &nbsp;·&nbsp; **188 / 200 Correct Answers**

<br/>

[**Explore the live application →**](https://docsage-ai.vercel.app)

</div>

---

## At a glance

DocSage is an end-to-end document intelligence application that lets users upload documents, build a private knowledge base, and ask questions across their content.

Its central engineering contribution is **Structure-Aware Information Retrieval (STAIR)**: instead of treating a document as a flat sequence of fixed-size text chunks, DocSage preserves section hierarchy and contextual relationships to improve retrieval from structured content.

The retrieval pipeline combines lexical and dense search, Reciprocal Rank Fusion, cross-encoder reranking, and confidence-based abstention. Generated answers are then checked against retrieved evidence before being returned.

| What it does | How it is engineered |
|---|---|
| Understands structured documents | Hierarchical, section-aware representation |
| Finds relevant evidence | BM25 + dense vector retrieval + RRF |
| Prioritizes useful context | Cross-encoder reranking |
| Handles weak evidence | Confidence-gated retrieval and abstention |
| Checks generated claims | Subject-anchor verification and LLM fact-checking |
| Runs within constrained hosting | Quantized ONNX inference and bounded memory settings |

## Product walkthrough

### 01 — Document intelligence, in one workspace

Upload supported files, build a private knowledge base, and query documents through the DocSage interface.

![DocSage homepage](assets/docsagehomepage.webp)

### 02 — A workspace for document-grounded answers

The dashboard brings the user's document workspace, account information, and RAG Studio entry point together.

![DocSage dashboard](assets/docsagedashboard.webp)

### 03 — Ask questions across your knowledge base

The RAG Studio combines indexed repositories, suggested questions, and a query interface in one workspace.

![DocSage RAG Studio](assets/docsagechatbox.webp)

### 04 — Answers with supporting context

The query experience returns document-grounded responses with source references, rather than presenting generation as an unsupported black box.

![DocSage grounded response](assets/docsageresponse.webp)

---

## Engineering highlights

### 1. Structure-Aware Information Retrieval (STAIR)

Conventional fixed-size chunking can separate information that belongs together. This becomes especially problematic for documents containing nested sections, tables, academic units, and references spread across a document.

STAIR is designed to preserve and use document structure during retrieval.

- Hierarchical document representation.
- Section-focused retrieval.
- Breadcrumb and contextual hierarchy preservation.
- Structure-aware handling of Markdown tables and academic units.
- Global hybrid retrieval.
- Cross-encoder reranking.

### 2. Hybrid retrieval pipeline

DocSage combines lexical matching with semantic similarity so that retrieval is not dependent on either method alone.

```mermaid
flowchart TD
    A[User Query] --> B[Hybrid Retrieval]
    B --> C[BM25 Lexical Search]
    B --> D[Dense Vector Search]
    C --> E[Reciprocal Rank Fusion]
    D --> E
    E --> F[Cross-Encoder Reranking]
    F --> G[Confidence Gate]
    G -->|Insufficient evidence| H[Abstain]
    G -->|Sufficient evidence| I[Document-Scoped Context]
    I --> J[LLM Generation]
    J --> K[Subject Anchor Verification]
    K --> L[List Continuation Expansion]
    L --> M[LLM Fact-Checking]
    M --> N[Grounded Answer]
```

**Retrieval components**

| Component | Implementation |
|---|---|
| Lexical retrieval | BM25 (`rank-bm25`) |
| Dense retrieval | `sentence-transformers/all-MiniLM-L6-v2` |
| Vector storage | Neon PostgreSQL + `pgvector` in production; ChromaDB locally |
| Rank fusion | Reciprocal Rank Fusion (RRF) |
| Reranking | `cross-encoder/ms-marco-MiniLM-L-6-v2` |
| Additional retrieval | MMR and document-scoped context selection |

### 3. Confidence-gated generation

Retrieval quality is evaluated before generation. The confidence gate can reject weak or ambiguous evidence rather than automatically passing it to the LLM.

Configured thresholds include:

- `ABSTAIN_MIN_SCORE = -11.37` — default in `render.yaml` and `.env.example`.
- `ROUTE_MARGIN = 3.5`.
- `-3.0` was also evaluated during strict gate-calibration sweeps.

This design makes abstention an explicit part of the answer pipeline: when evidence does not meet configured confidence criteria, the system can avoid generating an unsupported response.

### 4. Multi-layer hallucination defenses

| Mechanism | Engineering purpose |
|---|---|
| Subject Anchor Verification | Checks whether important query entities appear in retrieved evidence |
| LLM Fact-Checking | Validates generated assertions against retrieved context |
| List Continuation Expansion | Retrieves subsequent chunks when an enumerated list is incomplete |
| Document-Scoped Routing | Restricts context to the selected document |
| Confidence Gate | Rejects retrieval results that do not meet configured confidence criteria |

These mechanisms reduce unsupported generation, but they do not guarantee that hallucinations are impossible. Evaluation limitations are documented below.

### 5. Production optimization under a 512 MB memory limit

A significant deployment challenge was running retrieval and reranking within Render's 512 MB free-tier memory limit while keeping documents and vectors persistent across service restarts.

DocSage addresses this with:

- **Quantized ONNX inference:** INT8 ONNX Runtime models for embeddings and cross-encoder reranking in production, avoiding the PyTorch runtime overhead.
- **Persistent vector storage:** Neon PostgreSQL `pgvector` stores document records and 384-dimensional embeddings.
- **Bounded inference batches:** Embedding micro-batches of 4 and reranking micro-batches of 1.
- **Memory tuning:** ONNX arena and memory-pattern settings, native thread limits, and `MALLOC_ARENA_MAX=2`.
- **Provider resilience:** Gemini key rotation, failed-key caching, Groq fallback, retries, and exponential backoff for rate-limit errors.

**Measured production-parity checks**

| Measurement | Result |
|---|---:|
| Embedding cosine agreement vs. PyTorch | 0.991–0.995 |
| Cross-encoder logit difference vs. PyTorch | 0.002–0.297 |
| Idle RSS | 85.9 MB |
| Cold-query peak RSS | 226.3 MB |
| Warm-query peak RSS | 242.0 MB |
| Peak RSS before arena tuning | 478.2 MB |
| PyTorch peak RSS comparison | 702.3 MB |

These are locally measured figures reported by the project's verification runs, not a universal hosting guarantee.

---

## Evaluation results

DocSage was evaluated on retrieval quality, answer correctness, hallucination behavior, and refusal rates—not only on successful demo queries.

### Comprehensive 300-question evaluation

The original configuration was compared with the final production configuration using four public technical documents.

| Metric | Original | Final |
|---|---:|---:|
| Correct answers on answerable questions | 177 / 200 | **188 / 200** |
| Answerable-question accuracy | 88.5% | **94.0%** |
| Hallucinations across 300 questions | 2 | **1** |
| Hallucination rate | 0.7% | **0.3%** |
| Invented or misattributed facts | 1 | **0** |
| False refusals | 20 | **10** |

> **Metric definitions matter:** 94.0% accuracy is calculated over 200 answerable questions. The 0.3% hallucination rate is calculated over all 300 questions. They use different denominators.

### Retrieval benchmark

| Metric | Baseline hybrid | STAIR |
|---|---:|---:|
| MRR | 0.8617 | **0.8940** |
| Recall@1 | 84.0% | **88.0%** |
| Recall@3 | 88.0% | **90.0%** |
| Recall@5 | 90.0% | **92.0%** |

### Same-generator comparison

To isolate retrieval and confidence-gating changes from generator variation, both configurations were tested with the same Qwen generator across 50 questions.

| Metric | Baseline | STAIR + Answer Gate |
|---|---:|---:|
| Correct answers | 38 / 50 | **42 / 50** |
| Correctness | 76% | **84%** |
| Refused / abstained | 12 | **8** |
| LLM calls | 50 | **44** |

### Evaluation limitations and next steps

The evaluation also surfaced failure cases. They are included because reliable AI engineering requires understanding where a system does not yet work.

- Answerable-query coverage dropped to 60% on a 10-question held-out answerable subset with frozen gate thresholds.
- One hard near-miss query passed the confidence gate and produced a distractor answer.
- One hallucination in the final 300-question audit was attributed to cross-document evidence bleed.
- The 300-question evaluation does not establish a universal hallucination guarantee.

These findings inform the next priorities: query expansion, stronger document-scoped routing, and improved retrieval coverage.

---

## Full-stack architecture

```mermaid
flowchart LR
    A["React 18 + Vite<br/>Vercel"] --> B["FastAPI<br/>Render"]
    B --> C["RAG Engine"]
    B --> D["Neon Auth"]
    B --> E["Neon PostgreSQL<br/>pgvector"]
    B --> F["Neon Object Storage"]
    C --> E
    C --> G["ChromaDB<br/>Local development"]
    C --> H["Gemini / Groq"]
```

## Technology stack

| Layer | Technologies |
|---|---|
| Language | Python 3.11 |
| Backend | FastAPI, Uvicorn |
| Frontend | React 18, Vite 6, React Router v7 |
| Database | Neon Serverless PostgreSQL, `pgvector` |
| Authentication | Neon Auth (Better Auth), HTTP-only session cookies |
| Object storage | Neon Object Storage, S3-compatible API, `boto3` |
| Retrieval | BM25, STAIR hybrid search, RRF, MMR |
| Embeddings | `all-MiniLM-L6-v2`, ONNX Runtime INT8 / Sentence Transformers |
| Reranking | `ms-marco-MiniLM-L-6-v2`, ONNX INT8 / PyTorch CrossEncoder |
| LLM providers | Google Gemini (`gemini-3.5-flash-lite`), Groq (`openai/gpt-oss-20b`) fallback |
| Testing | Pytest, Vitest, Playwright |
| Migrations | Alembic |
| Deployment | Vercel, Render, Neon |

## Application capabilities

- Authenticated document uploads: PDF, PPTX, PPT, DOCX, DOC, TXT, MD, and CSV.
- File size limit: 25 MB per file; 100 MB per workspace.
- User-isolated knowledge bases persisted in Neon PostgreSQL `pgvector`.
- Document question-answering with empty-workspace and unsupported-format guards.
- Interactive RAG Studio, dashboard, and profile management.
- Email verification, password reset, and Google OAuth.
- Per-user document metadata and storage.

## Security and reliability

- Content Security Policy without `unsafe-eval`.
- Secure HTTP-only `SameSite=None` cross-origin session cookies in production.
- HTTPS-conditional HSTS and cross-site `Origin` CSRF validation.
- Request rate limiting.
- Upload size restrictions and magic-byte / zip-bomb inspection.
- Unsupported upload extension rejection.
- Filename sanitization and path traversal protection.
- EXIF metadata stripping from uploaded avatars.
- User-isolated document storage using owner IDs and SHA-256 profile-store isolation.
- LLM provider fallback and Neon cold-start retry handling.

---

## Testing and verification

The project includes backend, frontend, end-to-end, provider-failover, and retrieval-evaluation workflows.

| Test suite | Reported coverage |
|---|---:|
| Backend unit and integration tests | **156 passing** |
| Frontend unit tests | **32 passing** |
| End-to-end | Playwright |
| Retrieval evaluation | Dedicated benchmark scripts |
| Provider failover | Dedicated unit test |

Run the main checks:

```bash
# Backend
pytest tests/ -v --tb=short

# Frontend tests
npm test --prefix frontend

# Frontend production build
npm run build --prefix frontend

# End-to-end tests
npx playwright test

# Provider failover
python -m unittest tests/test_provider_failover.py

# Retrieval evaluation
python evaluation/evaluate_retrieval_metrics.py
```

---

## Run locally

### Prerequisites

- Python 3.11
- Node.js and npm
- Configured database and storage services
- Configured LLM provider credentials

### Windows launcher

```bash
start.bat
```

The launcher provides the following options:

| Option | Action |
|---:|---|
| 1 | Production + Vite application |
| 2 | Development mode |
| 3 | Automated tests |
| 4 | System health diagnostic |
| 5 | Database migrations |
| 6 | Interactive RAG CLI |
| 7 | Rebuild frontend |
| 0 | Playwright end-to-end tests |

### Alternative commands

```bash
# Backend
python server.py

# Frontend
npm run dev --prefix frontend
```

Configure the required environment variables and external services before starting the application. Refer to `render.yaml`, `.env.example`, and the repository configuration for the exact values.

### Deployment notes

The production deployment uses Vercel for the frontend, Render for the FastAPI backend, and Neon for database, authentication, and object storage services.

For a manual deployment:

- **Vercel:** Set the root directory to `frontend` and configure `VITE_API_URL` with the deployed Render backend URL. SPA routing is configured in `frontend/vercel.json`.
- **Render:** Use the repository's `render.yaml` blueprint and `requirements-render.txt`. The deployment runs database migrations before starting Uvicorn.
- **Environment variables:** Configure database URLs, session and auth settings, frontend origin, LLM credentials, and storage / SMTP credentials in the hosting environment. Never commit secrets.

**Free-tier behavior:** Render free instances can spin down when idle. The first request after a restart may take approximately 25–35 seconds due to cold wake-up and initial ONNX model loading.

---

## Engineering learnings

Building DocSage involved solving practical problems across retrieval, evaluation, deployment, and full-stack integration:

1. Preserving semantic relationships in hierarchical documents instead of relying only on fixed-size chunking.
2. Combining lexical and dense retrieval without treating either as sufficient on its own.
3. Evaluating retrieval separately from generation.
4. Balancing hallucination mitigation against answer coverage.
5. Calibrating confidence-based abstention thresholds.
6. Identifying cross-document evidence contamination.
7. Building resilient LLM provider fallback and retry behavior.
8. Optimizing inference for a constrained production memory budget.
9. Turning an AI pipeline into an authenticated, persistent full-stack application.

## Roadmap

Based on observed evaluation failures, the next engineering priorities are:

- Query rewriting and synonym expansion.
- Improved document-scoped retrieval.
- Better held-out answerable-query coverage.
- Stronger defenses against vocabulary-dense near-miss queries.
- Improved logging and distributed tracing.
- Production metrics and operational monitoring.

---

## Why this project matters

DocSage is an exploration of a central challenge in applied AI engineering: **a useful RAG system must do more than retrieve text and call an LLM.**

It needs to preserve document context, rank evidence, recognize uncertainty, constrain generation, verify claims, and operate reliably under real deployment constraints.

The project brings together information retrieval, NLP, LLM integration, evaluation methodology, backend engineering, frontend development, and production optimization in one working application.

<div align="center">

**Structure-aware retrieval · Grounded generation · Measurable evaluation · Production-minded AI engineering**

</div>
