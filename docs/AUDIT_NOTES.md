# Audit working notes (2026-11-28)

Environment limits: no network to Gemini / Groq / Hugging Face; `sources/` (corpus) is git-ignored.
=> live LLM runs and real-model retrieval are BLOCKED here; tests use mocks / stubs.

## Root causes of "refuses despite relevant chunks"
- RC1 prompt `qa_2`: refusal rule fires when context cannot "FULLY answer"; contradicts rule 8; plus
  "NEVER infer beyond what is stated" / "do not paraphrase" -> partial or reworded evidence => refusal.
  Evidence: heldout_review.csv h03, h06, h10 (gate=ok, model refused; h03 evidence is literally in the abstract).
- RC2 gate `ROUTE_MARGIN=3.5` (.env.example): top doc must beat runner-up doc by 3.5 logits or the
  system abstains without calling the LLM. Evidence: h05 (gate=ambiguous).
- RC3 gate judged scores AFTER the -3.0 boilerplate penalty, with ABSTAIN_MIN_SCORE=-3.0 -> relevant
  syllabus/objective chunks can be gate-refused.
- RC4 context = top 3 chunks only (RERANK_TOP_K ignored), no source / section / page labels ->
  model cannot tell which document a chunk is from, cannot connect chunks, and multi-part questions lack evidence.
- RC5 gate refusal and model refusal used the same wording -> impossible to tell apart in UI / logs.
- RC6 no conversation history -> follow-up questions retrieved and answered out of context.

## Other defects
- bm25_search: `tokenized_docs` filters empty docs but indices map into unfiltered lists -> wrong chunk returned; naive `.split()` tokens keep punctuation ("OS?" != "os").
- Gemini `response.text` can be None (safety block / empty) -> `answer=None` -> pydantic 500, no fallback.
- No timeouts on Gemini; Groq retried on any message containing "tokens" (incl. context-length errors, non-retryable).
- SEC: /api/upload and DELETE /api/documents need no auth (anyone can poison or wipe the shared KB).
- SEC: delete matched `safe_filename in source` (substring) -> deleting "a.txt"-like names can wipe other documents' chunks.
- SEC (critical): /api/auth/oauth-sync verifies the Neon token ONLY when APP_ENV == "production";
  default APP_ENV=development -> POST {email: victim} returns a session for any existing account.
- SEC: Neon Auth proxy forwards the app's own `docsage_session` cookie to the third-party host.
- SEC: /api/query 500 returns raw exception text.
- RequestSizeLimitMiddleware 5 MB cap vs upload's advertised 25 MB.
