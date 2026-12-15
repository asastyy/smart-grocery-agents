from ui_helpers import navigate
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import csv
import io
import json

import httpx
import pytest
from streamlit.testing.v1 import AppTest
from pathlib import Path

from smart_grocery.retail.demo_data import demo_recipes, ingredient_matrix
from smart_grocery.retail.export import preview_csv, preview_rows
from smart_grocery.retail.matching import match_product, resolve_ingredient
from smart_grocery.retail.mcp import MCPClient
from smart_grocery.retail.models import RetailOffer
from smart_grocery.retail.preview import ResilientProvider, build_purchase_preview
from smart_grocery.schemas.foodcom import IngredientBalance
from smart_grocery.tools.grocery_provider import ProviderUnavailable

NOW = datetime(2026,12,4,12,tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[1]


def need(iid='milk', unit='ml', required=600, inventory=0, compatible=True):
    return IngredientBalance(ingredient_id=iid, unit=unit, required_quantity=required,
                             inventory_quantity=inventory, unit_compatible=compatible)


def offer(**changes):
    return RetailOffer(**{'retailer':'synthetic_test','product_id':'1','ingredient_id':'milk','title':'Тестовое молоко',
          'package_quantity':400,'package_unit':'ml','price':120,'currency':'RUB','availability':'unknown',
          'retrieved_at':NOW,'allergens_status':'unknown','allergens':None,'package_source':'test_fixture',
          'price_source':'synthetic_test','availability_scope':'unknown',**changes})


class Provider:
    def __init__(self, offers=(), failure=False):self.offers=list(offers);self.calls=[];self.failure=failure
    def search_products(self, key):
        self.calls.append(key)
        if self.failure:raise ProviderUnavailable('provider-private-message')
        return self.offers
    def close(self):pass


@pytest.mark.parametrize('iid,title,status',[
 ('ground_beef','Фарш говяжий, 400 г','accepted'),
 ('ground_beef','Фарш говяжий со свининой, 400 г','rejected'),
 ('dry_spaghetti','Спагетти из твердых сортов пшеницы, 450 г','accepted'),
 ('dry_spaghetti','Спагетти готовые с соусом','rejected'),
 ('dry_spaghetti','Спагетти цельнозерновые','rejected'),
 ('parmesan','Сыр Пармезан, 200 г','accepted'),
 ('cheddar','Соус с сыром чеддер','rejected'),
 ('butter','Масло сливочное 82,5%, 180 г','accepted'),
 ('butter','Спред сливочный','rejected'),
 ('firm_tofu','Тофу твердый, 250 г','accepted'),
 ('firm_tofu','Тофу, 250 г','review'),
 ('firm_tofu','Тофу мягкий, 250 г','rejected'),
 ('milk','Молоко шоколадное 1 л','rejected'),
 ('tomato','Томаты вяленые','rejected'),
])
def test_reviewed_identities_reject_different_foods(iid,title,status):
    assert match_product(iid,title).status == status


def test_eight_recipes_preserve_source_units_and_prepared_state():
    assert len(demo_recipes()) == 8
    matrix=ingredient_matrix()
    assert {row['recipe_id'] for row in matrix} == {r.recipe_id for r in demo_recipes()}
    assert next(row for row in matrix if row['ingredient_id']=='tomato')['status'] == 'unit_conversion_unverified'
    assert any(row['ingredient_id']=='firm_tofu' and row['status']=='same_dimension' for row in matrix)
    assert resolve_ingredient('dry_rice') == 'rice'
    for value in ('cooked_brown_rice','cooked_chicken','chicken_breast_half','canned_diced_tomato'):
        with pytest.raises(ValueError):resolve_ingredient(value)


def test_unknown_stock_quote_is_not_a_confirmed_basket():
    p=Provider([offer()])
    result=build_purchase_preview([need()],p,allergies=('milk',),now=NOW)
    line=result.lines[0]
    assert line.catalogue_quote.quote.package_count == 2
    assert line.catalogue_quote.quote.surplus_quantity == 200
    assert result.catalogue_total == 240 and result.confirmed_total is None
    assert {'availability_unknown','allergens_unknown'} <= set(line.catalogue_quote.blockers)
    assert result.confirmed_subtotal == 0
    assert 'package_source' in result.model_dump()['lines'][0]['offers'][0]['offer']


def test_only_verified_fresh_compatible_offer_contributes_to_confirmed_total():
    unsafe=offer(product_id='1',price=50)
    safe=offer(product_id='2',title='Проверенный тестовый товар',price=120,availability='in_stock',allergens_status='confirmed',allergens=[])
    result=build_purchase_preview([need()],Provider([unsafe,safe]),allergies=('peanut',),now=NOW)
    assert result.catalogue_total == 100 and result.confirmed_total == 240
    row=preview_rows(result)[0]
    assert row['Подтвержденная стоимость']=='240.00'
    assert row['Товар с подтвержденными условиями']==safe.title


def test_stale_offer_timestamp_never_changes_and_future_offer_stays_blocked():
    for timestamp in (NOW-timedelta(days=8),NOW+timedelta(hours=1)):
        original=offer(retrieved_at=timestamp,availability='in_stock',allergens_status='confirmed',allergens=[])
        r=build_purchase_preview([need()],Provider([original]),now=NOW)
        assert r.lines[0].offers[0].offer.retrieved_at == timestamp
        assert 'stale_or_future_offer' in r.lines[0].offers[0].blockers
        assert r.confirmed_total is None


def test_missing_price_and_different_units_never_become_zero_price():
    result=build_purchase_preview([need()],Provider([offer(price=None)]),now=NOW)
    assert result.catalogue_total is None and result.catalogue_subtotal==0
    assert result.lines[0].offers[0].quote is None
    assert preview_rows(result)[0]['Цена упаковки'] is None
    p=Provider([offer()])
    result=build_purchase_preview([need('butter','ml'),need('cooked_chicken','g'),need('dry_rice','ml')],p,now=NOW)
    assert p.calls==[] and result.confirmed_total is None
    assert all(line.issues for line in result.lines)


def test_inventory_excess_and_fully_covered_needs_do_not_query_store():
    p=Provider()
    r=build_purchase_preview([need(inventory=1000)],p,now=NOW)
    assert not p.calls and r.catalogue_total==r.confirmed_total==0
    assert r.lines[0].missing_quantity==0
    p=Provider([offer()])
    r=build_purchase_preview([need(inventory=200)],p,now=NOW)
    assert r.lines[0].catalogue_quote.quote.package_count==1


def test_error_fallback_opens_circuit_and_preserves_old_source_dates():
    live=Provider(failure=True);snapshot=Provider([offer(retrieved_at=NOW-timedelta(days=9))])
    p=ResilientProvider(live,snapshot)
    r=build_purchase_preview([need(),need('egg','pcs')],p,mode='mixed',now=NOW)
    assert live.calls==['milk'] and snapshot.calls==['milk','egg']
    assert r.lines[0].mode=='snapshot' and 'provider_unavailable' in r.lines[0].issues
    assert r.lines[0].offers[0].offer.retrieved_at==NOW-timedelta(days=9)
    assert 'provider-private-message' not in r.model_dump_json()


def test_csv_preserves_unknowns_decimals_dates_and_disarms_formula_titles():
    result=build_purchase_preview([need()],Provider([offer(title='=HYPERLINK("x")')]),now=NOW)
    rows=list(csv.DictReader(io.StringIO(preview_csv(result).decode('utf-8-sig')),delimiter=';'))
    assert rows[0]['Товар'].startswith("'=")
    assert rows[0]['Подтвержденная стоимость']==''
    assert rows[0]['Докупить']=='600' and rows[0]['Упаковок']=='2'
    assert rows[0]['Дата предложения UTC']==NOW.isoformat()
    assert 'Наличие' in rows[0]['Проверка']


def test_wrong_ingredient_currency_and_units_are_discarded():
    offers=[offer(ingredient_id='rice'),offer(currency='USD'),offer(package_unit='g')]
    result=build_purchase_preview([need()],Provider(offers),now=NOW)
    assert not result.lines[0].offers and result.catalogue_total is None


def test_protocol_version_header_is_sent_after_handshake():
    methods=[]
    def respond(request):
        body=json.loads(request.content);methods.append(body['method'])
        if body['method']=='initialize':return httpx.Response(200,json={'id':body['id'],'result':{'protocolVersion':'2025-06-18'}})
        assert request.headers['MCP-Protocol-Version']=='2025-06-18'
        if body['method']=='notifications/initialized':return httpx.Response(202)
        return httpx.Response(200,json={'id':body['id'],'result':{'structuredContent':{'items':[]}}})
    c=MCPClient(transport=httpx.MockTransport(respond))
    assert c.call_tool('vkusvill_products_search',{'q':'рис'})=={'items':[]}
    assert c.request_count==3 and len(methods)==3
    c.close()


def test_recipe_ui_stock_updates_and_allergy_stop_do_not_use_network(monkeypatch):
    monkeypatch.setenv('MOCK_LLM','true')
    monkeypatch.setattr(httpx.Client,'send',lambda *a,**k:pytest.fail('Offline view used network'))
    app=AppTest.from_file(ROOT/'app.py',default_timeout=30).run()
    navigate(app, 'Товары магазинов')
    assert not app.exception
    app.selectbox(key='retail_recipe').set_value('ml_baked_berry_oatmeal').run()
    key='stock_ml_baked_berry_oatmeal_milk_ml'
    app.number_input(key=key).set_value(1000).run()
    preview=app.session_state['recipe_purchase_cache']['preview']
    assert next(x for x in preview.lines if x.ingredient_id=='milk').missing_quantity==0
    app.text_input(key='retail_recipe_allergies').set_value('peanut').run()
    assert not app.exception
    assert any('остановлен' in x.value for x in app.warning)


def test_latest_snapshot_replays_new_searches_and_preserves_old_rice_date():
    from smart_grocery.retail.snapshot import sprint_snapshot_provider
    p=sprint_snapshot_provider()
    fresh=p.search_products('dry_spaghetti')
    assert fresh and all(x.retrieved_at.date().isoformat()=='2026-12-04' for x in fresh)
    rice=p.search_products('rice')
    assert rice and all(x.retrieved_at.date().isoformat()=='2026-11-25' for x in rice)
    assert all(x.availability=='unknown' and x.allergens_status=='unknown' for x in fresh+rice)
    p.close()


def test_incompatible_inventory_cannot_be_confirmed_even_with_zero_missing():
    p=Provider()
    r=build_purchase_preview([need(inventory=1000,compatible=False)],p,now=NOW)
    assert not p.calls and r.confirmed_total is None
    assert r.lines[0].issues==['inventory_unit_mismatch']
    assert 'Единицы' in preview_rows(r)[0]['Проверка']


def test_duplicate_balances_cannot_double_count_stock_or_whole_packages():
    with pytest.raises(ValueError,match='Aggregate'):
        build_purchase_preview([need(),need()],Provider(),now=NOW)


def test_preview_json_round_trip_keeps_original_provenance_and_unknowns():
    from smart_grocery.retail.preview import PurchasePreview
    r=build_purchase_preview([need()],Provider([offer()]),now=NOW)
    parsed=PurchasePreview.model_validate_json(r.model_dump_json())
    assert parsed==r
    assert parsed.lines[0].offers[0].offer.price_source=='synthetic_test'
    assert parsed.confirmed_total is None
