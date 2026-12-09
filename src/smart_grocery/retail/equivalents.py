"""Sourced kitchen estimates; never impersonate a weighing or a verified purchase."""
from decimal import Decimal
from functools import lru_cache
import json
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, Field, HttpUrl

from smart_grocery.catalog.reviewed import load_reviewed_records
from smart_grocery.schemas.foodcom import Model

ROOT = Path(__file__).resolve().parents[3]
REFERENCE_PATH = ROOT/'data/reviewed/retail/volume_equivalents.json'


class ReferenceEquivalent(Model):
    reference_id: str
    ingredient_id: str
    volume_ml: Decimal = Field(gt=0)
    mass_g: Decimal = Field(gt=0)
    product_form: str
    source: HttpUrl
    retrieved_at: AwareDatetime
    kind: Literal['approximate_reference_equivalent'] = 'approximate_reference_equivalent'


class RecipeEquivalent(Model):
    recipe_id: str
    ingredient_id: str
    recipe_source: HttpUrl
    source_quantity: Decimal = Field(gt=0)
    source_unit: Literal['ml'] = 'ml'
    form_evidence: str
    reference: ReferenceEquivalent

    def convert(self, amount: Decimal) -> Decimal:
        return amount * self.reference.mass_g / self.reference.volume_ml


@lru_cache(maxsize=128)
def reference_for_recipe(recipe_id: str, ingredient_id: str, unit: str) -> RecipeEquivalent | None:
    if unit != 'ml':
        return None
    rows = {r['recipe_id']: r for r in load_reviewed_records()}
    recipe = rows.get(recipe_id)
    if recipe is None:
        return None
    items = [i for i in recipe['ingredients'] if i['ingredient_id']==ingredient_id and i['unit']==unit]
    if len(items) != 1:
        return None
    item = items[0]
    text = item['selected_text'].casefold()
    source_text = item['source_text'].casefold()
    # Only explicitly reviewed forms. Counts, edible yields, prepared sauces and
    # generically named oats/cheese are outside this bounded reference layer.
    form_checks = {
        'salt': 'salt' in text and not any(w in source_text for w in ('kosher', 'coarse', 'flake', 'sea salt')),
        'rolled_oats': 'old fashioned rolled oats' in text,
        'brown_sugar': 'packed brown sugar' in text,
        'all_purpose_flour': 'flour' in text and not any(w in text for w in ('whole', 'self-rising', 'bread')),
        'sugar': 'sugar' in text and not any(w in text for w in ('brown', 'powdered', 'substitute')),
        'baking_powder': 'baking powder' in text,
        'butter': 'butter' in text and not any(w in source_text for w in ('melted',)),
        'mozzarella': 'shredded mozzarella' in text,
        'raspberry': 'raspberries' in text and 'fresh' in source_text and 'frozen' not in text,
    }
    if not form_checks.get(ingredient_id, False):
        return None
    refs = [ReferenceEquivalent.model_validate(x) for x in json.loads(REFERENCE_PATH.read_text())]
    reference = next((x for x in refs if x.ingredient_id==ingredient_id), None)
    if reference is None:
        return None
    return RecipeEquivalent(recipe_id=recipe_id, ingredient_id=ingredient_id,
        recipe_source=recipe['source'], source_quantity=item['quantity'],
        form_evidence=item['source_text'], reference=reference)
