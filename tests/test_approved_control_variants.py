from ui_helpers import navigate
import json
from decimal import Decimal
from pathlib import Path
import runpy

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from smart_grocery.retail.control_variants import full_example_recipe
from smart_grocery.retail.full_examples import CASE_IDS, build_full_example, full_example_provider, full_example_references, full_example_units, measurement_template
from smart_grocery.retail.matching import match_product
from smart_grocery.retail.preview import build_purchase_preview
from smart_grocery.schemas.foodcom import IngredientBalance

ROOT=Path(__file__).resolve().parents[1]


def offline(monkeypatch):
    monkeypatch.setattr(httpx.Client, 'send', lambda *a, **k: pytest.fail('Control variant used network'))


@pytest.mark.parametrize('people', [1,2,4,7])
@pytest.mark.parametrize('rid', CASE_IDS)
def test_all_variant_ingredients_covered_with_whole_packages_and_empty_stock(monkeypatch, rid, people):
    offline(monkeypatch)
    original=full_example_recipe(rid).model_dump_json()
    result=build_full_example(rid,people=people,approved_variant=True)
    preview=result['preview']
    assert result['all_ingredients_priced'] and result['gaps']==[]
    assert preview.catalogue_total>0 and preview.confirmed_total is None
    assert preview.uses_reference_equivalents and not result['cooking_tested']
    assert result['variant_id'] and result['recipe_fingerprint']!=result['base_recipe_fingerprint']
    for line in preview.lines:
        assert line.inventory_quantity==0 and line.measurement is None
        quote=line.catalogue_quote.quote
        assert quote.package_count>=1 and isinstance(quote.package_count,int)
        assert quote.purchased_quantity>=line.retail_missing_quantity
        assert quote.surplus_quantity>=0
    assert full_example_recipe(rid).model_dump_json()==original
    assert full_example_recipe(rid,approved_variant=True).allergens_status=='unknown'
    assert full_example_recipe(rid,approved_variant=True).nutrition is None
    assert measurement_template(rid,approved_variant=True)['measurements']==[]
    # Source versions are still incomplete, rather than silently rewritten.
    assert not build_full_example(rid,people=people)['all_ingredients_priced']


def test_pinned_two_portion_totals_and_explicit_prepared_mustard_quantity():
    boats=build_full_example(CASE_IDS[0],approved_variant=True)['preview']
    mac=build_full_example(CASE_IDS[1],approved_variant=True)['preview']
    assert boats.catalogue_total==Decimal('955')
    assert mac.catalogue_total==Decimal('970')
    mustard=next(x for x in mac.lines if x.ingredient_id=='prepared_dijon_mustard')
    assert mustard.required_quantity==Decimal('4.92892159375')/2
    assert mustard.retail_missing_quantity==Decimal('2.56303922875')
    assert mustard.catalogue_quote.offer.product_id=='62717'
    pasta=next(x for x in mac.lines if x.ingredient_id=='dry_wholegrain_spelt_elbows')
    assert pasta.catalogue_quote.offer.product_id=='99466'
    assert pasta.retail_missing_quantity==Decimal('78.71290628355')
    recipe=full_example_recipe(CASE_IDS[1],approved_variant=True)
    assert 'горчичный порошок' not in ' '.join(recipe.instructions)
    assert 'готовую горчицу' in ' '.join(recipe.instructions)


@pytest.mark.parametrize('iid,title', [
    ('dry_macaroni', 'Макароны ц/з из полбы "Рожки"'),
    ('mustard_powder', 'Горчица "Дижонская"'),
    ('dry_wholegrain_spelt_elbows', 'Макароны рожки'),
    ('prepared_dijon_mustard', 'Горчичный порошок'),
    ('prepared_dijon_mustard', 'Горчичный соус'),
])
def test_variants_do_not_weaken_original_product_identity(iid,title):
    assert match_product(iid,title).status!='accepted'


