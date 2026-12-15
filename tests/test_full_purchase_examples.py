from ui_helpers import navigate
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import runpy

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from smart_grocery.retail.full_examples import CASE_IDS, build_full_example, full_example_provider, measurement_template
from smart_grocery.retail.matching import match_product
from smart_grocery.retail.measurements import KitchenMeasurement, load_measurements
from smart_grocery.retail.demo_data import demo_recipes

ROOT=Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('rid', CASE_IDS)
def test_empty_stock_examples_do_not_claim_completeness_without_measurements(monkeypatch,rid):
    monkeypatch.setattr(httpx.Client,'send',lambda *a,**k:pytest.fail('Offline case used network'))
    case=build_full_example(rid)
    assert not case['all_ingredients_priced'] and not case['cooking_tested']
    assert case['gaps'] and case['inventory_scenario']=='empty_no_hidden_stock'
    assert case['preview'].calculation_context=='empty_stock_control'
    if rid == 'ml_skillet_mac_and_cheese':
        from smart_grocery.retail.export import preview_csv
        assert '1%' in preview_csv(case['preview']).decode('utf-8-sig')
        assert case['preview'].source_choices
    assert len(case['offer_coverage'])==len(case['preview'].lines)
    assert not any(x['address_stock_confirmed'] for x in case['offer_coverage'])
    assert case['preview'].catalogue_total is None and case['preview'].confirmed_total is None
    assert all(x.inventory_quantity==0 and x.missing_quantity==x.required_quantity for x in case['preview'].lines)
    template=measurement_template(rid)
    assert all(x['target_quantity_g'] is None and x['measured_at'] is None and not x['purchase_form_confirmed']
               for x in template['measurements'])
    with pytest.raises(ValueError):
        load_measurements(json.dumps(template).encode(),next(r for r in demo_recipes() if r.recipe_id==rid))


def test_supplement_keeps_sources_dates_and_recipe_specific_milk_choice():
    p=full_example_provider('ml_skillet_mac_and_cheese')
    try:
        assert p.search_products('water') and p.search_products('tomato_pasta_sauce')
        milk=p.search_products('milk')
        assert milk and all('1%' in o.title and o.price==96 for o in milk)
        for key in ('water','tomato_pasta_sauce','milk'):
            assert all(o.retrieved_at.date().isoformat()=='2026-12-08' and o.availability=='unknown'
                       and o.allergens_status=='unknown' for o in p.search_products(key))
    finally:p.close()


@pytest.mark.parametrize('iid,title',[
 ('water','Вода питьевая газированная, 1 л'),
 ('water','Напиток со вкусом лимона, 1 л'),
 ('tomato_pasta_sauce','Томатная паста, 260 г'),
 ('tomato_pasta_sauce','Соус для макарон с кусочками томатов и мясом'),
])
def test_supplement_does_not_accept_different_products(iid,title):
    assert match_product(iid,title).status!='accepted'


def test_complete_path_is_tested_only_with_explicit_synthetic_weights(monkeypatch):
    monkeypatch.setattr(httpx.Client,'send',lambda *a,**k:pytest.fail('Offline case used network'))
    rid='ml_zucchini_pizza_boats'
    measures=[KitchenMeasurement(recipe_id=rid,ingredient_id=row['ingredient_id'],source_quantity=row['source_quantity'],
        source_unit=row['source_unit'],target_quantity=10,target_unit='g',
        evidence='SYNTHETIC TEST ONLY, NOT A PHYSICAL MEASUREMENT',
        measured_at=datetime.now(timezone.utc)-timedelta(seconds=1),purchase_form_confirmed=True)
        for row in measurement_template(rid)['measurements']]
    result=build_full_example(rid,measurements=measures)
    assert result['all_ingredients_priced'] and result['preview'].confirmed_total is None
    assert not result['gaps'] and result['preview'].uses_reference_equivalents
    # Generated public templates must stay empty after an isolated synthetic test.
    assert all(m['target_quantity_g'] is None for m in measurement_template(rid)['measurements'])


def test_cli_exit_code_distinguishes_pending_data_from_ready_purchase(monkeypatch,tmp_path,capsys):
    monkeypatch.setattr(httpx.Client,'send',lambda *a,**k:pytest.fail('Offline CLI used network'))
    monkeypatch.setattr('sys.argv',['check_full_purchase_examples.py','--output',str(tmp_path)])
    main=runpy.run_path(str(ROOT/'scripts/check_full_purchase_examples.py'))['main']
    assert main()==2
    report=json.loads((tmp_path/'readiness.json').read_text())
    assert report['network_requests']==0 and not report['all_examples_priced']
    assert len(list(tmp_path.glob('*.csv')))==2


def test_control_ui_ignores_saved_stock_and_keeps_normal_mode_separate(monkeypatch):
    monkeypatch.setenv('MOCK_LLM','true')
    monkeypatch.setattr(httpx.Client,'send',lambda *a,**k:pytest.fail('Offline UI used network'))
    app=AppTest.from_file(ROOT/'app.py',default_timeout=30).run()
    navigate(app, 'Товары магазинов')
    app.selectbox(key='retail_recipe').set_value('ml_skillet_mac_and_cheese').run()
    app.button(key='retail_load_example').click().run()
    preview = app.session_state['recipe_purchase_cache']['preview']
    assert preview.catalogue_total is None  # Source choice is nonfat, not the snapshot's 1% milk.
    assert preview.product_requirements['milk'].milk_fat_class == 'nonfat'
    assert any(x.ingredient_id == 'milk' and 'no_matching_offer' in x.issues for x in preview.lines)
    app.checkbox(key='full_case_ml_skillet_mac_and_cheese').check().run()
    assert not app.exception
    result=app.session_state['recipe_purchase_cache']['preview']
    assert all(line.inventory_quantity==0 for line in result.lines)
    assert result.catalogue_total is None and app.button(key='recipe_purchase_refresh').disabled
    assert any('1%' in item.value for item in app.caption)
    app.checkbox(key='full_case_ml_skillet_mac_and_cheese').uncheck().run()
    assert not app.exception
    preview = app.session_state['recipe_purchase_cache']['preview']
    assert preview.catalogue_total is None  # Source choice is nonfat, not the snapshot's 1% milk.
    assert preview.product_requirements['milk'].milk_fat_class == 'nonfat'
    assert any(x.ingredient_id == 'milk' and 'no_matching_offer' in x.issues for x in preview.lines)


@pytest.mark.parametrize('title,quoted', [('Соль пищевая каменная, 1 кг',False),('Соль поваренная Экстра, 1 кг',True)])
def test_table_salt_reference_is_not_applied_to_unverified_grind(title,quoted):
    from smart_grocery.retail.preview import build_purchase_preview
    from smart_grocery.retail.models import RetailOffer
    from smart_grocery.schemas.foodcom import IngredientBalance
    class Provider:
        def search_products(self,key):
            return [RetailOffer(retailer='synthetic_test',product_id='salt',ingredient_id='salt',title=title,
                package_quantity=1000,package_unit='g',price=50,currency='RUB',retrieved_at=datetime.now(timezone.utc),
                price_source='synthetic',package_source='synthetic')]
    result=build_purchase_preview([IngredientBalance(ingredient_id='salt',unit='ml',required_quantity=1,inventory_quantity=0)],
        Provider(),recipe_id='ml_skillet_mac_and_cheese',use_references=True)
    assert (result.lines[0].catalogue_quote is not None)==quoted
    assert result.confirmed_total is None
    if not quoted:
        assert 'reference_product_form_unverified' in result.lines[0].issues
