"""Synthetic requirements and full purchase flow checks, not new human labels."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import csv
import io
from pathlib import Path

import pytest
from pydantic import ValidationError
from streamlit.testing.v1 import AppTest

from smart_grocery.retail.matching import match_product
from smart_grocery.retail.requirements import ProductRequirements
from smart_grocery.retail.normalization import normalize_product
from smart_grocery.retail.vkusvill import VkusVillProvider
from smart_grocery.retail.preview import ResilientProvider, build_purchase_preview
from smart_grocery.retail.export import preview_csv
from smart_grocery.schemas.foodcom import IngredientBalance

NOW = datetime(2026, 12, 14, tzinfo=timezone.utc)


@pytest.mark.parametrize('iid,title,composition,requirements,status', [
    ('egg','Белок яичный',None,{},'rejected'),
    ('egg','Желток яичный',None,{},'rejected'),
    ('egg','Яйцо куриное С1',None,{},'accepted'),
    ('chicken_breast','Филе куриной грудки запеченное',None,{'seasoning':'allowed'},'rejected'),
    ('chicken_breast','Филе куриной грудки с чесноком',None,{},'review'),
    ('chicken_breast','Филе куриной грудки с чесноком',None,{'seasoning':'allowed'},'accepted'),
    ('chicken_breast','Филе куриной грудки с чесноком',None,{'seasoning':'plain'},'rejected'),
    ('chicken_breast','Филе куриной грудки','Завод: филе грудки цыпленка, чеснок;',{},'review'),
    ('chicken_breast','Филе куриной грудки','Завод: филе грудки цыпленка;',{},'accepted'),
    ('chicken_breast','Филе цыпленка кубиком',None,{},'review'),
    ('chicken_breast','Филе цыпленка кубиком','Завод А: филе грудки цыпленка; Завод Б: филе цыпленка;',{},'review'),
    ('chicken_breast','Филе цыпленка кубиком','Завод А: филе грудки цыпленка; Завод Б: филе куриной грудки;',{},'accepted'),
    ('chicken_breast','Филе бедра цыпленка',None,{},'rejected'),
    ('ground_beef','Фарш из говядины','Завод: говядина, свинина;',{},'rejected'),
    ('ground_beef','Фарш из говядины','ООО КУРИНЫЙ ЗАВОД: говядина;',{},'accepted'),
    ('tomato','Томаты черри',None,{},'review'),
    ('tomato','Томаты черри',None,{'tomato_variety':'any'},'accepted'),
    ('tomato','Томаты черри',None,{'tomato_variety':'regular'},'rejected'),
    ('tomato','Томаты черри',None,{'tomato_variety':'cherry'},'accepted'),
    ('tomato','Томаты розовые',None,{'tomato_variety':'cherry'},'review'),
    ('tomato','Томаты маринованные',None,{'tomato_variety':'any'},'rejected'),
    ('rice','Рис черный нешлифованный',None,{'rice_variety':'ask'},'review'),
    ('rice','Рис черный нешлифованный',None,{'rice_variety':'black'},'accepted'),
    ('rice','Рис черный нешлифованный',None,{'rice_variety':'white'},'rejected'),
    ('rice','Рис Басмати',None,{'rice_variety':'white'},'review'),
    ('rice','Рис с куриной бризолью','Завод: крупа рисовая отварная, филе куриной грудки;',{},'rejected'),
    ('milk','Молоко ультрапастеризованное 3,2%',None,{},'accepted'),
    ('milk','Молоко ультрапастеризованное 3,2%',None,{'milk_processing':'ask'},'review'),
    ('milk','Молоко ультрапастеризованное 3,2%',None,{'milk_processing':'pasteurized'},'rejected'),
    ('milk','Молоко ультрапастеризованное 3,2%',None,{'milk_processing':'uht','milk_fat_percent':'3.2'},'accepted'),
    ('milk','Молоко 6%',None,{'milk_fat_percent':'3.2'},'rejected'),
    ('milk','Молоко',None,{'milk_fat_percent':'3.2'},'review'),
    ('milk','Молоко 3,2%',None,{'milk_processing':'uht'},'review'),
    ('milk','Молоко козье 3,2%',None,{'milk_processing':'any'},'rejected'),
    ('olive_oil','Гель для душа с оливковым маслом',None,{},'rejected'),
    ('olive_oil','Оливки в оливковом масле',None,{},'rejected'),
])
def test_requirements_never_promote_an_incompatible_identity(iid,title,composition,requirements,status):
    result=match_product(iid,title,composition=composition,requirements=ProductRequirements(**requirements))
    assert result.status==status


def raw(title='Томаты черри, 250 г'):
    return {'id':999999,'name':title,'unit':'шт','weight':{'value':250,'unit':'г'},
            'price':{'current':100,'currency':'RUB'},'url':'https://example.com/product/999999','properties':[]}


class Client:
    def __init__(self,items):self.items=items;self.calls=0
    def call_tool(self,name,args):
        self.calls+=1
        assert name=='vkusvill_products_search'
        return {'items':self.items}
    def close(self):pass


def provider(requirements=None,items=None,clock=None):
    return VkusVillProvider(Client(items or [raw()]),requirements=requirements,clock=clock or (lambda:NOW))


def test_requirements_change_real_provider_candidates_and_do_not_confirm_safety():
    default=provider();assert default.search_products('tomato')==[]
    assert len(default.get_match_reviews('tomato'))==1
    allowed=provider({'tomato':{'tomato_variety':'any'}})
    balances=[IngredientBalance(ingredient_id='tomato',unit='g',required_quantity=100,inventory_quantity=0)]
    result=build_purchase_preview(balances,allowed,now=NOW)
    assert result.catalogue_total==100 and result.confirmed_total is None
    assert result.product_requirements['tomato'].tomato_variety=='any'
    assert 'availability_unknown' in result.lines[0].catalogue_quote.blockers
    assert result.lines[0].catalogue_quote.quote.package_count==1
    forbidden=provider({'tomato':{'tomato_variety':'regular'}})
    result=build_purchase_preview(balances,forbidden,now=NOW)
    assert result.catalogue_total is None and result.catalogue_subtotal==0


def test_questions_survive_json_and_csv_without_entering_money():
    p=provider();balance=IngredientBalance(ingredient_id='tomato',unit='g',required_quantity=100,inventory_quantity=0)
    result=build_purchase_preview([balance],p,now=NOW)
    assert result.catalogue_total is None and result.confirmed_total is None
    assert result.match_reviews[0].ingredient_id=='tomato'
    assert result.match_reviews[0].title=='Томаты черри, 250 г'
    assert result.model_dump(mode='json')['match_reviews'][0]['url']=='https://example.com/product/999999'
    row=next(csv.DictReader(io.StringIO(preview_csv(result).decode("utf-8-sig")),delimiter=';'))
    assert 'Нужно уточнить' in row and row['Нужно уточнить']
    assert row['Каталожная оценка']==''


def test_changed_search_clears_old_questions():
    now=[NOW];p=provider(clock=lambda:now[0]);assert p.search_products('tomato')==[]
    assert p.get_match_reviews('tomato')
    p.client.items=[raw('Томаты розовые, 250 г')];now[0]+=timedelta(minutes=6)
    assert p.search_products('tomato') and p.get_match_reviews('tomato')==[]


def test_fallback_cannot_silently_relax_constraints():
    with pytest.raises(ValueError,match='same product requirements'):
        ResilientProvider(provider({'tomato':{'tomato_variety':'regular'}}),provider())


@pytest.mark.parametrize('value',[-1,101,'NaN','Infinity'])
def test_invalid_fat_constraint_rejected(value):
    with pytest.raises(ValidationError):ProductRequirements(milk_fat_percent=value)


def test_ui_requirement_change_recalculates_and_keeps_questions(monkeypatch):
    import smart_grocery.retail.preview_ui as ui
    monkeypatch.setattr(ui,'expanded_snapshot_provider',lambda:provider())
    script='''from smart_grocery.schemas.foodcom import IngredientBalance
from smart_grocery.retail.preview_ui import render_purchase_preview
render_purchase_preview([IngredientBalance(ingredient_id='tomato',unit='g',required_quantity=100,inventory_quantity=0)],key='req',recipe_id='synthetic')'''
    app=AppTest.from_string(script,default_timeout=30).run()
    assert not app.exception
    before=app.session_state['req_cache']['preview']
    assert before.catalogue_total is None and before.match_reviews
    app.selectbox(key='req_synthetic_tomato_kind').set_value('Любые свежие').run()
    assert not app.exception
    after=app.session_state['req_cache']['preview']
    assert after.catalogue_total==100 and after.confirmed_total is None
    assert after.product_requirements['tomato'].tomato_variety=='any' and not after.match_reviews
    app.selectbox(key='req_synthetic_tomato_kind').set_value('Обычные помидоры').run()
    assert app.session_state['req_cache']['preview'].catalogue_total is None


def test_ui_milk_fat_and_processing_requirements_reach_provider(monkeypatch):
    import smart_grocery.retail.preview_ui as ui
    item=raw('Молоко ультрапастеризованное 3,2%, 1000 мл')
    item['weight']={'value':1000,'unit':'мл'}
    monkeypatch.setattr(ui,'expanded_snapshot_provider',lambda:provider(items=[item]))
    script='''from smart_grocery.schemas.foodcom import IngredientBalance
from smart_grocery.retail.preview_ui import render_purchase_preview
render_purchase_preview([IngredientBalance(ingredient_id='milk',unit='ml',required_quantity=200,inventory_quantity=0)],key='fat',recipe_id='synthetic')'''
    app=AppTest.from_string(script,default_timeout=30).run()
    assert not app.exception and app.session_state['fat_cache']['preview'].catalogue_total==100
    app.checkbox(key='fat_synthetic_milk_fat_enabled').check().run()
    assert app.session_state['fat_cache']['preview'].product_requirements['milk'].milk_fat_percent==Decimal('3.2')
    app.number_input(key='fat_synthetic_milk_fat').set_value(1.0).run()
    assert app.session_state['fat_cache']['preview'].catalogue_total is None
    app.number_input(key='fat_synthetic_milk_fat').set_value(3.2).run()
    app.selectbox(key='fat_synthetic_milk_processing').set_value('Уточнять обработку').run()
    result=app.session_state['fat_cache']['preview']
    assert not app.exception and result.catalogue_total is None and result.match_reviews


def test_stricter_requirements_clear_cached_candidates_and_old_offer_binding():
    p=provider({'tomato':{'tomato_variety':'any'}})
    assert p.search_products('tomato') and p.client.calls==1
    assert '999999' in p._offers
    p.requirements={'tomato':{'tomato_variety':'regular'}}
    assert '999999' not in p._offers
    assert p.search_products('tomato')==[] and p.client.calls==2
    copy=p.requirements;copy.clear()
    assert p.requirements['tomato'].tomato_variety=='regular'


def test_unknown_constraint_is_not_silently_ignored():
    with pytest.raises(ValidationError):ProductRequirements(milk_fatt_percent=3.2)


@pytest.mark.parametrize('title,composition,req,status', [
    ('Рис Беларуси',None,{'rice_variety':'white'},'review'),
    ('Рис белый',None,{'rice_variety':'white'},'accepted'),
    ('Рис черный',None,{'rice_variety':'black'},'accepted'),
])
def test_rice_variety_is_not_inferred_from_brand_fragments(title,composition,req,status):
    assert match_product('rice',title,composition=composition,requirements=ProductRequirements(**req)).status==status


def test_generic_fillet_composition_proves_boneless_part_without_misreading_without_skin():
    assert match_product('chicken_breast','Филе цыпленка',composition='Завод: филе грудки цыпленка без кожи;').status=='accepted'
    assert match_product('chicken_breast','Филе цыпленка',composition='Завод: грудка цыпленка на кости;').status=='rejected'


def test_purchase_report_cannot_claim_constraints_the_provider_did_not_apply():
    balance=IngredientBalance(ingredient_id='tomato',unit='g',required_quantity=100,inventory_quantity=0)
    with pytest.raises(ValueError,match='configured provider'):
        build_purchase_preview([balance],provider(),requirements={'tomato':{'tomato_variety':'any'}})
