from ui_helpers import navigate
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError
from streamlit.testing.v1 import AppTest
from pathlib import Path

from smart_grocery.retail.measurements import KitchenMeasurement
from smart_grocery.retail.matching import match_product
from smart_grocery.retail.models import RetailOffer
from smart_grocery.retail.normalization import normalize_product
from smart_grocery.retail.preview import build_purchase_preview
from smart_grocery.retail.export import preview_rows
from smart_grocery.retail.vkusvill import VkusVillProvider
from smart_grocery.schemas.foodcom import IngredientBalance
from smart_grocery.tools.grocery_provider import ProviderUnavailable

NOW = datetime(2026, 12, 4, 10, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[1]


def measurement(**kw):
    return KitchenMeasurement(**dict(recipe_id='recipe_a', ingredient_id='butter',
        source_quantity=100, source_unit='ml', target_quantity=90, target_unit='g',
        evidence='Взвешено 100 мл растопленного масла', measured_at=NOW-timedelta(minutes=5), purchase_form_confirmed=True, **kw))


def raw():
    return {'id':123,'name':'Масло сливочное, 180 г','unit':'шт','weight':{'value':0.18,'unit':'кг'},
            'price':{'current':200,'currency':'RUB'},'properties':[], 'url':'https://vkusvill.ru/goods/123/'}


class Provider:
    def search_products(self, key):
        offer, err = normalize_product(raw(), 'butter', NOW)
        assert err is None
        return [offer]


def test_scoped_measurement_converts_deficit_and_retains_original_units_in_export():
    balance=IngredientBalance(ingredient_id='butter', required_quantity=250, inventory_quantity=50, unit='ml')
    m=measurement()
    result=build_purchase_preview([balance], Provider(), now=NOW, recipe_id='recipe_a', measurements=[m])
    line=result.lines[0]
    assert line.required_quantity==250 and line.inventory_quantity==50 and line.unit=='ml'
    assert line.retail_missing_quantity==180 and line.retail_unit=='g'
    assert line.catalogue_quote.quote.package_count==1
    assert result.catalogue_total==200 and result.confirmed_total is None
    row=preview_rows(result)[0]
    assert row['Единица']=='мл' and row['Единица магазина']=='г' and row['Единица излишка']=='г'
    assert row['Измерено: масса, г']=='90' and row['Блюдо измерения']=='recipe_a'
    assert result.model_dump()['lines'][0]['measurement']['evidence']==m.evidence
    without=build_purchase_preview([balance], Provider(), now=NOW)
    assert without.catalogue_total is None and without.lines[0].issues==['unit_conversion_unverified']


def test_measurements_cannot_cross_recipe_boundary_or_be_duplicated():
    with pytest.raises(ValueError, match='different recipe'):
        build_purchase_preview([], Provider(), recipe_id='recipe_b', measurements=[measurement()])
    with pytest.raises(ValueError, match='Duplicate'):
        build_purchase_preview([], Provider(), recipe_id='recipe_a', measurements=[measurement(),measurement()])


@pytest.mark.parametrize('field,value',[('source_quantity',0),('target_quantity',-1),('target_quantity','NaN'),
    ('target_unit','ml'),('source_unit','g'),('evidence',''),('purchase_form_confirmed',False),('measured_at',datetime.now(timezone.utc)+timedelta(days=1))])
def test_measurement_rejects_guessed_invalid_or_future_data(field,value):
    data=measurement().model_dump(); data[field]=value
    with pytest.raises(ValidationError):KitchenMeasurement(**data)


@pytest.mark.parametrize('iid,title,status',[
    ('salt','Конфеты с морской солью','rejected'),
    ('salt','Соль поваренная пищевая, 500 г','accepted'),
    ('all_purpose_flour','Мука пшеничная высшего сорта','accepted'),
    ('all_purpose_flour','Мука пшеничная цельнозерновая','rejected'),
    ('rolled_oats','Хлопья овсяные длительной варки','accepted'),
    ('rolled_oats','Хлопья овсяные быстрого приготовления','rejected'),
    ('dry_whole_wheat_spaghetti','Спагетти цельнозерновые','accepted'),
    ('dry_spaghetti','Спагетти цельнозерновые','rejected'),
    ('garlic','Чеснок сушеный молотый','rejected'),
    ('green_bell_pepper','Перец сладкий красный','rejected'),
    ('cheddar','Чипсы нутовые Сыр Чеддер','rejected'),
    ('cheddar','Клаб-сэндвич с ветчиной и сыром Чеддер','rejected'),
    ('dry_spaghetti','Спагетти отварные, зам','rejected'),
    ('dry_spaghetti','Спагетти Том ям с морепродуктами','rejected'),
    ('dry_spaghetti','Спагетти из нута без глютена','rejected'),
    ('vegetable_oil','Масло подсолнечное нераф-е, 1 л','rejected'),
    ('zucchini','Семена Кабачок Бетси 5 шт','rejected'),
    ('raspberry','Малина протертая с сахаром','rejected'),
    ('rolled_oats','Хлопья овсяные хрустящие с медом без глютена','rejected'),
    ('butter','Масло сливочное с черным трюфелем 82,5%','rejected'),
])
def test_expanded_identities_do_not_mix_food_forms(iid,title,status):
    assert match_product(iid,title).status==status


def test_all_manufacturer_compositions_and_trace_text_are_retained_without_safety_claim():
    r=raw();r['properties']=[{'name':'Состав по производителям','value':'Завод А: сливки<br>соль'},
        {'name':'Состав по производителям','value':'Завод Б: сливки'},
        {'name':'Аллергены по производителям','value':'Возможны следы арахиса'}]
    result,err=normalize_product(r,'butter',NOW)
    assert err is None and 'Завод А' in result.ingredients and 'Завод Б' in result.ingredients
    assert '<br>' not in result.ingredients and 'арахиса' in result.allergen_declaration
    assert result.allergens_status=='unknown' and result.allergens is None


class Client:
    def __init__(self, details=None, failure=False, personalized=False):
        self.calls=[];self.details=details;self.failure=failure;self.personalized=personalized
    def call_tool(self, name, args):
        self.calls.append((name,args))
        if name=='vkusvill_products_search':
            return {'meta':{'personalized':self.personalized},'items':[dict(raw(),available_quantity=5)]}
        if self.failure:raise ProviderUnavailable('private_message')
        return self.details or raw()
    def close(self):pass


def test_detail_enrichment_propagates_composition_but_auth_alone_does_not_prove_address_stock():
    d=raw();d['properties']=[{'name':'Состав','value':'Сливки пастеризованные'}]
    c=Client(details=d,personalized=True)
    p=VkusVillProvider(c,clock=lambda:NOW,enrich_details=True,search_limit=10)
    result=p.search_products('butter')
    assert result[0].ingredients=='Сливки пастеризованные'
    assert result[0].availability=='unknown' and result[0].availability_scope=='unknown'
    assert [x[0] for x in c.calls]==['vkusvill_products_search','vkusvill_product_details']
    assert c.calls[0][1]['limit']==10


def test_conflicting_details_exclude_offer_and_detail_outage_retains_search_only():
    c=Client(details=dict(raw(),weight={'value':0.2,'unit':'кг'}))
    p=VkusVillProvider(c,clock=lambda:NOW,enrich_details=True)
    assert p.search_products('butter')==[]
    p=VkusVillProvider(Client(failure=True),clock=lambda:NOW,enrich_details=True)
    assert p.search_products('butter') and p.issues[-1].code=='product_details_unavailable'


def test_recipe_ui_measurement_requires_weight_description_and_confirmation(monkeypatch):
    monkeypatch.setenv('MOCK_LLM','true')
    app=AppTest.from_file(ROOT/'app.py',default_timeout=30).run()
    navigate(app, 'Товары магазинов')
    prefix='measure_ml_baked_berry_oatmeal_butter_ml'
    app.number_input(key=prefix+'_grams').set_value(18).run()
    preview=app.session_state['recipe_purchase_cache']['preview']
    assert next(x for x in preview.lines if x.ingredient_id=='butter').measurement is None
    app.text_input(key=prefix+'_note').set_value('Взвешено растопленное масло').run()
    app.checkbox(key=prefix+'_checked').check().run()
    assert not app.exception
    preview=app.session_state['recipe_purchase_cache']['preview']
    assert next(x for x in preview.lines if x.ingredient_id=='butter').measurement.target_quantity==18
    app.text_input(key='retail_recipe_allergies').set_value('milk').run()
    assert any('остановлен' in x.value for x in app.warning)


def test_saved_measurements_roundtrip_without_retimestamping_and_reject_recipe_drift():
    import json
    from smart_grocery.retail.measurements import load_measurements
    from smart_grocery.schemas.foodcom import Ingredient, Recipe
    r=Recipe(recipe_id='recipe_a', title='Recipe', servings=1, cook_minutes=1, tags=[],
             ingredients=[Ingredient(ingredient_id='butter', quantity=100, unit='ml')])
    m=measurement()
    data=json.dumps([m.model_dump(mode='json')]).encode()
    assert load_measurements(data,r)==[m]
    r.ingredients[0].quantity=Decimal(101)
    with pytest.raises(ValueError):load_measurements(data,r)
    with pytest.raises(ValueError):load_measurements(b'x'*65537,r)


def test_expanded_real_capture_contains_labels_without_claiming_address_availability():
    from smart_grocery.retail.snapshot import expanded_snapshot_provider
    p=expanded_snapshot_provider()
    offers=p.search_products('butter')+p.search_products('salt')
    assert offers and any(x.ingredients for x in offers)
    assert all(x.availability=='unknown' and x.allergens_status=='unknown' for x in offers)
    assert all('трюф' not in x.title.casefold() for x in offers)
    p.close()


def test_piece_produce_average_weight_is_not_a_fixed_gram_package():
    r=raw();r.update(name='Банан, шт',weight={'value':0.15,'unit':'кг'})
    result,err=normalize_product(r,'banana',NOW)
    assert result is None and err.code=='produce_package_weight_unverified'
    r.update(name='Кабачки, 2 шт',weight={'value':0.6,'unit':'кг'})
    result,err=normalize_product(r,'zucchini',NOW)
    assert result is None and err.code=='produce_package_weight_unverified'
    r['name']='Цукини, 600 г'
    result,err=normalize_product(r,'zucchini',NOW)
    assert err is None and result.package_quantity==600
