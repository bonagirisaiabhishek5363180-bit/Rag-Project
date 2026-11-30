import json, re, sys, statistics
from collections import Counter, defaultdict
from math import sqrt
sys.path.insert(0, "/home/claude/bonagirisaiabhishek5363180-bit/rag-project")
from retrieval.verify import is_refusal, verify_answer

data = {d["id"]: d for d in map(json.loads, open("/home/claude/eval300/dataset/eval300.jsonl"))}


def wilson(k, n, z=1.96):
    if n == 0:
        return (None, None)
    p = k / n; c = (p + z * z / (2 * n)) / (1 + z * z / n); m = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (round(100 * max(0, c - m), 1), round(100 * min(1, c + m), 1))


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def load(name):
    R = {r["id"]: r for r in map(json.loads, open(f"/home/claude/eval300/results/{name}.jsonl")) if not r.get("error")}
    try:
        J = {j["id"]: j for j in map(json.loads, open(f"/home/claude/eval300/results/{name}_judged_31-flash-lite.jsonl"))}
    except FileNotFoundError:
        J = {}
    return R, J


def summarize(name):
    R, J = load(name)
    ans = [i for i in R if data[i]["answerable"]]
    una = [i for i in R if not data[i]["answerable"]]
    answered = [i for i in R if not is_refusal(R[i]["answer"])]
    # a detected refusal is always "refused" (judges differ on whether to call a wrong refusal "wrong")
    lab = {i: ("refused" if is_refusal(R[i]["answer"]) else (J.get(i) or {}).get("label")) for i in R}
    hal = {i: bool((J.get(i) or {}).get("hallucination")) for i in R}
    out = {"n": len(R), "answerable_n": len(ans), "unanswerable_n": len(una), "answered_n": len(answered),
           "judged_n": sum(1 for i in R if lab[i] and lab[i] != "unjudged")}
    c = Counter(lab[i] for i in ans)
    out["answerable_labels"] = dict(c)
    out["accuracy_correct"] = (c["correct"], len(ans), wilson(c["correct"], len(ans)))
    out["accuracy_correct_or_partial"] = (c["correct"] + c["partial"], len(ans))
    out["answerable_refused"] = (sum(is_refusal(R[i]["answer"]) for i in ans), len(ans))
    u_ans = [i for i in una if not is_refusal(R[i]["answer"]) and lab.get(i) != "refused"]
    out["unanswerable_answered"] = (len(u_ans), len(una), wilson(len(u_ans), len(una)), u_ans)
    h = [i for i in answered if hal[i]]
    out["hallucinated_answers"] = (len(h), len(answered), wilson(len(h), len(answered)), h)
    hq = [i for i in R if hal[i] or i in u_ans]
    out["any_hallucination_over_all_questions"] = (len(set(hq)), len(R), wilson(len(set(hq)), len(R)))
    ws = [i for i in answered if (J.get(i) or {}).get("wrong_source")]
    out["wrong_source"] = (len(ws), len(answered), ws)
    # retrieval: did the evidence quote reach the model?
    hit = 0
    for i in ans:
        ev = norm(data[i]["evidence"]); ctx = norm(" ".join(R[i]["contexts"]))
        words = ev.split(); probe = " ".join(words[: min(8, len(words))])
        hit += bool(probe) and probe in ctx
    out["evidence_retrieved"] = (hit, len(ans), wilson(hit, len(ans)))
    v = [verify_answer(R[i]["answer"], R[i]["contexts"]) for i in answered]
    out["unsupported_number_answers"] = sum(bool(x["unsupported_numbers"]) for x in v)
    out["invalid_citation_answers"] = sum(bool(x["invalid_citations"]) for x in v)
    lat = sorted(R[i]["latency_ms"] for i in R)
    out["latency_s"] = (round(lat[len(lat) // 2] / 1000, 1), round(lat[int(0.95 * (len(lat) - 1))] / 1000, 1))
    out["fallback_answers"] = sum(1 for i in R if "gpt-oss" in R[i]["model"] or "qwen" in R[i]["model"])
    per = defaultdict(lambda: Counter())
    for i in R:
        d = data[i]; key = d["source"]
        per[key]["n"] += 1
        if d["answerable"]:
            per[key]["ans"] += 1; per[key]["correct"] += lab[i] == "correct"; per[key]["partial"] += lab[i] == "partial"
            per[key]["refused"] += is_refusal(R[i]["answer"])
        else:
            per[key]["una"] += 1; per[key]["una_answered"] += i in u_ans
        per[key]["hallucinated"] += hal[i] or i in u_ans
    out["per_document"] = {k: dict(v) for k, v in per.items()}
    per_t = defaultdict(lambda: Counter())
    for i in ans:
        t = data[i]["type"]; per_t[t]["n"] += 1; per_t[t]["correct"] += lab[i] == "correct"
    for i in una:
        t = data[i]["type"]; per_t["unans:" + t]["n"] += 1; per_t["unans:" + t]["answered"] += i in u_ans
    out["per_type"] = {k: dict(v) for k, v in per_t.items()}
    return out


if __name__ == "__main__":
    res = {n: summarize(n) for n in sys.argv[1:] or ["before", "after"]}
    print(json.dumps(res, indent=1, default=str))
    json.dump(res, open("/home/claude/eval300/results/summary.json", "w"), indent=1, default=str)
