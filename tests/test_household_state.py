from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from smart_grocery.schemas.foodcom import Ingredient, Meal, Recipe
from smart_grocery.schemas.integration import IntegrationResult, InventoryItem, MealPlan, UserProfile
from smart_grocery.state import HouseholdStore, InsufficientStock, StaleState


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def household(tmp_path):
    store = HouseholdStore(tmp_path / "households.sqlite3")
    key = store.create_household(UserProfile(
        user_id="template", household_size=2, budget=1000, max_cooking_time=30,
    ))
    return store, key, store.authenticate(key)


def _batch(ingredient, quantity, expiry=None, unit="g"):
    return InventoryItem(
        ingredient_id=ingredient, display_name=ingredient, quantity=quantity,
        unit=unit, expiry_date=expiry, source="manual", confidence=1,
    )


def _plan(store, user_id):
    recipe = Recipe(
        recipe_id="soup", title="Soup", servings=4, cook_minutes=10,
        tags=[], ingredients=[
            Ingredient(ingredient_id="carrot", quantity=300, unit="g"),
            Ingredient(ingredient_id="onion", quantity=100, unit="g"),
        ],
    )
    result = IntegrationResult(plan=MealPlan(
        days=1, meals=[Meal(day=1, slot="lunch", recipe_id="soup", servings=2)],
    ))
    return store.save_plan(store.load(user_id), result, [recipe])


def test_restart_and_isolation(household):
    store, key, user_id = household
    other_key = store.create_household(store.load(user_id).profile)
    other_id = store.authenticate(other_key)
    profile = store.load(user_id).profile.model_copy(update={"budget": Decimal("1400.75")})
    store.save_profile(profile)
    item = store.add_inventory(user_id, _batch("carrot", "210.25"))
    plan = _plan(store, user_id)

    restarted = HouseholdStore(store.path)
    assert restarted.authenticate(key) == user_id
    assert restarted.authenticate(other_key) == other_id != user_id
    assert restarted.authenticate("invalid") is None
    assert key.encode() not in store.path.read_bytes()
    assert restarted.load(user_id).profile == profile
    assert restarted.load(user_id).inventory == [item]
    assert restarted.load(user_id).latest_plan == plan
    assert restarted.load(other_id).inventory == []
    assert restarted.load(other_id).latest_plan is None
    with pytest.raises(StaleState):
        restarted.update_inventory(other_id, item, item.model_copy(update={"quantity": Decimal(0)}))
    with pytest.raises(StaleState):
        restarted.confirm_cooking(other_id, plan.plan_id, 1, "lunch")


def test_cooking_retry_is_atomic_even_across_connections(household):
    store, _, user_id = household
    today = date(2026, 12, 4)
    early = store.add_inventory(user_id, _batch("carrot", 100, today))
    late = store.add_inventory(user_id, _batch("carrot", 200, date(2026, 12, 10)))
    store.add_inventory(user_id, _batch("onion", 100))
    saved = _plan(store, user_id)

    def confirm():
        return store.confirm_cooking(user_id, saved.plan_id, 1, "lunch", as_of=today)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(confirm)
        second = pool.submit(confirm)
        assert first.result() == second.result()
    assert [(event.inventory_item_id, event.quantity) for event in first.result()[:2]] == [
        (early.inventory_item_id, 100), (late.inventory_item_id, 50),
    ]
    restarted = HouseholdStore(store.path)
    state = restarted.load(user_id)
    assert [item.quantity for item in state.inventory] == [0, 150, 50]
    assert state.cooked_meals == {(1, "lunch")}
    assert restarted.confirm_cooking(user_id, saved.plan_id, 1, "lunch") == first.result()


