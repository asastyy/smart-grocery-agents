from decimal import Decimal

import pytest
from streamlit.testing.v1 import AppTest

from smart_grocery.retail.recipe_requirements import (
    RecipeRequirementConflict, apply_recipe_requirements,
    extract_selected_requirements, recipe_requirements,
)
from smart_grocery.retail.matching import match_product
from smart_grocery.retail.requirements import ProductRequirements


@pytest.mark.parametrize('iid,text,expected', [
    ('milk', '2 cups 1%', {'milk_fat_percent': Decimal('1')}),
    ('milk', '1 cup nonfat', {'milk_fat_class': 'nonfat'}),
    ('milk', '1 cup milk', {}),
    ('milk', '1 cup nonfat or 1% milk', {}),
    ('milk', '1 cup 1% or 2% milk', {}),
    ('milk', '1 cup ultra-pasteurized milk', {'milk_processing': 'uht'}),
    ('rice', '1 cup brown rice', {'rice_variety': 'brown'}),
    ('rice', '1 cup white and brown rice', {}),
    ('tomato', '10 cherry tomatoes', {'tomato_variety': 'cherry'}),
    ('tomato', '2 tomatoes, chopped', {}),
    ('chicken_breast', '1 pound chicken breast', {}),
])
def test_only_explicit_supported_attributes(iid, text, expected):
    assert extract_selected_requirements(iid, text) == expected


def test_frozen_choices_and_unknowns():
    fields, evidence = recipe_requirements(['ml_baked_berry_oatmeal'])
    assert fields['milk'] == {'milk_fat_percent': Decimal('1')}
    assert evidence[0]['selected_text'] == '2 cups 1%'
    assert evidence[0]['source'].startswith('https://')
    assert recipe_requirements(['unknown']) == ({}, [])
    assert recipe_requirements(['ml_baked_berry_oatmeal'], ingredient_ids={'rice'}) == ({}, [])
    assert recipe_requirements(['ml_skillet_mac_and_cheese'])[0]['milk'] == {'milk_fat_class': 'nonfat'}


def test_recipe_constraints_cannot_be_relaxed_by_preferences():
    result = apply_recipe_requirements({'milk': ProductRequirements(milk_fat_percent=3.2)}, {'milk': {'milk_fat_class': 'nonfat'}})
    assert result['milk'].milk_fat_percent is None
    assert result['milk'].milk_fat_class == 'nonfat'
    assert match_product('milk', 'Молоко 3,2%', requirements=result['milk']).status == 'rejected'
    assert match_product('milk', 'Молоко', requirements=result['milk']).status == 'review'
    assert match_product('milk', 'Молоко обезжиренное', requirements=result['milk']).status == 'accepted'
    assert match_product('milk', 'Молоко козье обезжиренное', requirements=result['milk']).status == 'rejected'


def test_conflicting_fat_requirements_stop_shared_purchase():
    with pytest.raises(RecipeRequirementConflict):
        recipe_requirements(['ml_baked_berry_oatmeal', 'ml_skillet_mac_and_cheese'])
    rows = {str(n): {'source': 'https://example.com', 'ingredients': [{'ingredient_id': 'milk', 'selected_text': f'1 cup {n}% milk'}]} for n in (1, 2)}
    with pytest.raises(RecipeRequirementConflict):
        recipe_requirements(rows, records=rows)


def test_recipe_ui_applies_locked_fat_and_exports_evidence():
    app = AppTest.from_string("""
from smart_grocery.retail.preview_ui import render_purchase_preview
from smart_grocery.schemas.foodcom import IngredientBalance
render_purchase_preview([IngredientBalance(ingredient_id='milk', unit='ml', required_quantity=200, inventory_quantity=0)], recipe_id='ml_baked_berry_oatmeal', key='source')
""").run(timeout=20)
    assert not app.exception
    preview = app.session_state['source_cache']['preview']
    assert preview.product_requirements['milk'].milk_fat_percent == 1
    assert preview.recipe_requirement_evidence[0]['selected_text'] == '2 cups 1%'
    assert not app.checkbox
    assert any('жирность молока 1%' in x.value for x in app.caption)
    from smart_grocery.retail.export import preview_csv
    assert '2 cups 1%' in preview_csv(preview).decode('utf-8-sig')


def test_conflict_ui_stops_before_provider_query():
    app = AppTest.from_string("""
from smart_grocery.retail.preview_ui import render_purchase_preview
from smart_grocery.schemas.foodcom import IngredientBalance
render_purchase_preview([IngredientBalance(ingredient_id='milk', unit='ml', required_quantity=200, inventory_quantity=0)], recipe_ids=['ml_baked_berry_oatmeal','ml_skillet_mac_and_cheese'], key='conflict')
""").run(timeout=20)
    assert not app.exception
    assert app.warning and 'разные варианты жирности' in app.warning[0].value
    assert 'conflict_cache' not in app.session_state


@pytest.mark.parametrize('title,status', [
    ('Молоко обезжиренное 3,2%', 'review'),
    ('Молоко 0%', 'accepted'),
    ('Молоко 1%', 'rejected'),
])
def test_nonfat_label_never_hides_conflicting_percentage(title, status):
    assert match_product('milk', title, requirements=ProductRequirements(milk_fat_class='nonfat')).status == status


def test_report_cannot_claim_an_unapplied_recipe_requirement():
    from smart_grocery.retail.preview import build_purchase_preview
    from smart_grocery.retail.snapshot import expanded_snapshot_provider
    _, evidence = recipe_requirements(['ml_baked_berry_oatmeal'])
    provider = expanded_snapshot_provider()
    try:
        with pytest.raises(ValueError, match='evidence must match'):
            build_purchase_preview([], provider, recipe_requirement_evidence=evidence)
    finally:
        provider.close()
