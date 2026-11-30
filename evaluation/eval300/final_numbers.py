"""Final adjudicated metrics: judge labels (gemini-3.1-flash-lite) + manual review overrides."""
import json, re, sys, csv
from collections import Counter, defaultdict
from math import sqrt
sys.path.insert(0, "/home/claude/bonagirisaiabhishek5363180-bit/rag-project")
from retrieval.verify import is_refusal

D = {d["id"]: d for d in map(json.loads, open("dataset/eval300.jsonl"))}
OVR = {  # manual review (reason recorded in the report)
    "before": {"a199": ("partial", False, "true but incomplete (retiring systems), not wrong"),
               "a088": ("wrong", True, "CWE-285 attributed to API6; document says CWE-915 (misattribution)"),
               "u045": ("answered", False, "unanswerable answered with real ASVS text on serverless APIs (borderline)")},
    "after": {"a021": ("correct", False, "gives both GitHub methods plus a true third; judge called it partial"),
              "a024": ("partial", False, "true but omits that changes come back unstaged"),
              "u048": ("refused", False, "correctly says no exact date; Tel Aviv May 2019 is in the document"),
              "u085": ("refused", False, "correctly declines; IoT patching sentence is in the document (judge false alarm)"),
              "u045": ("answered", False, "unanswerable answered with real ASVS text on serverless APIs (borderline)")},
}


def wilson(k, n, z=1.96):
    p = k / n; c = (p + z * z / (2 * n)) / (1 + z * z / n); m = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(100 * max(0, c - m), 1), round(100 * min(1, c + m), 1)]


def norm(s): return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def final_labels(name):
    R = {r["id"]: r for r in map(json.loads, open(f"results/{name}.jsonl"))}
    J = {j["id"]: j for j in map(json.loads, open(f"results/{name}_judged_31-flash-lite.jsonl"))}
    out = {}
    for i, r in R.items():
        d = D[i]
        if i in OVR[name]:
            lab, hal, note = OVR[name][i]
        elif is_refusal(r["answer"]) or J[i]["label"] == "refused":
            lab, hal, note = "refused", False, ""
        else:
            lab = J[i]["label"] if d["answerable"] else "answered"
            hal, note = bool(J[i]["hallucination"]), J[i]["note"] or ""
        w = norm(d["evidence"]).split()
        ev = d["answerable"] and " ".join(w[:8]) in norm(" ".join(r["contexts"]))
        out[i] = {"label": lab, "invented": hal, "note": note, "evidence_retrieved": bool(ev),
                  "latency": r["latency_ms"] / 1000, "answer": r["answer"]}
    return out


res = {}
for name in ("before", "after"):
    L = final_labels(name)
    ans = [i for i in L if D[i]["answerable"]]; una = [i for i in L if not D[i]["answerable"]]
    answered = [i for i in L if L[i]["label"] not in ("refused",)]
    c = Counter(L[i]["label"] for i in ans)
    inv = [i for i in answered if L[i]["invented"]]
    ua = [i for i in una if L[i]["label"] == "answered"]
    anyh = sorted(set(inv) | set(ua))
    refused = [i for i in ans if L[i]["label"] == "refused"]
    lat = sorted(L[i]["latency"] for i in L)
    per_doc = defaultdict(Counter); per_type = defaultdict(Counter)
    for i in L:
        d = D[i]; k = d["source"]
        if d["answerable"]:
            per_doc[k]["ans"] += 1; per_doc[k][L[i]["label"]] += 1
            per_type[d["type"]]["n"] += 1; per_type[d["type"]][L[i]["label"]] += 1
        else:
            per_doc[k]["una"] += 1; per_doc[k]["una_answered"] += L[i]["label"] == "answered"
            per_type["unans:" + d["type"]]["n"] += 1; per_type["unans:" + d["type"]]["answered"] += L[i]["label"] == "answered"
    res[name] = {
        "labels_answerable": dict(c), "correct": [c["correct"], 200, wilson(c["correct"], 200)],
        "correct_or_partial": c["correct"] + c["partial"],
        "refused_answerable": len(refused), "refusals_with_evidence_missing": sum(not L[i]["evidence_retrieved"] for i in refused),
        "unanswerable_answered": [len(ua), 100, wilson(len(ua), 100), ua],
        "answers_given": len(answered),
        "invented_or_misattributed": [len(inv), len(answered), wilson(len(inv), len(answered)) if answered else None, inv],
        "any_hallucination_300": [len(anyh), 300, wilson(len(anyh), 300), anyh],
        "evidence_retrieved": [sum(L[i]["evidence_retrieved"] for i in ans), 200, wilson(sum(L[i]["evidence_retrieved"] for i in ans), 200)],
        "latency_p50_p95": [round(lat[149], 1), round(lat[284], 1)],
        "per_doc": {k: dict(v) for k, v in per_doc.items()}, "per_type": {k: dict(v) for k, v in per_type.items()},
    }
    res[name]["_labels"] = L

# paired comparison on answerable questions
B, A = res["before"]["_labels"], res["after"]["_labels"]
ok = lambda l: l in ("correct",)
fixed = [i for i in B if D[i]["answerable"] and not ok(B[i]["label"]) and ok(A[i]["label"])]
broke = [i for i in B if D[i]["answerable"] and ok(B[i]["label"]) and not ok(A[i]["label"])]
res["paired"] = {"fixed": fixed, "broken": broke}
for n in ("before", "after"):
    res[n].pop("_labels")
json.dump(res, open("results/final_numbers.json", "w"), indent=1)
with open("results/final_review_300.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["id", "source", "answerable", "type", "question", "reference", "before_label", "after_label", "after_answer", "review_note"])
    for i in sorted(D):
        d = D[i]
        w.writerow([i, d["source"], d["answerable"], d["type"], d["question"], d["golden_answer"] or d.get("why_unanswerable"),
                    B[i]["label"], A[i]["label"], A[i]["answer"], (OVR["after"].get(i) or ("", "", A[i]["note"]))[2]])
print(json.dumps({n: {k: v for k, v in res[n].items() if k not in ("per_doc", "per_type")} for n in ("before", "after")}, indent=1))
print("paired fixed", len(fixed), fixed); print("paired broken", len(broke), broke)
print(json.dumps(res["after"]["per_doc"], indent=0)); print(json.dumps(res["after"]["per_type"], indent=0))
