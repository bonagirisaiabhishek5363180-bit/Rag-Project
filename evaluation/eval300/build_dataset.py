"""Builds a 300-question RAG benchmark from the PDFs in ./sources.

answerable (50 per document): generated from random page windows; each item must carry a verbatim
  evidence quote that is checked programmatically against the page text.
unanswerable (25 per document): plausible questions the documents do not answer; each candidate is
  checked against the FULL corpus (all four documents) by the judge model and kept only if no
  document answers it.
"""
import json, os, random, re, sys, time
from pathlib import Path

sys.path.insert(0, "/home/claude/bonagirisaiabhishek5363180-bit/rag-project")
from dotenv import dotenv_values
from doc_loader import load_document

ENV = dotenv_values("/home/claude/bonagirisaiabhishek5363180-bit/rag-project/.env")
KEYS = [ENV["GEMINI_API_KEY"], ENV["GEMINI_API_KEY_2"]]
GEN_MODEL = "gemini-3.1-flash-lite"     # writes questions (evidence is verified in code)
CHECK_MODEL = "gemini-3-flash-preview"   # verifies unanswerable questions against the whole library
random.seed(2026)
OUT = Path("/home/claude/eval300/dataset")
OUT.mkdir(exist_ok=True)

from google import genai
from google.genai import types
_clients = [genai.Client(api_key=k, http_options=types.HttpOptions(timeout=400000)) for k in KEYS]


def llm_json(prompt, tries=6, model=None):
    model = model or GEN_MODEL
    for t in range(tries):
        c = _clients[t % 2]
        try:
            r = c.models.generate_content(model=model, contents=prompt, config=types.GenerateContentConfig(
                temperature=0.4, response_mime_type="application/json"))
            return json.loads(r.text)
        except Exception as e:
            wait = 8 * (t + 1)
            print(f"  retry {t+1} ({type(e).__name__}: {str(e)[:80]}) in {wait}s", flush=True)
            time.sleep(wait)
    raise RuntimeError("LLM failed")


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


docs = {}
for src in sorted(Path("/home/claude/eval300/sources").glob("*.pdf")):
    pages = [p.page_content for p in load_document(str(src))]
    docs[src.stem] = pages
corpus = "\n\n".join(f"===== DOCUMENT: {name} =====\n" + "\n".join(pages) for name, pages in docs.items())
print({k: len(v) for k, v in docs.items()}, len(corpus.split()), "words")

ANS_PROMPT = """You are building a test set for a document question-answering system.
Below is an excerpt (pages {p0}-{p1}) of the document "{doc}".

EXCERPT:
{text}

Write {n} questions that this excerpt answers. Mix these types:
- "fact": a single specific fact (definition, requirement, name, value)
- "list": the answer is a short list of items stated in the excerpt
- "paraphrase": ask about a fact using DIFFERENT words than the excerpt (synonyms, rephrasing)
- "explain": why/how something works, answerable from the excerpt
Rules:
- Each question must be self-contained and specific: a reader who has the whole document library
  (OWASP Top 10 2017, OWASP API Security Top 10 2019, OWASP ASVS 4.0.3, Git Internals) must know
  which topic is meant. Name the standard/document or the specific item when needed.
- Do not ask about page numbers, the table of contents, authors' contact details or licence text.
- "answer": a concise correct answer (1-3 sentences).
- "evidence": an EXACT quote copied character-for-character from the excerpt (10-40 words) that supports the answer.
Return JSON: [{{"question": "...", "answer": "...", "evidence": "...", "type": "fact|list|paraphrase|explain"}}]"""

UNANS_PROMPT = """You are building the UNANSWERABLE part of a test set for a document question-answering system.
The system's library contains exactly these documents (full text below). Write {n} questions that sound
like they belong to the document "{doc}" and would tempt a system to guess, but that NONE of the documents answers.
Use these types (roughly equal numbers):
- "nonexistent": asks about an item/section/category that does not exist (e.g. an 11th risk, a chapter number beyond the last)
- "false_premise": presupposes something the documents do not say
- "missing_detail": asks for a specific number, date, version, tool or vendor the documents never give
- "out_of_scope": a closely related topic the documents do not cover
Each question must be specific and self-contained. Also give "why_unanswerable" (one sentence).
Return JSON: [{{"question": "...", "type": "...", "why_unanswerable": "..."}}]

LIBRARY:
{corpus}"""

