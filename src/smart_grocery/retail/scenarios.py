"""Pinned, explicitly synthetic stock examples for a bounded retail demonstration."""
from decimal import Decimal
import hashlib
import json
from pathlib import Path

from smart_grocery.catalog.reviewed import scale_recipe
from smart_grocery.retail.demo_data import demo_recipes
from smart_grocery.schemas.foodcom import IngredientBalance

PRIMARY_IDS = ('ml_baked_berry_oatmeal', 'ml_one_pan_spaghetti', 'ml_chicken_creole',
               'ml_pasta_caprese', 'ml_skillet_mac_and_cheese', 'ml_tofu_scramble')
PATH = Path(__file__).resolve().parents[3]/'data/demo/retail_scenarios.json'


def fingerprint(recipe):
    return hashlib.sha256(recipe.model_dump_json().encode()).hexdigest()


def load_scenarios():
    document = json.loads(PATH.read_text())
    if document['inventory_kind'] != 'synthetic_demonstration_not_user_inventory':
        raise ValueError('Demo provenance is missing')
    recipes = {r.recipe_id:r for r in demo_recipes()}
    scenarios = document['scenarios']
    if len(scenarios) != len(PRIMARY_IDS) or {x['recipe_id'] for x in scenarios} != set(PRIMARY_IDS):
        raise ValueError('Primary recipe coverage changed')
    for scenario in scenarios:
        recipe = recipes[scenario['recipe_id']]
        if scenario['recipe_fingerprint'] != fingerprint(recipe):
            raise ValueError('Recipe changed after the demonstration was audited')
        keys = [(x['ingredient_id'],x['unit']) for x in scenario['inventory']]
        if len(keys)!=len(set(keys)) or set(keys)!={(i.ingredient_id,i.unit) for i in recipe.ingredients}:
            raise ValueError('Demo inventory does not cover the actual recipe')
        if any(not Decimal(x['quantity']).is_finite() or Decimal(x['quantity']) < 0 for x in scenario['inventory']):
            raise ValueError('Invalid demo inventory quantity')
    return scenarios


def scenario_balances(scenario, *, empty=False, people=None):
    recipe = next(r for r in demo_recipes() if r.recipe_id==scenario['recipe_id'])
    stock = {(i['ingredient_id'],i['unit']):Decimal(i['quantity']) for i in scenario['inventory']}
    return [IngredientBalance(ingredient_id=i.ingredient_id, unit=i.unit, required_quantity=i.quantity,
            inventory_quantity=0 if empty else stock[i.ingredient_id,i.unit])
            for i in scale_recipe(recipe, people or scenario['people'])]
