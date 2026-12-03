"""
Canary: simple, answerable questions through the RAG pipeline (and optionally the HTTP API),
with a per-question diagnosis of WHERE it breaks.

  python scripts/canary.py                              # pipeline layer, 10 default questions
  python scripts/canary.py --ids q001,q002,q036         # custom ids from the golden dataset
  python scripts/canary.py --api http://127.0.0.1:8000 --endpoint /api/chat --field question \
         --cookie "docsage_session=..."                 # HTTP layer (JSON responses only)
  python scripts/canary.py --min-pass 0.8               # exit 1 if pass rate < 0.8 (use with git bisect run)

Exit codes: 0 pass rate OK | 1 below --min-pass | 125 could not run (git bisect: skip this commit)

Status per question:
  PASS                answered and matches the golden answer
  RETRIEVAL_MISS      evidence is not in the returned contexts
  GATE_ABSTAIN        evidence IS in the contexts but the answer gate refused (thresholds / routing)
  GENERATION_REFUSAL  gate said ok, evidence IS in the contexts, yet the answer is a refusal
                      -> prompt template, generator output parsing, post-filters (citation / support check)
  WRONG_OR_PARTIAL    answered but does not match the golden answer
  EXCEPTION           the call raised or the HTTP status was not 2xx
"""
import argparse
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVAL = ROOT / "evaluation"
DEFAULT_IDS = "q001,q002,q004,q005,q015,q021,q024,q030,q036,q046"
REFUSAL = "I could not find enough information"
STOP = set("the a an of to in and or for with on by is are be as at that this it from can which their its into such also these those than then not use used using".split())

HINTS = {
    "RETRIEVAL_MISS": "check which Chroma collection/path is loaded, embedding model & dimension, source scoping (sources=...), section index cache, re-ingestion",
    "GATE_ABSTAIN": "check ROUTE_MARGIN / ABSTAIN_MIN_SCORE against the NEW index (scores shift when chunks/headers/DB change) and recalibrate",
    "GENERATION_REFUSAL": "check the prompt template (placeholders, 'fully answer' rule), generator output parsing (reasoning/think tags, empty content), and any post-filter (citation/support check) that can blank or replace the answer",
    "WRONG_OR_PARTIAL": "inspect the answer vs contexts; check context truncation and routing to the wrong document",
    "EXCEPTION": "read the traceback / HTTP body; check env vars, keys, quotas and middleware (auth, size caps, CSP)",
}


def content_tokens(text):
    return {w for w in re.findall(r"[a-z0-9]+", str(text).lower()) if w not in STOP and len(w) > 2}


def recall(gold_tokens, text):
    return len(gold_tokens & content_tokens(text)) / len(gold_tokens) if gold_tokens else 1.0


def classify(answer, contexts, gold, gate_decision, error=None, ans_min=0.5, ev_min=0.6):
    """Returns (status, evidence_recall, answer_recall)."""
    if error:
        return "EXCEPTION", 0.0, 0.0
    g = content_tokens(gold)
    ev = recall(g, " ".join(contexts or []))
    ar = recall(g, answer or "")
    refused = (answer or "").strip().startswith(REFUSAL) or not (answer or "").strip()
    if refused:
        if gate_decision not in (None, "ok"):
            return ("GATE_ABSTAIN" if ev >= ev_min else "RETRIEVAL_MISS"), ev, ar
        return ("GENERATION_REFUSAL" if ev >= ev_min else "RETRIEVAL_MISS"), ev, ar
    return ("PASS" if ar >= ans_min else "WRONG_OR_PARTIAL"), ev, ar


def load_records(ids):
    path = EVAL / "golden_dataset_50_disambiguated.jsonl"
    if not path.exists():
        path = EVAL / "golden_dataset_50.jsonl"
    rows = {}
    for line in open(path, encoding="utf-8"):
        if line.strip():
            r = json.loads(line)
            rows[r["id"]] = r
    missing = [i for i in ids if i not in rows]
    if missing:
        raise SystemExit(f"ids not in {path.name}: {missing}")
    return [rows[i] for i in ids]


