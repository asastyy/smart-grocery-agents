from datetime import datetime, timedelta, timezone
from decimal import Decimal
import csv
import io
from pathlib import Path

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from smart_grocery.retail.acceptance import build_acceptance_report
from smart_grocery.retail.equivalents import reference_for_recipe
from smart_grocery.retail.export import preview_csv
from smart_grocery.retail.measurements import KitchenMeasurement
from smart_grocery.retail.models import RetailOffer
from smart_grocery.retail.preview import build_purchase_preview
from smart_grocery.retail.scenarios import load_scenarios, scenario_balances
from smart_grocery.retail.snapshot import expanded_snapshot_provider
from smart_grocery.schemas.foodcom import IngredientBalance

ROOT=Path(__file__).resolve().parents[1]


class VerifiedSyntheticProvider:
    def __init__(self, now):self.now=now
    def search_products(self,key):
        return [RetailOffer(retailer='synthetic_test',product_id='test',ingredient_id=key,
            title='Тестовые овсяные хлопья',package_quantity=100,package_unit='g',price=50,currency='RUB',
            retrieved_at=self.now,availability='in_stock',allergens_status='confirmed',allergens=[],
            package_source='synthetic',price_source='synthetic',availability_scope='delivery_context')]


def need():
    return IngredientBalance(ingredient_id='rolled_oats',unit='ml',required_quantity=Decimal('473.176473'),inventory_quantity=0)


def test_reference_is_optional_and_never_becomes_confirmed_cost_even_with_verified_synthetic_offer():
    now=datetime.now(timezone.utc)
    p=VerifiedSyntheticProvider(now)
    strict=build_purchase_preview([need()],p,now=now,recipe_id='ml_baked_berry_oatmeal')
    assert strict.catalogue_total is None
    result=build_purchase_preview([need()],p,now=now,recipe_id='ml_baked_berry_oatmeal',use_references=True)
    line=result.lines[0]
    assert line.retail_missing_quantity==178 and line.catalogue_quote.quote.package_count==2
    assert line.measurement is None and line.reference_equivalent.reference.mass_g==89
    assert result.catalogue_total==100 and result.confirmed_total is None
    assert 'reference_mass_estimate' in line.catalogue_quote.blockers and result.uses_reference_equivalents
    row=next(csv.DictReader(io.StringIO(preview_csv(result).decode('utf-8-sig')),delimiter=';'))
    assert row['Способ расчета массы']=='Справочная оценка'
    assert row['Справочник массы'].startswith('https://www.kingarthurbaking.com/')
    assert row['Дата измерения UTC']=='' and row['Подтвержденная стоимость']==''


def test_real_measurement_has_priority_over_reference():
    now=datetime.now(timezone.utc)
    m=KitchenMeasurement(recipe_id='ml_baked_berry_oatmeal',ingredient_id='rolled_oats',source_quantity='473.176473',
        source_unit='ml',target_quantity=190,target_unit='g',evidence='Измерение в изолированном синтетическом тесте',
        purchase_form_confirmed=True,measured_at=now-timedelta(seconds=1))
    r=build_purchase_preview([need()],VerifiedSyntheticProvider(now),now=now,recipe_id=m.recipe_id,
                             use_references=True,measurements=[m])
    assert r.lines[0].retail_missing_quantity==190
    assert r.lines[0].measurement==m and r.lines[0].reference_equivalent is None
    assert r.confirmed_total==100 and not r.uses_reference_equivalents


@pytest.mark.parametrize('rid,iid,unit',[
    ('ml_baked_berry_oatmeal','egg','pcs'),
    ('ml_baked_berry_oatmeal','butter','ml'),  # source measures melted butter
    ('ml_zucchini_pizza_boats','parmesan','ml'),  # grated form not explicit
    ('ml_zucchini_pizza_boats','zucchini','pcs'),
    ('ml_one_pan_spaghetti','onion','pcs'),
    ('ml_skillet_mac_and_cheese','dry_macaroni','ml'),
    ('ml_tofu_scramble','onion','ml'),  # no purchased/edible yield is guessed
    ('unknown_recipe','rolled_oats','ml'),
])
def test_unsupported_states_and_counts_stay_unknown(rid,iid,unit):
    assert reference_for_recipe(rid,iid,unit) is None


