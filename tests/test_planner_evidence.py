import importlib.util
from pathlib import Path


def test_published_evidence_has_matching_inputs_and_checked_integrity():
    path = Path(__file__).resolve().parents[1] / "scripts/verify_planner_evidence.py"
    spec = importlib.util.spec_from_file_location("verify_planner_evidence", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    summary = module.verify()
    assert len(summary) == 5
    assert summary[0]["rows"] == 26
    assert summary[0]["api_calls"] == 26
