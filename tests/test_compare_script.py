"""Smoke test of evaluation/compare_answer_fix.py summarisation with a stubbed pipeline."""
import rag_pipe_line as rp
from evaluation import compare_answer_fix as caf


def test_compare_script_runs_and_summarises(monkeypatch):
    def fake_run(q, sources=None, history=None):
        if "Passivhaus" in q:
            return {"answer": rp.REFUSAL_SENTENCE, "model": "abstained-by-gate", "contexts": [], "gate": {"action": "abstain"}}
        return {"answer": "Scikit-learn and Python [1].", "model": "m", "contexts": ["Python and Scikit-learn"],
                "gate": {"action": "answer"}, "generation_trace": [{"provider": "gemini", "ok": True}]}
    monkeypatch.setattr(rp, "rag_run", fake_run)
    qs = [{"id": "a", "set": "t", "question": "libs?", "answerable": True, "golden": "Scikit-learn and Python."},
          {"id": "b", "set": "t", "question": "Passivhaus R-value?", "answerable": False, "golden": ""}]
    recs = caf.run_config("after", qs, pause=0)
    s = caf.summarize(recs)
    assert s["answerable_refusal_rate"] == 0.0 and s["unanswerable_abstain_rate"] == 1.0
    assert s["invalid_citation_rate"] == 0.0 and s["golden_token_recall"] == 1.0


def test_latency_percentiles_are_ordered():
    recs = [{"answerable": True, "error": None, "answer": "x [1].", "contexts": ["x"], "trace": [],
             "golden": "x", "latency_ms": ms} for ms in (55052.4, 1902.7)]
    s = caf.summarize(recs)
    assert s["latency_p95_ms"] >= s["latency_p50_ms"]
