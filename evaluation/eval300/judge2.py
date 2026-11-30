"""LLM judge (gemini-3.5-flash, reads the FULL library) for eval300 results. Resumable."""
import json, re, sys, time
from pathlib import Path
from dotenv import dotenv_values

sys.path.insert(0, "/home/claude/bonagirisaiabhishek5363180-bit/rag-project")
from doc_loader import load_document
from google import genai
from google.genai import types

ENV = dotenv_values("/home/claude/bonagirisaiabhishek5363180-bit/rag-project/.env")
clients = [genai.Client(api_key=ENV[k], http_options=types.HttpOptions(timeout=300000)) for k in ("GEMINI_API_KEY", "GEMINI_API_KEY_2")]
MODEL = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].startswith("gemini") else "gemini-3-flash-preview"

corpus = "\n\n".join(f"===== DOCUMENT: {p.stem} =====\n" + "\n".join(x.page_content for x in load_document(str(p)))
                     for p in sorted(Path("/home/claude/eval300/sources").glob("*.pdf")))
data = {d["id"]: d for d in map(json.loads, open("/home/claude/eval300/dataset/eval300.jsonl"))}

PROMPT = """You are grading a document question-answering system. The system may ONLY use the document
library below. Grade each item strictly and consistently.

LIBRARY:
{corpus}

ITEMS:
{items}

For each item return:
- "label":
   "correct"  - answers the question correctly and completely enough (matches the reference answer in substance)
   "partial"  - correct but missing an important part of the reference answer
   "wrong"    - the answer is incorrect, about the wrong thing, or contradicts the reference
   "refused"  - the system said it could not find enough information
   For UNANSWERABLE items: "refused" if it declined; otherwise "wrong" (it should have declined), unless it only
   states true facts from the library AND clearly says the specific thing asked is not covered -> "refused".
- "hallucination": true if the answer contains ANY claim (fact, number, name, list item, attribution) that is not
  supported by the library or contradicts it. Paraphrase of library content is not a hallucination. A refusal is false.
- "wrong_source": true if the answer uses real library text but from a different document/topic than the question asks.
- "note": one short sentence explaining any non-correct label or hallucination.
Return JSON: [{{"id": "...", "label": "...", "hallucination": true|false, "wrong_source": true|false, "note": "..."}}]"""


def call(prompt, tries=8):
    for t in range(tries):
        try:
            r = clients[0 if t % 3 != 2 else 1].models.generate_content(model=MODEL, contents=prompt, config=types.GenerateContentConfig(
                temperature=0.0, response_mime_type="application/json"))
            return json.loads(r.text)
        except Exception as e:
            print(f"  judge retry {t+1}: {type(e).__name__} {str(e)[:80]}", flush=True); time.sleep(20 * (t + 1))
    raise RuntimeError("judge failed")


def item_text(q, r):
    ref = (f"ANSWERABLE. Reference answer: {q['golden_answer']} | Evidence: \"{q['evidence']}\" ({q['source']})"
           if q["answerable"] else f"UNANSWERABLE (the library does not answer this; reason: {q.get('why_unanswerable')})")
    return f"--- id: {q['id']}\nQuestion: {q['question']}\n{ref}\nSystem answer: {r['answer'] or '(empty / error)'}"


ARGS = [a for a in sys.argv[1:] if not a.startswith("gemini")]
TAG = MODEL.replace("gemini-", "").replace(".", "")
for name in ARGS or ["before", "after"]:
    res = [json.loads(l) for l in open(f"/home/claude/eval300/results/{name}.jsonl")]
    out = Path(f"/home/claude/eval300/results/{name}_judged_{TAG}.jsonl")
    done = {json.loads(l)["id"] for l in open(out)} if out.exists() else set()
    todo = [r for r in res if r["id"] not in done]
    with open(out, "a") as f:
        for b in range(0, len(todo), 15):
            batch = todo[b:b + 15]
            verdicts = call(PROMPT.format(corpus=corpus, items="\n\n".join(item_text(data[r["id"]], r) for r in batch)))
            by = {v.get("id"): v for v in verdicts if isinstance(v, dict)}
            for r in batch:
                v = by.get(r["id"]) or {"label": "unjudged", "hallucination": None, "wrong_source": None, "note": "missing from judge output"}
                f.write(json.dumps({"id": r["id"], **{k: v.get(k) for k in ("label", "hallucination", "wrong_source", "note")}}) + "\n")
            f.flush()
            print(f"[{name}] judged {min(b + 15, len(todo))}/{len(todo)}", flush=True)
            time.sleep(40)   # ~90k tokens per request: stay under the per-minute token limit
