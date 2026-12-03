"""Regression test for EV-01: compare_ragas.gold() crashed with NameError (os not imported)."""
import importlib.util
from pathlib import Path


def test_compare_ragas_gold_loads_dataset():
    path = Path(__file__).resolve().parents[1] / "evaluation" / "compare_ragas.py"
    spec = importlib.util.spec_from_file_location("compare_ragas_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    rows = mod.gold()
    assert len(rows) == 50