def run_pipeline(rag_run, records):
    out = []
    for rec in records:
        t0, err, res = time.time(), None, {}
        try:
            res = rag_run(rec["question"])
        except Exception as e:
            err = repr(e)
        gate = (res.get("gate") or {}) if isinstance(res, dict) else {}
        status, ev, ar = classify(res.get("answer"), res.get("contexts"), rec["golden_answer"], gate.get("decision"), err)
        out.append({"id": rec["id"], "status": status, "gate": gate.get("decision"), "top_score": gate.get("top_score"),
                    "margin": gate.get("margin"), "model": res.get("model"), "n_ctx": len(res.get("contexts") or []),
                    "evidence": round(ev, 2), "answer_recall": round(ar, 2), "ms": int((time.time() - t0) * 1000),
                    "error": err, "answer": (res.get("answer") or "")[:140]})
    return out


def run_api(args, records):
    import urllib.request
    import urllib.error
    out = []
    for rec in records:
        t0, err, body = time.time(), None, {}
        try:
            req = urllib.request.Request(
                args.api.rstrip("/") + args.endpoint,
                data=json.dumps({args.field: rec["question"]}).encode(),
                headers={"Content-Type": "application/json", **({"Cookie": args.cookie} if args.cookie else {})})
            with urllib.request.urlopen(req, timeout=120) as r:
                body = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            err = f"HTTP {e.code}: {e.read()[:200]!r}"
        except Exception as e:
            err = repr(e)
        answer = next((body.get(k) for k in (args.answer_key, "answer", "response", "message") if isinstance(body, dict) and body.get(k)), "")
        ctx = body.get("contexts") or body.get("chunks") or [] if isinstance(body, dict) else []
        gate = (body.get("gate") or {}) if isinstance(body, dict) else {}
        status, ev, ar = classify(answer, [c if isinstance(c, str) else json.dumps(c) for c in ctx], rec["golden_answer"], gate.get("decision"), err)
        out.append({"id": rec["id"], "status": status, "gate": gate.get("decision"), "top_score": gate.get("top_score"),
                    "margin": gate.get("margin"), "model": body.get("model") if isinstance(body, dict) else None, "n_ctx": len(ctx),
                    "evidence": round(ev, 2), "answer_recall": round(ar, 2), "ms": int((time.time() - t0) * 1000),
                    "error": err, "answer": str(answer)[:140]})
    return out


def report(rows, min_pass):
    f = lambda v: "-" if v is None else (f"{v:.2f}" if isinstance(v, float) else str(v))
    print(f"{'id':6} {'status':19} {'gate':10} {'score':>6} {'margin':>6} {'ctx':>3} {'evid':>5} {'ansR':>5} {'ms':>6}  model")
    for r in rows:
        print(f"{r['id']:6} {r['status']:19} {f(r['gate']):10} {f(r['top_score']):>6} {f(r['margin']):>6} {r['n_ctx']:>3} {r['evidence']:>5} {r['answer_recall']:>5} {r['ms']:>6}  {f(r['model'])}")
        if r["error"]:
            print("       error:", r["error"][:200])
    counts = Counter(r["status"] for r in rows)
    passed = counts.get("PASS", 0)
    rate = passed / len(rows)
    print(f"\nPASS {passed}/{len(rows)} ({rate:.0%})   " + "  ".join(f"{k}={v}" for k, v in counts.items() if k != "PASS"))
    for status, _ in counts.most_common():
        if status != "PASS":
            print(f"- {status} x{counts[status]}: {HINTS[status]}")
    return rate >= min_pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", default=DEFAULT_IDS)
    ap.add_argument("--min-pass", type=float, default=0.8)
    ap.add_argument("--api"); ap.add_argument("--endpoint", default="/api/chat")
    ap.add_argument("--field", default="question"); ap.add_argument("--answer-key", default="answer")
    ap.add_argument("--cookie")
    ap.add_argument("--json-out")
    args = ap.parse_args()
    records = load_records([i.strip() for i in args.ids.split(",") if i.strip()])
    if args.api:
        rows = run_api(args, records)
    else:
        sys.path.insert(0, str(ROOT))
        try:
            from rag_pipe_line import rag_run
        except Exception as e:  # cannot even import at this commit/env -> git bisect skip
            print("cannot import rag_pipe_line:", repr(e)); sys.exit(125)
        rows = run_pipeline(rag_run, records)
    if args.json_out:
        json.dump(rows, open(args.json_out, "w", encoding="utf-8"), indent=2)
    sys.exit(0 if report(rows, args.min_pass) else 1)


if __name__ == "__main__":
    main()
