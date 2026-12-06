from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
import json

import pytest

from smart_grocery.agents.planner import plan_meals_algorithmic
from smart_grocery.tools.personalization import personalize_recipes
from smart_grocery.workflow.golden import load_golden_case
from smart_grocery.workflow.integration import run_integration_workflow
from smart_grocery.workflow.planning_cases import SCENARIOS, load_planning_case, snapshot_planning_case


TODAY = date(2026, 11, 19)


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_control_scenarios(scenario):
    case, provider, slots = load_planning_case(scenario)

    result = run_integration_workflow(
        case.profile, case.inventory, case.recipes, provider, days=case.days,
        as_of=TODAY, slots=slots, planner_override=plan_meals_algorithmic,
    )
    if scenario == "strict_allergy":
        assert result.plan is None
        assert result.violations[0].code == "no_candidates"
        return
    assert result.plan is not None
    assert result.candidate_ids == [r["recipe_id"] for r in snapshot_planning_case(scenario)["candidates"]]
    assert all(meal.recipe_id in result.candidate_ids for meal in result.plan.meals)
    assert [(meal.day, meal.slot, meal.servings) for meal in result.plan.meals] == [
        (day, slot, case.profile.household_size)
        for day in range(1, case.days + 1) for slot in slots
    ]
    if scenario in {"confirmed_stock", "expired_stock", "unconfirmed_stock"}:
        rice = next(line for line in result.shopping_list.lines if line.ingredient_id == "rice")
        assert rice.inventory_quantity == (500 if scenario == "confirmed_stock" else 0)
    if scenario == "unit_mismatch":
        assert "unit_mismatch" in [issue.code for issue in result.violations]
        assert result.shopping_list.estimated_total is None
    if scenario == "small_budget":
        assert any(issue.code == "over_budget" for issue in result.violations)
    if scenario == "unknown_price":
        assert result.shopping_list.estimated_total is None
    if scenario == "excluded_ingredient":
        selected = {meal.recipe_id for meal in result.plan.meals}
        assert all(case.profile.disliked_ingredients[0] not in {i.ingredient_id for i in r.ingredients}
                   for r in case.recipes if r.recipe_id in selected)
    if scenario == "breakfast":
        assert {meal.slot for meal in result.plan.meals} == {"breakfast"}


def test_algorithmic_selection_preserves_ranking_and_repeats_only_after_exhaustion():
    candidates = [{"recipe_id": x, "title": x} for x in ("a", "b", "c")]
    result = plan_meals_algorithmic({"days": 2, "people": 2}, candidates, slots=("lunch", "dinner"))
    assert [meal["recipe_id"] for meal in result["meals"]] == ["a", "b", "c", "a"]
    assert "no LLM call" in result["reasoning_summary"]


def test_expired_and_unconfirmed_stock_do_not_affect_ranking():
    case, _ = load_golden_case()
    item = case.inventory[0].model_copy(update={"expiry_date": TODAY - timedelta(days=1)})
    expired = personalize_recipes(case.profile, case.recipes, [item], as_of=TODAY)
    empty = personalize_recipes(case.profile, case.recipes, [], as_of=TODAY)
    assert [x.recipe_id for x in expired.ranked_recipes] == [x.recipe_id for x in empty.ranked_recipes]
    item = item.model_copy(update={"expiry_date": None, "confidence": Decimal("0.5")})
    unconfirmed = personalize_recipes(case.profile, case.recipes, [item], as_of=TODAY)
    assert [x.recipe_id for x in unconfirmed.ranked_recipes] == [x.recipe_id for x in empty.ranked_recipes]


def test_exclusion_families_cover_forms_without_changing_ingredient_identity():
    from smart_grocery.tools.exclusions import expand_exclusions
    assert {"mushroom", "shiitake", "dried_mushrooms"} <= expand_exclusions(["mushroom"])
    assert "cooked_rice" in expand_exclusions(["dry_rice"])
    assert "mushroom_soup" not in expand_exclusions(["mushroom"])


def test_snapshot_is_stable_and_contains_all_comparison_inputs():
    first = snapshot_planning_case("ordinary")
    assert first == snapshot_planning_case("ordinary")
    assert first["input"]["profile"] and first["input"]["inventory"]
    assert first["offers"] and first["candidates"] and first["slots"]
    saved = Path(__file__).resolve().parents[1] / "fixtures/integration/planning_comparison_cases.json"
    assert json.loads(saved.read_text(encoding="utf-8")) == [snapshot_planning_case(s) for s in SCENARIOS]


def test_mushroom_exclusion_blocks_known_form_in_recipe():
    case, _ = load_golden_case()
    case.profile.allergies = []
    case.profile.disliked_ingredients = ["mushroom"]
    recipe = case.recipes[0].model_copy(deep=True)
    recipe.ingredients[0].ingredient_id = "shiitake"
    decision = personalize_recipes(case.profile, [recipe], as_of=TODAY).decisions[0]
    assert not decision.eligible
    assert "disliked_ingredient" in decision.hard_reasons