def test_references_can_be_disabled_and_do_not_confirm_allergy_safety():
    rid=CASE_IDS[0]
    recipe=full_example_recipe(rid,approved_variant=True)
    balances=[IngredientBalance(ingredient_id=i.ingredient_id,unit=i.unit,required_quantity=i.quantity,inventory_quantity=0) for i in recipe.ingredients]
    provider=full_example_provider(rid)
    try:
        kwargs=dict(recipe_id=rid,retail_units=full_example_units(rid),reference_overrides=full_example_references(rid,approved_variant=True))
        no_refs=build_purchase_preview(balances,provider,use_references=False,**kwargs)
        assert no_refs.catalogue_total is None
        allergic=build_purchase_preview(balances,provider,use_references=True,allergies=['milk'],**kwargs)
        assert allergic.confirmed_total is None
        assert any('allergens_unknown' in q.blockers for l in allergic.lines for q in l.offers)
    finally:provider.close()


def test_cli_approved_variants_are_complete_estimates_with_exported_provenance(monkeypatch,tmp_path,capsys):
    offline(monkeypatch)
    monkeypatch.setattr('sys.argv',['check_full_purchase_examples.py','--approved-variants','--output',str(tmp_path)])
    main=runpy.run_path(str(ROOT/'scripts/check_full_purchase_examples.py'))['main']
    assert main()==0
    report=json.loads((tmp_path/'readiness.json').read_text())
    assert report['all_examples_priced'] and report['approved_variants'] and report['network_requests']==0
    assert [Decimal(c['catalogue_total']) for c in report['cases']]==[Decimal('955'), Decimal('970')]
    assert all(c['confirmed_total'] is None for c in report['cases'])
    for rid in CASE_IDS:
        data=json.loads((tmp_path/(rid+'.json')).read_text())
        assert data['confirmed_total'] is None and data['uses_reference_equivalents']
        csv=(tmp_path/(rid+'.csv')).read_text(encoding='utf-8-sig')
        assert rid+'_reviewed_variant_v1' in csv and 'Справочная оценка' in csv
        assert 'https://' in csv


def test_ui_separates_original_variant_and_saved_stock_and_blocks_allergy(monkeypatch):
    offline(monkeypatch)
    monkeypatch.setenv('MOCK_LLM','true')
    app=AppTest.from_file(ROOT/'app.py',default_timeout=30).run()
    navigate(app, 'Товары магазинов')
    app.selectbox(key='retail_recipe').set_value(CASE_IDS[1]).run()
    app.checkbox(key='full_case_'+CASE_IDS[1]).check().run()
    assert app.session_state['recipe_purchase_cache']['preview'].catalogue_total is None
    app.checkbox(key='approved_variant_'+CASE_IDS[1]).check().run()
    assert not app.exception
    preview=app.session_state['recipe_purchase_cache']['preview']
    assert preview.catalogue_total==970 and preview.confirmed_total is None
    assert all(line.inventory_quantity==0 for line in preview.lines)
    assert any('готовую горчицу' in x.value for x in app.markdown)
    app.checkbox(key='approved_variant_'+CASE_IDS[1]).uncheck().run()
    assert app.session_state['recipe_purchase_cache']['preview'].catalogue_total is None
    app.checkbox(key='approved_variant_'+CASE_IDS[1]).check().run()
    app.text_input(key='retail_recipe_allergies').set_value('молоко').run()
    assert not app.exception and any('Подбор товаров остановлен' in x.value for x in app.warning)
    assert not any(x.key in ('recipe_purchase_csv','recipe_purchase_json') for x in app.get('download_button'))


def test_source_revision_requires_variant_review(monkeypatch,tmp_path):
    from smart_grocery.retail import control_variants
    data=json.loads(control_variants.PATH.read_text())
    data[0]['base_recipe_fingerprint']='changed_source'
    path=tmp_path/'variants.json';path.write_text(json.dumps(data))
    monkeypatch.setattr(control_variants,'PATH',path)
    with pytest.raises(ValueError,match='needs review'):
        full_example_recipe(CASE_IDS[0],approved_variant=True)
