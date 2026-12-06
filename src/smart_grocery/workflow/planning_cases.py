"""Fixed offline inputs for future like-for-like planner comparisons."""
from datetime import date, timedelta
from decimal import Decimal

from smart_grocery.agents.planner import MAX_CANDIDATES
from smart_grocery.catalog.reviewed import reviewed_planning_recipes
from smart_grocery.tools.personalization import personalize_recipes
from smart_grocery.workflow.golden import load_golden_case

AS_OF = date(2026, 11, 19)
SCENARIOS = ("ordinary", "small_budget", "confirmed_stock", "expired_stock",
             "unconfirmed_stock", "excluded_ingredient", "unit_mismatch",
             "unknown_price", "breakfast", "strict_allergy")
REVIEWED_SCENARIOS = ("reviewed_breakfast", "reviewed_main_meals", "reviewed_strict_allergy")


def load_planning_case(name):
    if name not in SCENARIOS + REVIEWED_SCENARIOS:
        raise ValueError(f"Unknown scenario: {name}")
    case, provider = load_golden_case()
    slots = ("lunch", "dinner")
    if name in REVIEWED_SCENARIOS:
        case.recipes = reviewed_planning_recipes()
        case.days = 2
        case.profile.max_cooking_time = 120
        case.profile.allergies = ["peanut"] if name == "reviewed_strict_allergy" else []
        if name == "reviewed_breakfast":
            slots = ("breakfast",)
    elif name == "small_budget":
        case.profile.budget = Decimal("1")
    elif name == "expired_stock":
        case.inventory[0].expiry_date = AS_OF - timedelta(days=1)
    elif name == "unconfirmed_stock":
        case.inventory[0].confidence = Decimal("0.5")
    elif name == "unit_mismatch":
        item = case.inventory[0]
        item.unit = "pcs" if item.unit != "pcs" else "g"
    elif name == "excluded_ingredient":
        case.profile.disliked_ingredients = [case.recipes[0].ingredients[0].ingredient_id]
    elif name == "unknown_price":
        for offer in provider._offers.values():
            offer.price = None
    elif name == "breakfast":
        slots = ("breakfast",)
        for recipe in case.recipes:
            recipe.meal_slots = ["breakfast"]
    elif name == "strict_allergy":
        case.profile.allergies = ["peanut"]
        for recipe in case.recipes:
            recipe.allergens_status, recipe.allergens = "unknown", None
    return case, provider, slots


def snapshot_planning_case(name):
    case, provider, slots = load_planning_case(name)
    recipes = [r for r in case.recipes if not r.meal_slots or set(slots) <= set(r.meal_slots)]
    candidates = personalize_recipes(case.profile, recipes, case.inventory,
                                     as_of=AS_OF, limit=MAX_CANDIDATES).ranked_recipes
    return {"scenario": name, "as_of": AS_OF.isoformat(), "slots": list(slots),
            "input": case.model_dump(mode="json"),
            "offers": [o.model_dump(mode="json") for o in provider._offers.values()],
            "candidates": [r.model_dump(mode="json") for r in candidates]}
