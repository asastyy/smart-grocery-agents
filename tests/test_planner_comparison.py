import importlib.util
import json
import pytest
from pathlib import Path
from types import SimpleNamespace


def load_comparison():
    path = Path(__file__).resolve().parents[1] / "scripts" / "compare_planners.py"
    spec = importlib.util.spec_from_file_location("compare_planners", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_offline_report_records_trace_and_stock_without_api_calls():
    row = load_comparison().run_case("ordinary", "algorithm")
    assert row["error"] is None
    assert row["api_calls"] == 0
    assert row["trace"] and row["inventory_used"]
    assert any(float(item["used"]) > 0 for item in row["inventory_used"])
    assert row["planner_attempts"][0]["candidate_ids"] == [x["recipe_id"] for x in row["input"]["candidates"]]


def test_strict_allergy_reports_no_model_call():
    row = load_comparison().run_case("strict_allergy", "algorithm")
    assert row["api_calls"] == 0
    assert row["result"]["violations"][0]["code"] == "no_candidates"
    assert row["inventory_used"] == []


def test_live_comparison_refuses_mock_configuration(monkeypatch):
    monkeypatch.setenv("MOCK_LLM", "true")
    with pytest.raises(ValueError, match="explicit Gemini"):
        load_comparison().run_case("ordinary", "gemini")


def test_reviewed_cases_use_catalog_slots_and_fail_closed_on_allergy():
    comparison = load_comparison()
    breakfast = comparison.run_case("reviewed_breakfast", "algorithm")
    assert len(breakfast["input"]["input"]["recipes"]) == 50
    assert len(breakfast["input"]["candidates"]) >= 2
    assert all("breakfast" in row["meal_slots"] for row in breakfast["input"]["candidates"])
    assert {meal["slot"] for meal in breakfast["result"]["plan"]["meals"]} == {"breakfast"}
    allergy = comparison.run_case("reviewed_strict_allergy", "algorithm")
    assert allergy["input"]["candidates"] == []
    assert allergy["result"]["violations"][0]["code"] == "no_candidates"


def test_attempt_history_survives_second_planner_failure():
    from smart_grocery.workflow.foodcom import run_candidate_loop
    trace = []
    def planner(*args, **kwargs):
        if trace:
            raise RuntimeError("second attempt failed")
        return {"meals": []}
    with pytest.raises(RuntimeError):
        run_candidate_loop({}, [], lambda plan: {"valid": False, "feedback": "retry"},
                           planner=planner, trace_out=trace)
    assert len(trace) == 1
    assert trace[0]["assessment"]["valid"] is False


def test_budget_status_requires_a_complete_total():
    comparison = load_comparison()
    assert comparison.run_case("ordinary", "algorithm")["budget_status"] == "within_budget"
    assert comparison.run_case("small_budget", "algorithm")["budget_status"] == "over_budget"
    assert comparison.run_case("unknown_price", "algorithm")["budget_status"] == "unknown"


@pytest.mark.parametrize("limit,expected_fallback", [(1, False), (2, True)])
def test_invalid_responses_and_call_cap_are_reported(monkeypatch, limit, expected_fallback):
    from openai.resources.chat.completions import Completions

    comparison = load_comparison()
    monkeypatch.setenv("LLM_API_KEY", "unused-test-key")
    monkeypatch.setenv("LLM_BASE_URL", comparison.GEMINI_URL)
    monkeypatch.setenv("LLM_MODEL", "gemini-test")
    monkeypatch.setenv("MOCK_LLM", "false")
    sent = []

    def invalid(client, **kwargs):
        sent.append(kwargs["model"])
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="invalid"))])

    monkeypatch.setattr(Completions, "create", invalid)
    row = comparison.run_case("ordinary", "gemini", max_api_calls=limit)
    assert len(sent) == row["api_calls"] == limit
    assert row["fallback"] is expected_fallback
    if expected_fallback:
        assert row["error"] is None
        assert [event["event"] for event in row["planner_events"]] == [
            "invalid_response", "invalid_response", "fallback",
        ]
    else:
        assert row["result"] is None
        assert row["error"]["type"] == "ApiCallLimitReached"


def test_critic_advice_reaches_second_planner_call(monkeypatch):
    from openai.resources.chat.completions import Completions

    comparison = load_comparison()
    monkeypatch.setenv("LLM_API_KEY", "unused-test-key")
    monkeypatch.setenv("LLM_BASE_URL", comparison.GEMINI_URL)
    monkeypatch.setenv("LLM_MODEL", "gemini-test")
    monkeypatch.setenv("MOCK_LLM", "false")
    baseline = comparison.run_case("small_budget", "algorithm")
    requests = []

    def reply(client, **kwargs):
        payload = json.loads(kwargs["messages"][1]["content"])
        requests.append(payload)
        if "assessment" in payload:
            content = {"advice": [{"issue_index": 0, "recommendation": "Проверьте бюджет.",
                                   "candidate_ids": []}]}
        else:
            content = {"recipe_ids": [meal["recipe_id"] for meal in baseline["result"]["plan"]["meals"]]}
        return SimpleNamespace(choices=[SimpleNamespace(
            finish_reason="stop", message=SimpleNamespace(content=json.dumps(content)))])

    monkeypatch.setattr(Completions, "create", reply)
    row = comparison.run_case("small_budget", "gemini", critic=True, max_api_calls=3)
    assert row["api_calls_by_role"] == {"planner": 2, "critic": 1}
    assert requests[0]["candidate_recipes"] == requests[2]["candidate_recipes"]
    assert any("Проверьте бюджет" in text for text in requests[2]["validator_feedback"])
    assert row["budget_status"] == "over_budget"
    assert row["result"]["valid"] is False
    assert len(row["trace"]) == 2

    blocked = comparison.run_case("reviewed_strict_allergy", "gemini", critic=True)
    assert blocked["api_calls"] == 0
    assert len(requests) == 3