@pytest.mark.parametrize('rid,total',[
    ('ml_baked_berry_oatmeal','1180.00'),('ml_one_pan_spaghetti','915.00'),
    ('ml_chicken_creole','373.00'),('ml_pasta_caprese','228.00'),
    ('ml_skillet_mac_and_cheese','572.00'),('ml_tofu_scramble','245.00'),
])
def test_primary_examples_quote_every_missing_line_with_explicit_synthetic_inventory(rid,total):
    case=next(c for c in load_scenarios() if c['recipe_id']==rid)
    p=expanded_snapshot_provider()
    result=build_purchase_preview(scenario_balances(case),p,recipe_id=rid,use_references=True)
    p.close()
    assert result.catalogue_total==Decimal(total) and result.confirmed_total is None
    assert {l.ingredient_id for l in result.lines if l.missing_quantity>0}==set(case['expected_purchase_ids'])
    assert all(l.catalogue_quote for l in result.lines if l.missing_quantity>0)
    assert all(i['source']=='synthetic_demo_fixture' for i in case['inventory'])


def test_acceptance_report_is_offline_and_does_not_certify_physical_cooking_or_allergens(monkeypatch):
    monkeypatch.setattr(httpx.Client,'send',lambda *a,**kw:pytest.fail('Acceptance used network'))
    report=build_acceptance_report()
    assert report['software_acceptance_passed'] and report['network_requests']==0
    assert len(report['primary_scenarios'])==6 and len(report['empty_pantry'])==8
    assert report['physical_cooking']=='not_performed'
    assert all(x['confirmed_total'] is None for x in report['empty_pantry'])
    assert sum(x['priced_with_references'] for x in report['empty_pantry']) > sum(x['priced_without_references'] for x in report['empty_pantry'])


def test_ui_demo_load_and_clear_use_same_calculator_without_hiding_unknowns(monkeypatch):
    monkeypatch.setenv('MOCK_LLM','true')
    monkeypatch.setattr(httpx.Client,'send',lambda *a,**kw:pytest.fail('Offline UI used network'))
    app=AppTest.from_file(ROOT/'app.py',default_timeout=30).run()
    app.radio(key='section').set_value('Товары магазинов').run()
    app.selectbox(key='retail_recipe').set_value('ml_one_pan_spaghetti').run()
    app.button(key='retail_load_example').click().run()
    assert not app.exception
    result=app.session_state['recipe_purchase_cache']['preview']
    assert result.catalogue_total==915 and result.confirmed_total is None
    assert any('учебного примера' in x.value for x in app.caption)
    details = next(table.value for table in app.dataframe if 'Дата предложения UTC' in table.value.columns)
    quoted = details[details['Товар'] != '—']
    assert len(quoted) == 4 and set(quoted['Источник']) == {'Снимок'}
    assert (quoted['Дата предложения UTC'] != '—').all()
    app.checkbox(key='retail_recipe_references').uncheck().run()
    assert app.session_state['recipe_purchase_cache']['preview'].catalogue_total is None
    app.button(key='retail_clear_stock').click().run()
    assert not app.exception
    assert app.session_state['recipe_purchase_cache']['preview'].catalogue_total is None
    app.text_input(key='retail_recipe_allergies').set_value('peanut').run()
    assert any('остановлен' in x.value for x in app.warning)


def test_ui_displays_missing_prices_when_no_purchase_lines_are_priced(monkeypatch):
    monkeypatch.setattr(httpx.Client, 'send', lambda *args, **kwargs: pytest.fail('Offline demo used network'))
    app = AppTest.from_file(ROOT / 'app.py', default_timeout=30).run()
    app.radio(key='section').set_value('Товары магазинов').run()
    app.selectbox(key='retail_recipe').set_value('ml_zucchini_pizza_boats').run()
    app.checkbox(key='retail_recipe_references').uncheck().run()

    preview = app.session_state['recipe_purchase_cache']['preview']
    assert not app.exception
    assert any(line.missing_quantity > 0 for line in preview.lines)
    assert preview.catalogue_total is None and preview.confirmed_total is None
    assert any('Каталожная сумма известных строк: нет данных' in item.value for item in app.markdown)
    details = next(table.value for table in app.dataframe if 'Дата предложения UTC' in table.value.columns)
    assert (details[['Товар', 'Цена упаковки', 'Источник']] == '—').all().all()
    assert (details['Ссылка'] == '').all()
    assert 'Нельзя перевести единицы без подтвержденных данных' in set(details['Проверка'])
