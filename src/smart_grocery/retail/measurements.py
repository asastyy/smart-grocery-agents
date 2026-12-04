"""User measurements are recipe-scoped evidence, never global food densities."""
from datetime import datetime, timezone
from decimal import Decimal

from pydantic import AwareDatetime, Field, model_validator

from smart_grocery.schemas.foodcom import Model, Unit


class KitchenMeasurement(Model):
    recipe_id: str = Field(min_length=1)
    ingredient_id: str = Field(min_length=1)
    source_quantity: Decimal = Field(gt=0)
    source_unit: Unit
    target_quantity: Decimal = Field(gt=0)
    target_unit: Unit
    evidence: str = Field(min_length=5, max_length=500)
    measured_at: AwareDatetime
    purchase_form_confirmed: bool = False
    method: str = 'user_weighed_recipe_ingredient'

    @model_validator(mode='after')
    def check_dimension(self):
        if not self.purchase_form_confirmed:
            raise ValueError('The measurement must account for the purchase form and preparation losses')
        if self.target_unit != 'g' or self.source_unit not in ('ml', 'pcs'):
            raise ValueError('Only explicit ml/pcs to gram kitchen measurements are supported')
        if self.measured_at > datetime.now(timezone.utc):
            raise ValueError('Measurement date cannot be in the future')
        if self.method != 'user_weighed_recipe_ingredient':
            raise ValueError('A guessed density is not a kitchen measurement')
        return self

    def convert(self, amount: Decimal) -> Decimal:
        return amount * self.target_quantity / self.source_quantity


def load_measurements(payload: bytes, recipe) -> list[KitchenMeasurement]:
    """Import atomically; old recipe quantities or another recipe cannot leak in."""
    import json
    if len(payload) > 65536:
        raise ValueError('Measurement file is too large')
    rows = json.loads(payload)
    if not isinstance(rows, list) or len(rows) > 50:
        raise ValueError('Expected at most 50 measurements')
    anchors = {(x.ingredient_id, x.unit): x.quantity for x in recipe.ingredients}
    seen = set()
    result = []
    for row in rows:
        item = KitchenMeasurement.model_validate(row)
        key = (item.ingredient_id, item.source_unit)
        if item.recipe_id != recipe.recipe_id or anchors.get(key) != item.source_quantity or key in seen:
            raise ValueError('Measurement scope, quantity or uniqueness disagrees with recipe')
        seen.add(key)
        result.append(item)
    return result
