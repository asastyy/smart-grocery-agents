"""Compare fixed scenarios; live mode sends requests to Gemini."""
import argparse
import json
import os
import sys
import time
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from dotenv import load_dotenv
from smart_grocery.agents.planner import plan_meals, plan_meals_algorithmic
from smart_grocery.workflow.integration import run_integration_workflow
from smart_grocery.workflow.planning_cases import AS_OF, REVIEWED_SCENARIOS, SCENARIOS, load_planning_case, snapshot_planning_case

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"


class ApiCallLimitReached(RuntimeError):
    """Stop before issuing another billable request."""
from smart_grocery.schemas.foodcom import Ingredient, Plan, Request
from smart_grocery.tools.inventory import available_inventory
from smart_grocery.tools.budget_v2 import measure_plan


def run_case(name, mode, *, critic=False, max_api_calls=None):
    if mode not in {"algorithm", "gemini"}:
        raise ValueError("Unknown planning mode")
    if mode == "gemini" and (os.getenv("MOCK_LLM", "true").lower() != "false"
                             or os.getenv("LLM_BASE_URL", "").rstrip("/") != GEMINI_URL.rstrip("/")
                             or not os.getenv("LLM_MODEL", "").startswith("gemini-")):
        raise ValueError("Live comparison requires explicit Gemini configuration and MOCK_LLM=false")
    case, provider, slots = load_planning_case(name)
    snapshot = snapshot_planning_case(name)
    attempts, calls, fallback, trace = [], [], [], []
    original = None
    if mode == "gemini":
        import openai
        original = openai.resources.chat.completions.Completions.create

    def planner(request, candidates, feedback=None, *, slots):
        attempts.append({"feedback": feedback, "candidate_ids": [x.recipe_id for x in candidates]})
        if mode == "gemini":
            result = plan_meals(request, candidates, feedback, slots=slots, telemetry=fallback)
        else:
            result = plan_meals_algorithmic(request, candidates, feedback, slots=slots)
        return result

    def count_call(client, *args, **kwargs):
        if max_api_calls is not None and len(calls) >= max_api_calls:
            raise ApiCallLimitReached("Comparison API call limit reached")
        system = kwargs.get("messages", [{}])[0].get("content", "")
        from smart_grocery.agents.critic import SYSTEM_PROMPT
        role = "critic" if system == SYSTEM_PROMPT else "planner"
        call = {"role": role, "status": "started"}
        calls.append(call)
        try:
            response = original(client, *args, **kwargs)
        except Exception as exc:
            call.update(status="error", error_type=type(exc).__name__,
                        status_code=getattr(exc, "status_code", None))
            raise
        call["status"] = "response_received"
        return response

    start = time.perf_counter()
    result, error = None, None
    try:
        with patch("openai.resources.chat.completions.Completions.create", new=count_call) if original else nullcontext():
            result = run_integration_workflow(case.profile, case.inventory, case.recipes, provider,
                days=case.days, as_of=AS_OF, slots=slots, planner_override=planner,
                use_critic_with_override=critic and mode == "gemini", trace_out=trace)
    except Exception as exc:
        error = {"type": type(exc).__name__, "status_code": getattr(exc, "status_code", None)}
    elapsed = round(time.perf_counter() - start, 3)
    data = result.model_dump(mode="json") if result else None
    ids = [m["recipe_id"] for m in data["plan"]["meals"]] if data and data["plan"] else []
    ranks = {recipe["recipe_id"]: index + 1 for index, recipe in enumerate(snapshot["candidates"])}
    stock_usage = []
    if data and data["plan"]:
        req = Request(days=case.days, people=case.profile.household_size, budget=case.profile.budget,
                      currency=case.profile.currency, diet=case.profile.dietary_pattern,
                      max_cook_minutes=case.profile.max_cooking_time,
                      pantry=[Ingredient.model_validate(x, from_attributes=True) for x in available_inventory(case.inventory, as_of=AS_OF)])
        balances, _, _ = measure_plan(req, Plan.model_validate(data["plan"]), case.recipes, slots=slots)
        stock_usage = [{"ingredient_id": b.ingredient_id, "unit": b.unit,
                        "used": str(min(b.required_quantity, b.inventory_quantity)) if b.unit_compatible else "0"}
                       for b in balances]
    serialized_trace = [{"attempt": x["attempt"], "plan": x["plan"],
                         "valid": x["assessment"]["valid"],
                         "violations": [v.model_dump(mode="json") for v in x["assessment"]["violations"]]}
                        for x in trace]
    shopping = result.shopping_list if result else None
    budget_status = "unknown"
    if shopping is not None and shopping.estimated_total is not None:
        budget_status = "over_budget" if shopping.estimated_total > case.profile.budget else "within_budget"
    return {"scenario": name, "mode": mode, "input": snapshot, "result": data,
            "planner_attempts": attempts, "api_calls": len(calls),
            "fallback": any(x["event"] == "fallback" for x in fallback), "planner_events": fallback,
            "api_calls_by_role": {role: sum(call["role"] == role for call in calls) for role in ("planner", "critic")},
            "api_events": calls, "budget_status": budget_status,
            "trace": serialized_trace, "inventory_used": stock_usage,
            "adjacent_recipe_repeats": sum(left == right for left, right in zip(ids, ids[1:])),
            "mean_candidate_rank": sum(ranks[rid] for rid in ids) / len(ids) if ids else None,
            "error": error, "elapsed_seconds": elapsed,
            "unique_recipe_fraction": len(set(ids)) / len(ids) if ids else None,
            "unpriced_lines": sum(line["estimated_total"] is None for line in data["shopping_list"]["lines"]) if data and data["shopping_list"] else None}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--critic", action="store_true", help="Enable critic for Gemini")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--case", choices=SCENARIOS + REVIEWED_SCENARIOS, action="append")
    selection.add_argument("--all-cases", action="store_true", help="Include the reviewed catalogue cases")
    parser.add_argument("--max-api-calls", type=int, default=30)
    parser.add_argument("--repeat", type=int, default=1, choices=(1, 2, 3))
    args = parser.parse_args()
    if args.max_api_calls < 1:
        parser.error("--max-api-calls must be positive")
    if args.live:
        load_dotenv(ROOT / ".env", override=True)
        if not os.getenv("LLM_API_KEY"):
            parser.error("Set LLM_API_KEY in the local .env before a live comparison")
        os.environ.update(LLM_BASE_URL=GEMINI_URL, LLM_MODEL="gemini-3.5-flash-lite",
                          CRITIC_MODEL="gemini-3.5-flash-lite", MOCK_LLM="false")
    rows = []
    remaining_calls = args.max_api_calls
    cases = SCENARIOS + REVIEWED_SCENARIOS if args.all_cases else (args.case or SCENARIOS)
    for name in cases:
        for repetition in range(1, args.repeat + 1):
            rows.append({**run_case(name, "algorithm"), "repetition": repetition})
            if args.live:
                row = run_case(name, "gemini", critic=args.critic, max_api_calls=remaining_calls)
                rows.append({**row, "repetition": repetition})
                remaining_calls -= row["api_calls"]
    args.output.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Saved {len(rows)} results to {args.output}")