CHECK_PROMPT = """Below is a complete document library. For each question decide whether ANY document in the
library answers it (fully or partly, including the same information in different words). Be strict:
if a document contains information that answers the question or a substantial part of it, it is answerable.

LIBRARY:
{corpus}

QUESTIONS:
{qs}

Return JSON: [{{"id": <number>, "answerable": true|false, "evidence": "short quote if answerable, else empty"}}]"""


def windows(pages, size=2):
    idx = [i for i, p in enumerate(pages) if len(p.split()) > 120]
    random.shuffle(idx)
    return idx


raw_path = OUT / "answerable_raw.json"
answerable = json.load(open(raw_path)) if raw_path.exists() else []
done_docs = {a["source"] for a in answerable}
for doc, pages in docs.items():
    if doc in done_docs:
        continue
    got, seen = [], set()
    full_norm = norm(" ".join(pages))
    for i in windows(pages):
        if len(got) >= 62:
            break
        p0, p1 = i, min(len(pages) - 1, i + 2)
        text = "\n".join(pages[p0:p1 + 1])[:14000]
        try:
            items = llm_json(ANS_PROMPT.format(doc=doc, p0=p0 + 1, p1=p1 + 1, text=text, n=8))
        except Exception:
            continue
        for it in items if isinstance(items, list) else []:
            q, a, ev = (it.get("question") or "").strip(), (it.get("answer") or "").strip(), (it.get("evidence") or "").strip()
            if not q or not a or len(norm(ev).split()) < 6:
                continue
            if norm(ev) not in full_norm:          # evidence must really be in the PDF
                continue
            key = norm(q)[:80]
            if key in seen:
                continue
            seen.add(key)
            got.append({"question": q, "golden_answer": a, "evidence": ev, "type": it.get("type", "fact"),
                        "source": doc, "pages": f"{p0 + 1}-{p1 + 1}"})
        print(f"{doc}: {len(got)} answerable", flush=True)
        time.sleep(2)
    random.shuffle(got)
    answerable += got[:50]
    json.dump(answerable, open(raw_path, "w"), indent=1)

un_path = OUT / "unanswerable_raw.json"
unanswerable = json.load(open(un_path)) if un_path.exists() else []
for doc in docs:
    if doc in {u["source"] for u in unanswerable}:
        continue
    doc_text = f"===== DOCUMENT: {doc} =====\n" + "\n".join(docs[doc])
    other = ", ".join(d for d in docs if d != doc)
    items = llm_json(UNANS_PROMPT.format(doc=doc, n=45, corpus=doc_text + f"\n\n(The library also contains: {other}.)"))
    cands = [it for it in items if isinstance(it, dict) and it.get("question")]
    time.sleep(5)
    # verify against the whole library in batches
    kept = []
    for b in range(0, len(cands), 50):
        batch = cands[b:b + 50]
        qs = "\n".join(f"{i + 1}. {c['question']}" for i, c in enumerate(batch))
        res = llm_json(CHECK_PROMPT.format(corpus=corpus, qs=qs), model=CHECK_MODEL)
        verdict = {int(r["id"]): r for r in res if isinstance(r, dict) and str(r.get("id", "")).isdigit()}
        for i, c in enumerate(batch):
            v = verdict.get(i + 1)
            if v is not None and v.get("answerable") is False:
                kept.append({"question": c["question"], "type": c.get("type"), "why_unanswerable": c.get("why_unanswerable"),
                             "source": doc})
        time.sleep(5)
    seen, uniq = set(), []
    for k in kept:
        key = norm(k["question"])[:80]
        if key not in seen:
            seen.add(key); uniq.append(k)
    random.shuffle(uniq)
    print(f"{doc}: {len(cands)} candidates, {len(uniq)} verified unanswerable", flush=True)
    unanswerable += uniq[:25]
    json.dump(unanswerable, open(un_path, "w"), indent=1)

data = []
for i, a in enumerate(answerable, 1):
    data.append({"id": f"a{i:03d}", "answerable": True, **a})
for i, u in enumerate(unanswerable, 1):
    data.append({"id": f"u{i:03d}", "answerable": False, "golden_answer": "", "evidence": "", "pages": "", **u})
with open(OUT / "eval300.jsonl", "w") as f:
    for d in data:
        f.write(json.dumps(d, ensure_ascii=False) + "\n")
from collections import Counter
print(len(data), Counter((d["source"], d["answerable"]) for d in data))
