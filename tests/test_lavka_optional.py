"""Synthetic contracts only. No account, cookies, network or external MCP needed."""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

from smart_grocery.retail.lavka import LavkaProvider, normalize_lavka_product
from smart_grocery.retail.requirements import ProductRequirements
from smart_grocery.retail.lavka_mcp import LavkaMCPClient, validate_call, RUNNER
from smart_grocery.retail.preview import build_purchase_preview
from smart_grocery.retail.export import preview_csv
from smart_grocery.schemas.foodcom import IngredientBalance
from smart_grocery.tools.grocery_provider import ProviderUnavailable

NOW = datetime(2026, 12, 15, tzinfo=timezone.utc)


def product(**changes):
    row = dict(id='synthetic-rice', title='Рис белый', slug='synthetic-rice-955-ml',
               quantity_label='500 г', price=84, old_price=169, in_stock=True)
    return dict(row, **changes)


@pytest.mark.parametrize('label,quantity,unit', [('500 г',500,'g'),('0,5 кг',500,'g'),('930 мл',930,'ml'),('1 л',1000,'ml'),('10 шт.',10,'pcs')])
def test_explicit_package_only(label, quantity, unit):
    offer, issue = normalize_lavka_product(product(quantity_label=label), 'rice', NOW)
    assert issue is None and offer.package_quantity == quantity and offer.package_unit == unit
    assert offer.price == 169 and offer.availability == 'unknown'
    assert offer.ingredients is None and offer.allergens_status == 'unknown'


@pytest.mark.parametrize('label', ['',None,'за 1 кг','2 x 500 г','от 300 г','500','500 г / кг',{'value':500}])
def test_unknown_pack_never_inferred_from_slug(label):
    offer, issue = normalize_lavka_product(product(quantity_label=label), 'rice', NOW)
    assert offer is None and issue


@pytest.mark.parametrize('price', [True, -1, 'NaN', 'Infinity'])
def test_bad_price_cannot_quote(price):
    assert normalize_lavka_product(product(price=price), 'rice', NOW)[0] is None


def test_stock_and_composition_never_invented():
    for value in (True, None, 10):
        row = product(in_stock=value, description='Состав: рис', composition='рис')
        offer, _ = normalize_lavka_product(row, 'rice', NOW)
        assert offer.availability == 'unknown' and offer.ingredients is None
    assert normalize_lavka_product(product(in_stock=False), 'rice', NOW)[0].availability == 'out_of_stock'


def test_recipe_properties_and_identity_are_checked():
    offer, issue = normalize_lavka_product(product(title='Молоко 3,2%',quantity_label='1 л'), 'milk', NOW,
        requirements=ProductRequirements(milk_fat_percent=1))
    assert offer is None and issue.code == 'match_rejected'
    assert normalize_lavka_product(product(title='Гель для душа с оливковым маслом'), 'olive_oil', NOW)[0] is None


class Client:
    def __init__(self, items=None, detail=None, status=None):
        self.items = [product()] if items is None else items
        self.detail = detail
        self.status = status or {'session_configured':True,'location_set':True,'authentication_verified':False}
        self.calls = []
    def call_tool(self,name,args):
        self.calls.append((name,args))
        if name == 'lavka_status': return self.status
        if name == 'search_products': return {'ok':True,'products':self.items}
        if name == 'get_product': return {'ok':True,'product':self.detail or next(x for x in self.items if x['id']==args['product'])}
        pytest.fail('Non-read-only tool called')
    def close(self):pass


def test_full_quote_does_not_confirm_purchase_and_export_identifies_store():
    client=Client();provider=LavkaProvider(client,clock=lambda:NOW)
    balances=[IngredientBalance(ingredient_id='dry_rice',unit='g',required_quantity=600,inventory_quantity=0)]
    result=build_purchase_preview(balances,provider,now=NOW,allergies=('milk',),mode='live')
    assert result.catalogue_total==338 and result.confirmed_total is None
    offer=result.lines[0].catalogue_quote
    assert offer.offer.retailer=='lavka' and offer.quote.package_count==2
    assert 'allergens_unknown' in offer.blockers and 'availability_unknown' in offer.blockers
    assert 'lavka' in preview_csv(result).decode('utf-8-sig')
    assert [x[0] for x in client.calls]==['lavka_status','search_products','get_product']
    provider.search_products('rice');assert len(client.calls)==3


def test_missing_status_context_stops_before_search():
    client=Client(status={'session_configured':True,'location_set':False})
    with pytest.raises(ProviderUnavailable): LavkaProvider(client).search_products('rice')
    assert len(client.calls)==1


def test_package_conflict_and_wrong_detail_id_are_not_used():
    provider=LavkaProvider(Client(detail=product(quantity_label='600 г')))
    assert provider.search_products('rice')==[]
    assert provider.issues[0].code=='conflicting_package_size'
    with pytest.raises(ProviderUnavailable):
        LavkaProvider(Client(detail=product(id='other'))).search_products('rice')


def test_failure_and_budget_stop_before_more_tools():
    client=Client();provider=LavkaProvider(client,max_requests=2)
    with pytest.raises(ProviderUnavailable): provider.search_products('rice')
    assert len(client.calls)==2
    class Failure(Client):
        def call_tool(self,name,args):return {'ok':False,'error':'private response never exposed'}
    with pytest.raises(ProviderUnavailable): LavkaProvider(Failure()).search_products('rice')


def test_new_requirements_do_not_reuse_accepted_products():
    provider=LavkaProvider(Client(items=[product(title='Томаты черри',quantity_label='500 г')]),requirements={'tomato':{'tomato_variety':'any'}})
    assert provider.search_products('tomato')
    provider.requirements={'tomato':{'tomato_variety':'regular'}}
    assert provider.search_products('tomato')==[]
    assert not provider._offers