def test_shortage_and_stale_plan_leave_stock_untouched(household):
    store, _, user_id = household
    store.add_inventory(user_id, _batch("carrot", 150))
    store.add_inventory(user_id, _batch("onion", 200, date(2026, 12, 3)))
    store.add_inventory(user_id, _batch("onion", 2, unit="pcs"))
    first = _plan(store, user_id)
    before = store.load(user_id)
    with pytest.raises(InsufficientStock) as error:
        store.confirm_cooking(user_id, first.plan_id, 1, "lunch", as_of=date(2026, 12, 4))
    assert error.value.shortages[0].quantity == 50
    assert store.load(user_id) == before

    second = _plan(store, user_id)
    with pytest.raises(StaleState):
        store.confirm_cooking(user_id, first.plan_id, 1, "lunch")
    store.save_profile(before.profile.model_copy(update={"allergies": ["peanut"]}))
    with pytest.raises(StaleState):
        store.confirm_cooking(user_id, second.plan_id, 1, "lunch")
    with pytest.raises(StaleState):
        store.save_plan(before, first.result, list(first.recipes.values()))


def test_main_screen_restores_saved_stock_and_plan(tmp_path, monkeypatch):
    monkeypatch.setenv("GROCERY_STATE_DB", str(tmp_path / "app.sqlite3"))
    monkeypatch.setenv("GROCERY_DEMO_ONLY", "false")
    monkeypatch.setenv("MOCK_LLM", "true")
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    assert app.radio(key="section").value == "1. Профиль и запасы"
    app.button(key="household_create").click().run()
    key = app.session_state["household_new_key"]
    app.selectbox(key="household_ingredient").select("carrot").run()
    next(widget for widget in app.number_input if widget.label == "Количество").set_value(300.0)
    app.button(key="household_add").click().run()
    assert "300" in app.dataframe[0].value.iloc[0]["Количество"]
    app.radio(key="section").set_value("2. Меню").run()
    app.radio(key="household_days").set_value(1)
    app.button(key="household_plan").click().run()
    assert not app.exception
    assert any(heading.value == "Ваше меню" for heading in app.subheader)

    fresh_session = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    fresh_session.text_input(key="household_access_key").set_value(key)
    fresh_session.button(key="household_enter").click().run()
    assert not fresh_session.exception
    assert "300" in fresh_session.dataframe[0].value.iloc[0]["Количество"]
    fresh_session.radio(key="section").set_value("2. Меню").run()
    assert any(heading.value == "Ваше меню" for heading in fresh_session.subheader)
    fresh_session.radio(key="section").set_value("1. Профиль и запасы").run()
    fresh_session.button(key="household_sign_out").click().run()
    assert not fresh_session.exception and not fresh_session.dataframe


def test_profile_saves_russian_catalog_names_as_ingredient_ids(tmp_path, monkeypatch):
    db_path = tmp_path / "app.sqlite3"
    monkeypatch.setenv("GROCERY_STATE_DB", str(db_path))
    monkeypatch.setenv("GROCERY_DEMO_ONLY", "false")
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    app.button(key="household_create").click().run()
    user_id = app.session_state["household_id"]

    next(widget for widget in app.text_input if widget.label == "Исключить продукты").set_value("Кабачок, mushroom")
    next(widget for widget in app.text_input if widget.label == "Кухни").set_value("итальянская")
    next(widget for widget in app.text_input if widget.label == "Цели питания").set_value("здоровье")
    app.button(key="household_save_profile").click().run()

    assert not app.exception and not app.error
    store = HouseholdStore(db_path)
    assert store.load(user_id).profile.disliked_ingredients == ["zucchini", "mushroom"]

    next(widget for widget in app.text_input if widget.label == "Исключить продукты").set_value("неизвестный продукт")
    app.button(key="household_save_profile").click().run()
    assert any("Исключить продукты" in error.value for error in app.error)
    assert store.load(user_id).profile.disliked_ingredients == ["zucchini", "mushroom"]


def test_demo_mode_excludes_personal_profiles(tmp_path, monkeypatch):
    db_path = tmp_path / "demo.sqlite3"
    monkeypatch.setenv("GROCERY_STATE_DB", str(db_path))
    monkeypatch.setenv("GROCERY_DEMO_ONLY", "true")
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    assert not app.exception
    assert app.radio(key="section").value == "Демо: профиль и запасы"
    assert "Мой план" not in app.radio(key="section").options
    assert not db_path.exists()
