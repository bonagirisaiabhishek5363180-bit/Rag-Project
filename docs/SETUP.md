# Full-Stack Authentication, Profile & Neon Setup Guide

This guide covers setting up, configuring, testing, and troubleshooting the DocSage full-stack application (FastAPI backend + React Vite frontend + Neon Serverless Postgres + S3-compatible Object Storage).

---

## 1. Neon Serverless Postgres Setup

Neon provides serverless PostgreSQL with scale-to-zero compute and instant branch cloning.

### Step 1: Create a Neon Account & Project
1. Navigate to [Neon Console](https://console.neon.tech/) and sign up for a free tier account.
2. Click **Create Project**.
3. Choose a project name (e.g. `docsage-production`) and select your preferred AWS region (e.g., `aws-us-east-2`).
4. Click **Create Project**. Neon will generate your root database `neondb` and default role.

### Step 2: Retrieve Pooled & Direct Connection Strings
On your Neon Project Dashboard under **Connection Details**:
- **Pooled Connection String (`DATABASE_URL`)**:
  - Check the box **"Pooled connection"** (adds `-pooler` to host).
  - Select **SQLAlchemy** or **Node.js** format.
  - Ensure `?sslmode=require` is appended to the connection string.
  - *Example*: `postgresql://alex:AbCdEf123@ep-cool-rain-123456-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require`
- **Direct / Unpooled Connection String (`DATABASE_URL_UNPOOLED`)**:
  - Uncheck the box **"Pooled connection"** (removes `-pooler`).
  - This is used strictly for schema migrations (`alembic` / `scripts/migrate.py`) to allow transaction-level locks and DDL execution without pooler interference.
  - *Example*: `postgresql://alex:AbCdEf123@ep-cool-rain-123456.us-east-2.aws.neon.tech/neondb?sslmode=require`

### Step 3: Create an Isolated `test` Branch
Neon supports instant copy-on-write database branches for testing without impacting production or development schemas:
1. In the Neon Console sidebar, click **Branches**.
2. Click **New Branch**.
3. Set **Branch Name** to `test` and parent branch to `main`.
4. Click **Create Branch**.
5. Switch the dashboard connection string selector to the `test` branch, select **Pooled connection**, and copy the resulting URL into `DATABASE_URL_TEST`.

---

## 2. Object Storage Configuration

Profile pictures are uploaded to S3-compatible object storage (Neon Object Storage, AWS S3, Cloudflare R2, or MinIO). Image bytes are **never** stored in Postgres.

1. Create a private bucket (e.g. `docsage-avatars`).
2. Generate an Access Key ID and Secret Access Key with `s3:PutObject`, `s3:GetObject`, and `s3:DeleteObject` permissions.
3. Configure the bucket name and credentials in `.env`.
> **Note for Local Offline Development**: If storage credentials are omitted, the application automatically defaults to an in-memory storage mock. You can develop and run tests without external AWS/S3 accounts.

---

## 3. Environment Variables Specification

All configuration is loaded from a local `.env` file (which is git-ignored). A template is provided in `.env.example`.

| Variable | Required | Purpose | Where to Get | Example |
| :--- | :---: | :--- | :--- | :--- |
| `APP_ENV` | Yes | Runtime environment (`development`, `production`, `test`) | Developer choice | `development` |
| `HOST` | No | Backend listening host | Config | `127.0.0.1` |
| `PORT` | No | Backend listening port | Config | `8000` |
| `FRONTEND_ORIGIN` | Yes | Allowed frontend origin for CORS | Frontend URL | `http://localhost:5173` |
| `SMTP_HOST` | Required for email signup | SMTP server for verification and password-reset email | Email provider | `smtp.gmail.com` |
| `SMTP_PORT` | No | SMTP server port | Email provider (default: `587`) | `587` |
| `SMTP_USERNAME` | As required by SMTP provider | SMTP login username | Email provider | Your Gmail address |
| `SMTP_PASSWORD` | As required by SMTP provider | SMTP login password/app password | Email provider | Gmail App Password; set privately |
| `SMTP_FROM_EMAIL` | Required for email signup | Verified sender address | Email provider | Your Gmail address |
| `SMTP_USE_TLS` / `SMTP_USE_SSL` | No | Enable STARTTLS or implicit TLS (choose one) | Email provider | `1` / `0` |
| `SESSION_SECRET` | Yes | 32+ character random secret for signing | `openssl rand -hex 32` | `c3a8e998781...f3` |
| `SESSION_COOKIE_NAME` | No | Cookie name for session identifier | Config | `docsage_session` |
| `SESSION_EXPIRY_DAYS`| No | Session lifetime in days | Config (default: 14) | `14` |
| `DATABASE_URL` | Yes | Neon pooled connection string for runtime queries | Neon Dashboard (pooled) | `postgresql://...@ep-...-pooler.../neondb?sslmode=require` |
| `DATABASE_URL_UNPOOLED`| Yes | Neon direct unpooled connection string for migrations | Neon Dashboard (unpooled)| `postgresql://...@ep-.../neondb?sslmode=require` |
| `DATABASE_URL_TEST` | No | Connection string on the isolated `test` branch | Neon Dashboard (test branch) | `postgresql://...@ep-...-pooler.../neondb_test?sslmode=require` |
| `DB_CONNECT_TIMEOUT_SECONDS` | No | Timeout for initial PostgreSQL connection | Config (default: 10s) | `10` |
| `DB_MAX_RETRIES` | No | Cold-start retry attempts | Config (default: 3) | `3` |
| `DB_INITIAL_RETRY_DELAY_SECONDS` | No | Backoff delay between cold-start retries | Config (default: 1.0s) | `1.0` |
| `STORAGE_BUCKET` | No | S3 / Neon bucket name | S3 / Neon Console | `docsage-avatars` |
| `STORAGE_REGION` | No | AWS / S3 region | AWS Console | `us-east-2` |
| `STORAGE_ENDPOINT_URL` | No | Custom S3 endpoint URL (if using R2/Neon/MinIO) | Storage Provider | `https://s3.us-east-2.amazonaws.com` |
| `STORAGE_ACCESS_KEY_ID` | No | S3 access key ID | IAM / Provider | `AKIAIOSFODNN7EXAMPLE` |
| `STORAGE_SECRET_ACCESS_KEY` | No | S3 secret access key | IAM / Provider | `wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY` |
| `STORAGE_PUBLIC_URL_BASE` | No | Base URL if public CDN read is enabled | CDN Provider | `https://cdn.example.com` |
| `MAX_REQUEST_SIZE_BYTES` | No | Max HTTP body size limit | Config (default: 5MB) | `5242880` |
| `MAX_AVATAR_SIZE_BYTES` | No | Max uploaded avatar image size | Config (default: 2MB) | `2097152` |
| `LOGIN_RATE_LIMIT_MAX_ATTEMPTS` | No | Rate limit allowed failed attempts | Config (default: 5) | `5` |
| `LOGIN_RATE_LIMIT_WINDOW_SECONDS`| No | Rate limit observation window | Config (default: 60s) | `60` |
| `GEMINI_API_KEY` | No | Primary Google Gemini API key | Google AI Studio | `AIzaSy...` |
| `GEMINI_API_KEY_2` | No | Secondary failover Gemini API key | Google AI Studio | `AIzaSy...` |
| `GROQ_API_KEY` | No | Groq API key for open-weight fallback | Groq Console | `gsk_...` |
| `GENERATOR` | No | Active generator strategy (`auto`, `gemini`, `groq`) | Config (default: `auto`) | `gemini` |
| `GEMINI_GEN_MODEL` | No | Gemini model for answer generation | Config | `gemini-3.5-flash-lite` |
| `GEMINI_MODEL` | No | Gemini model alias for retrieval / embeddings | Config | `gemini-3.5-flash-lite` |
| `GROQ_MODEL` | No | Primary Groq model | Config | `openai/gpt-oss-20b` |
| `GROQ_FALLBACK_MODELS` | No | Comma-separated Groq models tried on failure | Config | `qwen/qwen3.8-27b,openai/gpt-oss-120b` |
| `USE_STAIR` | No | Enable structure-aware hierarchical retrieval (`1`/`0`) | Config | `1` |
| `CHROMA_DIR` | No | Base directory for per-profile Chroma databases (`profiles/<profile-hash>/`) | Config | `./chroma_db` |
| `ABSTAIN_MIN_SCORE` | No | Raw-score floor; abstain when top relevance is lower | Config (conservative starting point: `-11.37`) | `-11.37` |
| `ROUTE_MARGIN` | No | Document routing margin threshold | Config (calibrated: `3.5`) | `3.5` |
| `RERANK_TOP_K` | No | Excerpts passed to generator after reranking | Config (calibrated: `8`) | `8` |
| `CONTEXT_MAX_CHARS` | No | Maximum character budget for context excerpts | Config (default: `14000`) | `14000` |
| `PROMPT_FILE` | No | System prompt YAML template file | Config | `prompts/qa_4_grounded_reasoning.yaml` |
| `GATE_AMBIGUOUS_ACTION` | No | Action on ambiguous route (`answer` or `abstain`) | Config | `answer` |
| `REFUSAL_RETRY` | No | Second-look LLM attempt on false refusals (`1`/`0`) | Config | `1` |
| `REFUSAL_RETRY_MIN_SCORE` | No | Minimum score required for second-look attempt | Config | `0.0` |
| `VERIFY_STRICT` | No | Strict claim verification replacement (`1`/`0`) | Config | `0` |
| `ANCHOR_CHECK` | No | Subject anchor verification guard (`1`/`0`) | Config | `1` |
| `VERIFY_LLM` | No | Secondary LLM fact-checking pass (`1`/`0`) | Config | `1` |
| `LIST_CONTINUATION` | No | Expand excerpts introducing lists (`1`/`0`) | Config | `1` |
| `HISTORY_TURNS` | No | User/assistant turns preserved for follow-ups | Config | `3` |
| `GEN_TIMEOUT_S` | No | Generator request timeout in seconds | Config | `30` |
| `GROQ_RETRIES` | No | Retry attempts on Groq API errors | Config | `3` |
| `GEN_RETRY_BACKOFF_S` | No | Exponential backoff base in seconds | Config | `2.0` |
| `NEON_AUTH_BASE_URL` | No | Neon Managed Better Auth base URL | Neon Auth Console | `https://ep-...neonauth.../neondb/auth` |
| `NEON_AUTH_JWKS_URL` | No | Neon Managed Better Auth JWKS endpoint | Neon Auth Console | `https://ep-...neonauth.../.well-known/jwks.json` |
| `VITE_NEON_AUTH_URL` | No | Client-side Neon Auth URL endpoint | Neon Auth Console | `https://ep-...neonauth.../neondb/auth` |

---

RAG Studio requires sign-in. Each profile's documents and vectors are stored in its own
Chroma database under `CHROMA_DIR/profiles/`; web requests never query the previous shared index.
Email/password signup requires a verification code sent by SMTP before the account can sign in.
For local Gmail delivery, use Gmail's SMTP host `smtp.gmail.com`, port `587`, STARTTLS, your Gmail
address as both `SMTP_USERNAME` and `SMTP_FROM_EMAIL`, and a Google App Password as `SMTP_PASSWORD`
(enter the 16 characters without display spaces).
Google requires 2-Step Verification to create an App Password; never use your regular Gmail password.
Without SMTP settings, email signup and password resets are unavailable. Production requires SMTP.
Previously created accounts are preserved as verified. Never commit SMTP credentials.

Users can permanently delete their DocSage account from **Profile Settings** by entering
`DELETE` to confirm. This removes their profile, sessions, uploaded documents, avatar objects,
and profile-scoped vector data. The Google/Neon Auth identity is managed separately and is not
deleted; signing in again may create a new DocSage profile.

## 4. Execution & Development Commands

### Diagnostic Check ("Doctor")
Before launching or deploying, run the automated diagnostic tool to inspect your environment, database connectivity, migrations, storage probe, CORS, and cookie flags:
```bash
npm run doctor
# Or directly via Python:
python -m scripts.doctor
```

### Apply Database Migrations
Migrations are applied using direct unpooled connections to ensure DDL safety:
```bash
npm run db:migrate
# Or directly via Python:
python -m scripts.migrate
```

### Start Development Servers
- **Full-Stack Application** (FastAPI backend + Vite SPA):
  ```bash
  python server.py
  # Available at http://127.0.0.1:8000
  ```
- **Frontend Live Dev Server** (with HMR):
  ```bash
  npm run dev:frontend
  # Available at http://localhost:5173 (proxies /api to http://127.0.0.1:8000)
  ```

### Build Production Frontend
```bash
npm run build
```

---

## 5. Automated Test Suite (Three Layers)

The test suite covers unit, integration, frontend component, and end-to-end browser workflows:

| Layer | Runner | Command | Scope |
| :--- | :--- | :--- | :--- |
| **Backend Unit & Integration** | Pytest + HTTPX | `npm test`<br>*(or `python -m pytest`)* | Security headers, size limits, password hashing, bcrypt dictionary rejection, rate limiting, dual-connection routing, signup, login, session cookies, password reset single-use token expiry, magic bytes validation, WebP 512x512 re-encoding, EXIF stripping, and atomic storage rollback on DB failure. |
| **Frontend Components** | Vitest + Testing Library | `npm run test:frontend` | Form validations, password minimum length, confirmation mismatch, loading states, error banner rendering, and avatar preview. |
| **End-to-End (E2E)** | Playwright (Chromium) | `npm run test:e2e`<br>*(or `npx playwright test`)* | 11-step complete lifecycle: wrong password failure -> new signup -> dashboard navigation -> profile text update -> oversized avatar rejection -> valid avatar upload -> page refresh persistence check -> logout -> route guard redirection to `/login` -> re-login with preserved data. |

---

## 6. Troubleshooting: The 13 Architecture Failure Modes

This matrix maps each critical full-stack failure mode to its exact diagnostic symptom and verified remediation:

| # | Failure Mode | Diagnostic Symptom | Root Cause | Verified Fix / Architectural Prevention |
| :-: | :--- | :--- | :--- | :--- |
| **1** | **Neon Cold Start / Connection Drop** | First request after idle hangs for 1–3s or raises `OperationalError: connection terminated`. | Neon serverless compute scales to zero when idle; the initial connection takes 1–3s while compute wakes up. | Handled in `backend/core/db.py` with `execute_with_cold_start_retry`. Automatically performs up to 3 exponential backoff attempts (1.0s, 2.0s) when typical cold-start errors occur. |
| **2** | **Direct vs Pooled URL Mix-up** | Migrations fail with `prepared statement already exists` or `cannot lock table`. Or app exhausts Postgres connections under load. | PgBouncer pooler mode intercepts prepared statements and locks required by Alembic DDL. Conversely, using direct unpooled connections for general app traffic exhausts Postgres connection limits. | Split into two explicit variables: `DATABASE_URL` uses `-pooler` host for all application queries; `DATABASE_URL_UNPOOLED` uses direct host without `-pooler` for Alembic migrations (`scripts/migrate.py`). |
| **3** | **Database Credentials Committed** | Leaked secrets alerts, compromised database credentials. | `.env` tracked by Git or passwords hardcoded in source. | `.gitignore` explicitly ignores `.env` and `.env.*` while allowing only `.env.example`. Test `test_env_example_lists_all_read_variables` verifies that `.env.example` has no real secrets. |
| **4** | **CORS Blocking Requests with Credentials** | Browser console: `CORS policy: The value of the 'Access-Control-Allow-Origin' header in the response must not be the wildcard '*' when credentials mode is 'include'`. | CORS configured with `allow_origins=["*"]` while frontend uses `credentials: 'include'`. | In `backend/app.py`, CORS explicitly binds `settings.allowed_origins` (e.g. `http://localhost:5173`). Wildcard `*` is prohibited when `allow_credentials=True`. |
| **5** | **Cookie Not Sent on Subsequent Requests** | API returns `401 Unauthorized` on `/api/me` or `/api/profile` immediately after successful login. | Frontend fetch/axios call omitted `credentials: 'include'`, or cookie lacked `SameSite=lax/none` and `Secure`. | `frontend/src/api/client.js` enforces `credentials: 'include'` on all requests. `backend/core/security.py` configures `HttpOnly=True`, `SameSite=lax` (or `none` in cross-site production with `Secure=True`). |
| **6** | **Local Storage Used for Tokens** | Token stolen via XSS injection; session persists across browser cleans. | JWT or session token stored in browser `localStorage` or `sessionStorage`. | DocSage stores session identifiers solely in `HttpOnly; SameSite=Lax` cookies. JavaScript cannot access the session token via `document.cookie` or XSS. |
| **7** | **Plaintext / Reversible Passwords Stored** | Security vulnerability; database breach leaks cleartext passwords. | Passwords saved without hashing or with weak MD5/SHA-1. | `backend/core/security.py` uses `bcrypt` with salt rounds = 12. Password strength validation rejects passwords under 8 characters and checks against the top 100 common dictionary passwords. |
| **8** | **Single-Session Lock-in / Cannot Log Out** | User clicks logout, but refreshing the page or using the token still allows access. | Logout endpoint only cleared the client cookie without revoking the session row in the database. | `backend/services/auth_service.py:revoke_session` removes the session row from the `sessions` table in Postgres and sets `Max-Age=0` on the cookie. |
| **9** | **Reset Token Reuse / No Expiration** | A password reset link can be used repeatedly or indefinitely. | Token missing an expiration timestamp or not marked `used=True` upon redemption. | `backend/models/user.py:PasswordResetToken` tracks `expires_at` (1 hour) and `used: bool`. The service validates single-use in a database transaction and immediately invalidates upon successful password update. |
| **10** | **Image Bytes / Base64 Stored in Database** | Database size balloons rapidly, queries slow down, query memory limit exceeded on `SELECT *`. | Storing image binary blobs (`BYTEA`) or base64 strings in database columns. | **Never stored in Postgres.** Database column `avatar_key` in `profiles` table only stores the storage key path (`avatars/{userId}/{uuid}.webp`), mime-type (`image/webp`), size in bytes, and update timestamp. |
| **11** | **Unvalidated File Uploads** | Malicious `.html`, `.svg`, or `.exe` uploaded and executed in user context (Stored XSS). | Relying on user-provided file extension or `Content-Type` request header. | `backend/services/storage_service.py:detect_image_type_from_magic_bytes` inspects the initial byte signatures. SVG and XML are blocked immediately with HTTP 415. Only JPEG (`\xFF\xD8\xFF`), PNG (`\x89PNG`), and WebP (`RIFF...WEBP`) are permitted. |
| **12** | **Giant Images Crashing Server (OOM / Disk Exhaustion)** | Backend process killed by OS (OOM Killer) during image processing, or local disk space exhausted. | Reading huge files into memory without size checks, or writing uncontrolled files to local disk. | 1) `RequestSizeLimitMiddleware` terminates requests exceeding 5MB.<br>2) `MAX_AVATAR_SIZE_BYTES` checks file size <= 2MB (HTTP 413).<br>3) Image is processed in an in-memory buffer via Pillow, resized to max 512x512, re-encoded to WebP, and EXIF metadata is completely stripped. Disk is never touched. |
| **13** | **Orphaned Images on Failed Profile Save** | Abandoned files remain in S3 bucket, accumulating storage costs when database commit fails. | Uploading file to S3, but database transaction fails without cleanup. | `backend/routes/profile.py:upload_avatar` implements atomic rollback cleanup. The new image is uploaded -> database transaction updates `avatar_key` -> old avatar is deleted. If database commit fails, the newly uploaded object is immediately deleted via an exception handler block, leaving the existing avatar intact. |
