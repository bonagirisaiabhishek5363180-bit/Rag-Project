"""Runs eval300 through DocSage (before and after configs) against ./chroma_eval300, resumable."""
import json, os, sys, time
from pathlib import Path

REPO = "/home/claude/bonagirisaiabhishek5363180-bit/rag-project"
sys.path.insert(0, REPO)
os.chdir(REPO)                      # prompts/ paths are relative to the repo
from dotenv import load_dotenv
load_dotenv(REPO + "/.env")
os.environ["CHROMA_DIR"] = "/home/claude/eval300/chroma_eval300"
os.environ.pop("ABSTAIN_MIN_SCORE", None); os.environ.pop("ROUTE_MARGIN", None)

sys.path.insert(0, REPO + "/evaluation")
from compare_answer_fix import CONFIGS   # NB: this module calls load_dotenv(override=True)
os.environ["CHROMA_DIR"] = "/home/claude/eval300/chroma_eval300"   # so the index path is set AFTER it
os.environ.pop("ABSTAIN_MIN_SCORE", None); os.environ.pop("ROUTE_MARGIN", None)

data = [json.loads(l) for l in open("/home/claude/eval300/dataset/eval300.jsonl")]
configs = sys.argv[1:] or ["before", "after"]
OUT = Path("/home/claude/eval300/results"); OUT.mkdir(exist_ok=True)

import rag_pipe_line as rp
import retrieval.vector_search as _vs
assert _vs.chroma_dir == "/home/claude/eval300/chroma_eval300", _vs.chroma_dir
assert _vs.vector_db._collection.count() == 741, "wrong index"
for name in configs:
    os.environ.update(CONFIGS[name])
    rp.PROMPT_TEMPLATE = rp.load_prompt_template()
    path = OUT / f"{name}.jsonl"
    prev = [json.loads(l) for l in open(path)] if path.exists() else []
    keep = lambda r: not r.get("error") and ("gemini" in (r.get("model") or "") or r.get("model") == "abstained-by-gate"
                                             or os.getenv("KEEP_FALLBACK") == "1")
    done = {r["id"] for r in prev if keep(r)}
    if len(done) != len(prev):        # drop errored rows so they are retried
        with open(path, "w") as g:
            for r in prev:
                if keep(r):
                    g.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
    with open(path, "a") as f:
        for i, q in enumerate(data, 1):
            if q["id"] in done:
                continue
            t = time.perf_counter()
            try:
                r, err = rp.rag_run(q["question"]), None
            except Exception as e:
                r, err = {}, type(e).__name__
            rec = {"id": q["id"], "config": name, "answer": r.get("answer", ""), "model": r.get("model", ""),
                   "contexts": r.get("contexts", []), "sources": r.get("sources", []),
                   "verification": r.get("verification") or {}, "trace": r.get("generation_trace") or [],
                   "gate": r.get("gate") or {}, "latency_ms": (time.perf_counter() - t) * 1000, "error": err}
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n"); f.flush()
            print(f"[{name}] {i}/{len(data)} {q['id']} {'ERR ' + err if err else rec['answer'][:60]!r}", flush=True)
            time.sleep(3.0 if name == "before" else 6.0)   # stay under free-tier per-minute limits
