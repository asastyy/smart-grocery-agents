"""A bounded demonstration subset and a reproducible identity/unit audit."""
from smart_grocery.catalog.reviewed import load_reviewed_records, reviewed_planning_recipes
from smart_grocery.catalog.reviewed_ui import NAMES
from smart_grocery.retail.matching import SPECS, resolve_ingredient
from smart_grocery.retail.equivalents import reference_for_recipe

DEMO_IDS = (
    'ml_baked_berry_oatmeal', 'ml_breakfast_banana_split', 'ml_one_pan_spaghetti',
    'ml_chicken_creole', 'ml_pasta_caprese', 'ml_skillet_mac_and_cheese',
    'ml_tofu_scramble', 'ml_zucchini_pizza_boats',
)


def demo_recipes():
    recipes = {r.recipe_id: r for r in reviewed_planning_recipes()}
    return [recipes[key] for key in DEMO_IDS]


def ingredient_matrix():
    rows = []
    details = {r['recipe_id']: r for r in load_reviewed_records()}
    for recipe in demo_recipes():
        for item in recipe.ingredients:
            try:
                retail_id = resolve_ingredient(item.ingredient_id)
                retail_unit = SPECS[retail_id].unit
                status = 'same_dimension' if retail_unit == item.unit else 'unit_conversion_unverified'
            except ValueError:
                retail_id, retail_unit, status = None, None, 'ingredient_not_mapped'
            reference = reference_for_recipe(recipe.recipe_id, item.ingredient_id, item.unit)
            evidence = [d for d in details[recipe.recipe_id]['ingredients'] if d['ingredient_id'] == item.ingredient_id]
            rows.append({'recipe_id': recipe.recipe_id, 'recipe': recipe.title,
                         'ingredient_id': item.ingredient_id, 'name': NAMES.get(item.ingredient_id, item.ingredient_id),
                         'quantity': str(item.quantity), 'recipe_unit': item.unit,
                         'food_state': sorted({e['state'] for e in evidence}),
                         'piece_definition': [e['count_definition'] for e in evidence if e.get('count_definition')],
                         'retail_ingredient_id': retail_id, 'retail_unit': retail_unit, 'status': status,
                         'source': recipe.source, 'reference_id': reference.reference.reference_id if reference else None,
                         'reference_is_approximate': bool(reference), 'quantity_evidence': [e['source_text'] for e in evidence]})
    return rows