@pytest.mark.parametrize('name', ['confirm_order','add_to_cart','order_history','set_location','list_addresses','checkout_preview'])
def test_non_read_tools_never_spawn(name,monkeypatch):
    monkeypatch.setattr(subprocess,'run',lambda *a,**k:pytest.fail('Process started'))
    with pytest.raises(ValueError): LavkaMCPClient().call_tool(name,{})


def test_disabled_connection_does_not_read_session_or_start_process(monkeypatch):
    monkeypatch.setattr(subprocess,'run',lambda *a,**k:pytest.fail('Process started'))
    client=LavkaMCPClient(enabled=False,config_dir='/never/read')
    assert client.configuration_status()=='disabled'
    with pytest.raises(ProviderUnavailable):client.call_tool('search_products',{'query':'рис'})


def configured(tmp_path):
    (tmp_path/'config.json').write_text('{}')
    return LavkaMCPClient(enabled=True,python=sys.executable,config_dir=str(tmp_path))


def test_bridge_filters_environment_and_detects_changed_address(tmp_path,monkeypatch):
    client=configured(tmp_path);responses=iter(['a'*64,'b'*64])
    monkeypatch.setenv('LLM_API_KEY','synthetic-never-forward')
    monkeypatch.setenv('YANDEX_LAVKA_MCP_CONFIG_JSON','synthetic-never-inherit')
    def invoke(command,**kwargs):
        assert command==[sys.executable,str(RUNNER)]
        assert 'LLM_API_KEY' not in kwargs['env'] and 'YANDEX_LAVKA_MCP_CONFIG_JSON' not in kwargs['env']
        assert kwargs['env']['YANDEX_LAVKA_MCP_CONFIG_DIR']==str(tmp_path)
        return SimpleNamespace(returncode=0,stdout=json.dumps({'ok':True,'context_id':next(responses),'data':{'ok':True,'products':[]}}))
    monkeypatch.setattr(subprocess,'run',invoke)
    client.call_tool('search_products',{'query':'рис'})
    with pytest.raises(ProviderUnavailable,match='context_changed'):client.call_tool('search_products',{'query':'молоко'})


def test_tool_failure_is_not_a_success_even_with_no_protocol_error(tmp_path,monkeypatch):
    client=configured(tmp_path)
    monkeypatch.setattr(subprocess,'run',lambda *a,**k:SimpleNamespace(returncode=0,stdout=json.dumps({'ok':False,'error':'Session_id=synthetic-secret'})))
    with pytest.raises(ProviderUnavailable) as error:client.call_tool('search_products',{'query':'рис'})
    assert 'secret' not in str(error.value)


def test_ui_switch_does_not_reuse_vkusvill_quote_when_lavka_disabled(monkeypatch):
    monkeypatch.setenv('LAVKA_EXPERIMENTAL_ENABLED','false')
    app=AppTest.from_string("""
from smart_grocery.retail.preview_ui import render_purchase_preview
from smart_grocery.schemas.foodcom import IngredientBalance
render_purchase_preview([IngredientBalance(ingredient_id='rice',unit='g',required_quantity=600,inventory_quantity=0)],key='storetest')
""").run(timeout=20)
    assert not app.exception and 'storetest_cache' in app.session_state
    app.selectbox(key='storetest_store').set_value('Яндекс Лавка').run()
    assert not app.exception and 'storetest_cache' not in app.session_state
    assert any('пока не настроена' in item.value for item in app.info)
    app.selectbox(key='storetest_store').set_value('ВкусВилл').run()
    assert not app.exception and 'storetest_cache' in app.session_state


@pytest.mark.parametrize('product_id',[None,True,False,1.5,''])
def test_missing_or_boolean_id_never_becomes_a_real_sku(product_id):
    assert normalize_lavka_product(product(id=product_id),'rice',NOW)[0] is None
    client=Client(items=[product(id=product_id)])
    assert LavkaProvider(client).search_products('rice')==[]
    assert all(name!='get_product' for name,_ in client.calls)


def test_standalone_runner_rejects_order_before_loading_sdk():
    result=subprocess.run([sys.executable,str(RUNNER)],input=json.dumps({'name':'confirm_order','arguments':{}}),text=True,capture_output=True,timeout=5)
    assert result.returncode==0
    assert json.loads(result.stdout)=={'ok':False,'error':'bridge_unavailable'}


def test_ui_only_sends_lavka_search_after_explicit_refresh(monkeypatch):
    import smart_grocery.retail.preview_ui as ui
    client=Client()
    client.configuration_status=lambda:'configured_not_verified'
    client.revision=lambda:'synthetic-config'
    monkeypatch.setattr(ui,'LavkaMCPClient',lambda:client)
    app=AppTest.from_string("""
from smart_grocery.retail.preview_ui import render_purchase_preview
from smart_grocery.schemas.foodcom import IngredientBalance
render_purchase_preview([IngredientBalance(ingredient_id='rice',unit='g',required_quantity=600,inventory_quantity=0)],key='lavka_live_contract')
""").run(timeout=20)
    app.selectbox(key='lavka_live_contract_store').set_value('Яндекс Лавка').run()
    assert not app.exception and not client.calls
    app.button(key='lavka_live_contract_refresh').click().run()
    assert not app.exception
    preview=app.session_state['lavka_live_contract_cache']['preview']
    assert preview.catalogue_total==338 and preview.confirmed_total is None
    assert preview.lines[0].catalogue_quote.offer.retailer=='lavka'
