"""Regression checks for PR16 using isolated synthetic household data."""
from decimal import Decimal
import os
from pathlib import Path
import subprocess
import sys

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from smart_grocery.formatting import format_quantity
from smart_grocery.schemas.foodcom import Ingredient, Meal, Recipe, IngredientBalance
from smart_grocery.schemas.integration import IntegrationResult, InventoryItem, MealPlan, ShoppingList, UserProfile
from smart_grocery.state import HouseholdStore

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def screen(tmp_path, monkeypatch):
    monkeypatch.setenv('MOCK_LLM','true')
    monkeypatch.setenv('GROCERY_DEMO_ONLY','false')
    path=tmp_path/'households.sqlite3'
    monkeypatch.setenv('GROCERY_STATE_DB',str(path))
    monkeypatch.setattr(httpx.Client,'send',lambda *a,**k:pytest.fail('UI used a network source'))
    store=HouseholdStore(path)
    key=store.create_household(UserProfile(user_id='synthetic',household_size=2,budget=1000,max_cooking_time=30))
    user=store.authenticate(key)
    store.add_inventory(user,InventoryItem(ingredient_id='carrot',display_name='Морковь',quantity=300,unit='g',source='synthetic_test',confidence=1))
    recipe=Recipe(recipe_id='synthetic_soup',title='Синтетический суп',servings=4,cook_minutes=10,tags=[],
        ingredients=[Ingredient(ingredient_id='carrot',quantity=300,unit='g')],
        instructions=['Нарезать морковь','Приготовить суп'],source='https://example.com/synthetic')
    result=IntegrationResult(plan=MealPlan(days=1,meals=[Meal(day=1,slot='lunch',recipe_id=recipe.recipe_id,servings=2)]),
        shopping_list=ShoppingList(currency='RUB',lines=[],priced_subtotal=0,estimated_total=0),valid=True)
    store.save_plan(store.load(user),result,[recipe])
    app=AppTest.from_file(ROOT/'app.py',default_timeout=20).run()
    app.text_input(key='household_access_key').set_value(key)
    app.button(key='household_enter').click().run()
    assert not app.exception
    return app,store,user


def test_recipe_amounts_match_selected_servings_and_cooking_deduction(screen):
    app,store,user=screen
    app.radio(key='section').set_value('4. Приготовление').run()
    assert not app.exception
    assert any('Морковь: 150 г' in x.value for x in app.markdown)
    assert all('Морковь: 300' not in x.value for x in app.markdown)
    app.button(key='household_cooked').click().run()
    assert not app.exception and app.success
    assert store.load(user).inventory[0].quantity==150
    assert app.button(key='household_cooked').disabled


@pytest.mark.parametrize('section',['2. Меню','3. Покупки','4. Приготовление'])
def test_profile_change_blocks_old_menu_in_every_view(screen,section):
    app,store,user=screen
    store.save_profile(store.load(user).profile.model_copy(update={'allergies':['peanut']}))
    app.radio(key='section').set_value(section).run()
    assert not app.exception
    assert any('Профиль изменился' in x.value for x in app.warning)
    assert all('Синтетический суп' not in x.value for x in app.markdown)
    assert not any(x.key=='household_cooked' for x in app.button)
    assert 'household_purchase_cache' not in app.session_state


def test_inventory_change_shows_snapshot_warning(screen):
    app,store,user=screen
    store.add_inventory(user,InventoryItem(ingredient_id='carrot',display_name='Морковь',quantity=1,unit='g',source='synthetic_test',confidence=1))
    app.radio(key='section').set_value('3. Покупки').run()
    assert not app.exception and any('Запасы изменились' in x.value for x in app.info)


@pytest.mark.parametrize('value,expected', [('300','300'),('0','0'),('0.04','0,04'),('0.00004','<0,001'),('1.23000','1,23')])
def test_display_keeps_positive_quantities_positive(value,expected):
    original=Decimal(value)
    assert format_quantity(original)==expected and original==Decimal(value)


def test_purchase_display_does_not_round_tiny_need_to_zero():
    from smart_grocery.retail.export import preview_rows
    app=AppTest.from_string("""
from smart_grocery.retail.preview_ui import render_purchase_preview
from smart_grocery.schemas.foodcom import IngredientBalance
render_purchase_preview([IngredientBalance(ingredient_id='rice',unit='g',required_quantity='0.04',inventory_quantity=0)],key='tiny')
""").run(timeout=20)
    assert not app.exception
    frame = next(item.value for item in app.dataframe if 'Докупить' in item.value.columns)
    assert frame.iloc[0]['Докупить']=='0,04'
    result=app.session_state['tiny_cache']['preview']
    assert preview_rows(result)[0]['Докупить']=='0.04'


