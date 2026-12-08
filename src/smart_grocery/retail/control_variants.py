"""Explicit opt-in variants; source recipes and unverified food facts stay intact."""
import json
from decimal import Decimal
from pathlib import Path

from smart_grocery.retail.demo_data import demo_recipes
from smart_grocery.retail.scenarios import fingerprint
from smart_grocery.schemas.foodcom import Recipe

PATH = Path(__file__).resolve().parents[3] / 'data/reviewed/retail/control_variants.json'


def variant_record(recipe_id):
    rows = [r for r in json.loads(PATH.read_text()) if r['recipe_id'] == recipe_id]
    if len(rows) != 1 or not rows[0]['user_approved']:
        raise ValueError('No unique approved control variant')
    return rows[0]


def full_example_recipe(recipe_id, *, approved_variant=False):
    base = next(r for r in demo_recipes() if r.recipe_id == recipe_id)
    if not approved_variant:
        return base
    row = variant_record(recipe_id)
    if row['base_recipe_fingerprint'] != fingerprint(base) or row['source'] != base.source:
        raise ValueError('Source recipe changed; control variant needs review')
    data = base.model_dump()
    for change in row['ingredient_changes']:
        found = [i for i in data['ingredients'] if i['ingredient_id'] == change['from_id']]
        if len(found) != 1 or found[0]['quantity'] != Decimal(change['source_quantity']) or found[0]['unit'] != change['unit']:
            raise ValueError('Control ingredient anchor changed')
        found[0].update(ingredient_id=change['to_id'], quantity=Decimal(change['quantity']))
    if len({i['ingredient_id'] for i in data['ingredients']}) != len(data['ingredients']):
        raise ValueError('Variant contains duplicate ingredient identities')
    data.update(title=row['title'], instructions=row['instructions'], nutrition=None,
                allergens_status='unknown', allergens=None)
    return Recipe.model_validate(data)