def test_local_startup_does_not_depend_on_pythonpath(tmp_path):
    env=dict(os.environ,MOCK_LLM='true',GROCERY_DEMO_ONLY='true',GROCERY_STATE_DB=str(tmp_path/'unused.sqlite3'),PYTHONDONTWRITEBYTECODE='1')
    env.pop('PYTHONPATH',None)
    result=subprocess.run([sys.executable,'-c',f'import runpy;runpy.run_path({str(ROOT / "app.py")!r},run_name="__main__")'],
        cwd=tmp_path,env=env,capture_output=True,text=True,timeout=20)
    assert result.returncode==0,result.stderr[-1500:]
    assert not (tmp_path/'unused.sqlite3').exists()


def test_guest_purchase_is_offline_and_recalculates(tmp_path, monkeypatch):
    monkeypatch.setenv("MOCK_LLM", "true")
    monkeypatch.setenv("GROCERY_DEMO_ONLY", "false")
    monkeypatch.setenv("GROCERY_STATE_DB", str(tmp_path / "guest.sqlite3"))
    monkeypatch.setattr(httpx.Client, "send", lambda *a, **kw: pytest.fail("Network request"))
    app = AppTest.from_file(ROOT / "app.py", default_timeout=20).run()
    app.button(key="guest_start").click().run()
    assert not app.exception and "household_id" not in app.session_state
    assert app.metric[0].value == "854 ₽"
    app.toggle(key="sample_stock").set_value(False).run()
    assert any("неполная" in msg.value for msg in app.warning)
    app.toggle(key="sample_stock").set_value(True).run()
    app.radio(key="sample_people").set_value(4).run()
    assert not app.exception and app.metric[0].label == "Сумма известных позиций"
    next(b for b in app.button if b.label == "На главную").click().run()
    assert app.button(key="guest_start") and "household_id" not in app.session_state


def test_guest_stock_changes_package_cost_and_budget(tmp_path, monkeypatch):
    monkeypatch.setenv("GROCERY_STATE_DB", str(tmp_path / "guest.sqlite3"))
    monkeypatch.setenv("GROCERY_DEMO_ONLY", "false")
    app = AppTest.from_file(ROOT / "app.py", default_timeout=20).run()
    app.button(key="guest_start").click().run()
    assert any("Сверх бюджета на 104 ₽" in m.value for m in app.markdown)
    app.pills(key="sample_covered").set_value(["sugar"]).run()
    assert app.metric[0].value == "709 ₽"
    assert any("В бюджете остается 41 ₽" in m.value for m in app.markdown)
    app.number_input(key="sample_budget").set_value(709).run()
    assert any("Ровно в пределах бюджета" in m.value for m in app.markdown)
    app.pills(key="sample_covered").set_value([]).run()
    assert app.metric[0].value == "854 ₽"
    app.pills(key="sample_covered").set_value(["sugar", "parmesan", "dry_spaghetti", "ground_beef"]).run()
    assert app.metric[0].value == "0 ₽"
    assert not app.get("download_button")
    app.radio(key="sample_people").set_value(4).run()
    assert app.warning and not app.exception
    assert not any("В бюджете остается" in m.value for m in app.markdown)


def test_guest_limits_and_stock_survive_navigation(tmp_path, monkeypatch):
    monkeypatch.setenv("GROCERY_STATE_DB", str(tmp_path / "guest.sqlite3"))
    monkeypatch.setenv("GROCERY_DEMO_ONLY", "false")
    app = AppTest.from_file(ROOT / "app.py", default_timeout=20).run()
    app.radio(key="sample_people").set_value(1)
    app.number_input(key="sample_budget").set_value(900)
    app.button(key="guest_start").click().run()
    assert not app.exception
    assert app.radio(key="sample_people").value == 1
    assert app.number_input(key="sample_budget").value == 900
    app.radio(key="sample_people").set_value(2).run()
    app.pills(key="sample_covered").set_value(["sugar"]).run()
    assert app.metric[0].value == "709 ₽"
    app.radio(key="section").set_value("Каталог и примеры").run()
    assert not app.exception and app.text_input(key="catalog_query")
    app.radio(key="section").set_value("1. Профиль и запасы").run()
    assert not app.exception and app.metric[0].value == "709 ₽"
    assert app.number_input(key="sample_budget").value == 900
    app.button(key="guest_back").click().run()
    assert not app.exception and app.radio(key="sample_people").value == 2
    app.button(key="guest_start").click().run()
    assert not app.exception and app.metric[0].value == "709 ₽"
