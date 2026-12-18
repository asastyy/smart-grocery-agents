"""The main Streamlit flow for saved profiles, inventory and meal plans."""

from datetime import date
from html import escape
from decimal import Decimal
import os
from pathlib import Path

from openai import OpenAIError
from pydantic import ValidationError
import streamlit as st
from smart_grocery.timing import CalculationTimer

from smart_grocery.catalog.reviewed import reviewed_planning_recipes
from smart_grocery.formatting import format_quantity
from smart_grocery.catalog.reviewed_ui import NAMES
from smart_grocery.retail.preview_ui import render_purchase_preview
from smart_grocery.retail.snapshot import expanded_snapshot_provider
from smart_grocery.schemas.foodcom import IngredientBalance, Recipe
from smart_grocery.schemas.integration import InventoryItem, UserProfile
from smart_grocery.sprint_ui import UNITS, VIOLATIONS
from smart_grocery.state import Household, HouseholdStore, InsufficientStock, StaleState
from smart_grocery.workflow.integration import run_integration_workflow


_SLOTS = {"breakfast": "Завтрак", "lunch": "Обед", "dinner": "Ужин"}
_DEFAULT_DB = Path(__file__).resolve().parents[2] / "outputs" / "state" / "households.sqlite3"


@st.cache_resource
def _store(path: str) -> HouseholdStore:
    return HouseholdStore(Path(path))


def _sign_in(store: HouseholdStore) -> str | None:
    user_id = st.session_state.get("household_id")
    if user_id:
        if st.button("Выйти из профиля", key="household_sign_out"):
            for key in list(st.session_state):
                if key.startswith("household_"):
                    del st.session_state[key]
            st.rerun()
        if key := st.session_state.get("household_new_key"):
            with st.expander("Сохраните ключ для входа", expanded=True):
                st.caption("Ключ открывает доступ к этому профилю. Скопируйте его перед выходом.")
                st.code(key, language=None, wrap_lines=True)
                if st.button("Ключ сохранен", key="household_key_ack"):
                    del st.session_state["household_new_key"]
                    st.rerun()
        return user_id

    from smart_grocery.welcome import change_example, featured_dish, features

    with st.container(key="cover"):
        intro, cover = st.columns([1, 1], gap=None, vertical_alignment="center")
        with intro:
            st.markdown("""
<div class="sg-intro">
<h1>Что сегодня<br><em>приготовим?</em></h1>
<div class="sg-lead">Соберем меню с учетом ваших запасов и бюджета. В список покупок попадет только то, чего не хватает.</div>
</div>""", unsafe_allow_html=True)
            with st.container(horizontal=True, gap="small", key="actions"):
                st.button("Попробовать демо", type="primary", key="guest_start",
                          on_click=change_example, args=(True,), icon=":material/arrow_forward:", icon_position="right")
                if st.button("Создать профиль", key="household_create"):
                    profile = UserProfile(user_id="new", household_size=2, budget=5000, max_cooking_time=45)
                    key = store.create_household(profile)
                    st.session_state["household_id"] = store.authenticate(key)
                    st.session_state["household_new_key"] = key
                    st.rerun()
        with cover:
            featured_dish()
    features()
    return None


def render_login():
    st.subheader("Вход по ключу")
    _login_form(_store(os.getenv("GROCERY_STATE_DB", str(_DEFAULT_DB))))


def _login_form(store: HouseholdStore) -> None:
    with st.form("household_login"):
        key = st.text_input("Ключ профиля", type="password", max_chars=46, key="household_access_key")
        if st.form_submit_button("Войти", key="household_enter"):
            user_id = store.authenticate(key.strip())
            if user_id is not None:
                st.session_state["guest_example"] = False
                st.session_state["household_id"] = user_id
                st.rerun()
            st.error("Ключ профиля не найден.")
    return None


def _list(text: str) -> list[str]:
    return [value.strip().casefold() for value in text.split(",") if value.strip()]


def _excluded_ingredients(text: str) -> list[str]:
    ingredient_ids = []
    for value in _list(text):
        matches = [
            ingredient_id for ingredient_id, name in NAMES.items()
            if name.casefold() == value
        ]
        ingredient_ids.extend(matches or [value])
    return list(dict.fromkeys(ingredient_ids))


def _profile_form(store: HouseholdStore, profile: UserProfile) -> None:
    st.subheader("Профиль")
    with st.form("household_profile"):
        people = st.number_input("Количество человек", min_value=1, value=profile.household_size)
        budget = st.number_input("Бюджет, ₽", min_value=0.0, value=float(profile.budget), step=None)
        minutes = st.number_input("Время на блюдо, мин", min_value=1, value=profile.max_cooking_time, step=None)
        allergies = st.text_input(
            "Аллергены", ", ".join(profile.allergies),
            help="Укажите коды аллергенов через запятую. Например, peanut.",
        )
        exclusions = st.text_input(
            "Исключить продукты", ", ".join(profile.disliked_ingredients),
            help="Укажите названия из каталога или коды продуктов через запятую. Например, кабачок, mushroom.",
        )
        with st.expander("Пищевые предпочтения"):
            diet = st.text_input("Теги диеты", ", ".join(profile.dietary_pattern))
            cuisines = st.text_input("Кухни", ", ".join(profile.preferred_cuisines))
            goals = st.text_input("Цели питания", ", ".join(profile.goals))
        st.caption("Предпочтения сопоставляются с метками рецептов. Разделяйте значения запятыми.")
        if st.form_submit_button("Сохранить профиль", key="household_save_profile"):
            try:
                updated = UserProfile(
                    user_id=profile.user_id, household_size=people, budget=budget,
                    currency=profile.currency, max_cooking_time=minutes,
                    allergies=_list(allergies), disliked_ingredients=_excluded_ingredients(exclusions),
                    dietary_pattern=_list(diet), preferred_cuisines=_list(cuisines), goals=_list(goals),
                )
            except ValidationError as error:
                messages = {
                    "allergies": "В поле «Аллергены» укажите коды аллергенов, например peanut.",
                    "disliked_ingredients": "В поле «Исключить продукты» укажите название из каталога или код, например zucchini.",
                }
                for field in dict.fromkeys(issue["loc"][0] for issue in error.errors()):
                    st.error(messages.get(field, "Проверьте значения в профиле."))
            else:
                store.save_profile(updated)
                st.session_state["household_notice"] = "Профиль сохранен."
                st.rerun()


def _batch_label(item: InventoryItem) -> str:
    expiry = f" · до {item.expiry_date:%d.%m.%Y}" if item.expiry_date else ""
    return f"{item.display_name} · {item.quantity:g} {UNITS[item.unit]}{expiry}"


def _inventory_form(
    store: HouseholdStore, household: Household, ingredient_units: dict[str, set[str]]
) -> None:
    st.subheader("Запасы")
    user_id = household.profile.user_id
    active = {
        item.inventory_item_id: item
        for item in household.inventory
        if item.status in {"available", "reserved"}
    }
    if active:
        today = date.today()
        st.dataframe([
            {
                "Продукт": item.display_name,
                "Количество": f"{item.quantity:g} {UNITS[item.unit]}",
                "Годен до": item.expiry_date.strftime("%d.%m.%Y") if item.expiry_date else "—",
                "Открыт": "Да" if item.opened is True else "Нет" if item.opened is False else "—",
                "Статус": (
                    "Просрочен" if item.expiry_date and item.expiry_date < today
                    else "В запасе" if item.status == "available" else "Зарезервирован"
                ),
            }
            for item in active.values()
        ], hide_index=True)
    else:
        st.caption("Запасов пока нет.")

    with st.expander("Добавить продукт"):
        ingredient_id = st.selectbox(
            "Продукт", sorted(ingredient_units, key=lambda value: NAMES.get(value, value).casefold()),
            format_func=lambda value: NAMES.get(value, value), key="household_ingredient",
        )
        units = sorted(ingredient_units[ingredient_id])
        with st.form("household_add_batch", clear_on_submit=True):
            quantity = st.number_input("Количество", min_value=0.0, step=1.0, format="%.3f")
            unit = st.selectbox("Единица", units, format_func=UNITS.__getitem__)
            expiry = st.date_input("Годен до", value=None)
            opened = st.checkbox("Упаковка открыта")
            if st.form_submit_button("Добавить в запасы", key="household_add"):
                if quantity <= 0:
                    st.error("Укажите количество больше нуля.")
                else:
                    store.add_inventory(user_id, InventoryItem(
                        ingredient_id=ingredient_id, display_name=NAMES.get(ingredient_id, ingredient_id),
                        quantity=Decimal(str(quantity)), unit=unit, expiry_date=expiry,
                        opened=opened, source="manual", confidence=1,
                    ))
                    st.rerun()

    if active:
        with st.expander("Изменить остаток"):
            batch_id = st.selectbox(
                "Партия", list(active), format_func=lambda item_id: _batch_label(active[item_id]),
                key="household_batch",
            )
            batch = active[batch_id]
            editor = f"household_edit_{batch_id}_{household.revision}"
            with st.form(editor):
                quantity = st.number_input(
                    "Остаток", min_value=0.0, value=float(batch.quantity), step=1.0, format="%.3f",
                )
                expiry = st.date_input("Годен до", value=batch.expiry_date)
                opened = st.checkbox("Упаковка открыта", value=batch.opened is True)
                save = st.form_submit_button("Сохранить остаток", key="household_update")
                remove = st.form_submit_button("Убрать из запасов", key="household_discard")
                if save or remove:
                    updated = batch.model_copy(update={
                        "quantity": Decimal(str(quantity)),
                        "expiry_date": expiry,
                        "opened": opened,
                        "status": "discarded" if remove else "depleted" if quantity == 0 else batch.status,
                    })
                    try:
                        store.update_inventory(user_id, batch, updated)
                    except StaleState:
                        st.warning("Остаток уже изменился. Обновите страницу и повторите.")
                    else:
                        st.rerun()


def _calculate_menu(store: HouseholdStore, household: Household, recipes: list[Recipe]) -> None:
    st.subheader("Планирование")

    last = household.latest_plan
    last_plan = last.result.plan if last else None
    breakfast = last_plan and any(meal.slot == "breakfast" for meal in last_plan.meals)
    days = st.radio(
        "На сколько дней составить меню?",
        options=[1, 2, 3, 4, 5, 6, 7],
        index=(last_plan.days - 1) if last_plan else 2,
        horizontal=True,
        key="household_days",
    )
    meal_mode = st.selectbox(
        "Приемы пищи", ["Обед и ужин", "Только завтрак"], index=int(bool(breakfast)), key="household_slots",
    )
    llm_available = (
        os.getenv("MOCK_LLM", "true").lower() == "false"
        and bool(os.getenv("LLM_API_KEY")) and bool(os.getenv("LLM_MODEL"))
    )
    use_llm = st.checkbox(
        "Использовать настроенную модель", disabled=not llm_available, key="household_llm",
    )
    if not st.button("Составить меню и список покупок", type="primary", key="household_plan"):
        return
    slots = ("breakfast",) if meal_mode == "Только завтрак" else ("lunch", "dinner")
    provider = expanded_snapshot_provider()
    try:
        with st.spinner("Составляем меню и рассчитываем покупки…"), CalculationTimer("household_ui") as timer:
            result = run_integration_workflow(
                household.profile, household.inventory, recipes, provider,
                days=days, mock_planner=not use_llm, slots=slots,
            )
        if result.plan is None:
            st.caption(timer.caption)
            for issue in result.violations:
                st.warning(VIOLATIONS.get(issue.code, issue.message))
            return
        store.save_plan(household, result, recipes)
    except OpenAIError:
        st.error("Модель недоступна. Снимите отметку у модели, чтобы использовать автономный расчет.")
        return
    except StaleState:
        st.warning("Профиль или запасы изменились во время расчета. Обновите страницу и повторите.")
        return
    except ValueError:
        st.error("Не удалось сохранить корректное меню. Попробуйте изменить настройки плана.")
        return
    finally:
        provider.close()
    st.session_state["menu_duration"] = timer.caption
    st.rerun()



def render_profile_and_pantry() -> None:
    store = _store(os.getenv("GROCERY_STATE_DB", str(_DEFAULT_DB)))
    user_id = _sign_in(store)
    if user_id is None:
        return
    if notice := st.session_state.pop("household_notice", None):
        st.success(notice)
    household = store.load(user_id)
    recipes = reviewed_planning_recipes()
    ingredient_units: dict[str, set[str]] = {}
    for recipe in recipes:
        for item in recipe.ingredients:
            ingredient_units.setdefault(item.ingredient_id, set()).add(item.unit)

    profile_col, inventory_col = st.columns(2)
    with profile_col:
        _profile_form(store, household.profile)
    with inventory_col:
        _inventory_form(store, household, ingredient_units)
    st.button("Перейти к меню", on_click=_navigate, args=("2. Меню",), type="primary")

def _view_context():
    store = _store(os.getenv("GROCERY_STATE_DB", str(_DEFAULT_DB)))
    user_id = st.session_state.get("household_id")
    if not user_id:
        st.info("Сначала создайте профиль или войдите в разделе «1. Профиль и запасы».")
        return None
    if notice := st.session_state.pop("household_notice", None):
        st.success(notice)
    return store, store.load(user_id)


def _saved_plan_for_view(household):
    saved = household.latest_plan
    if saved is None or saved.result.plan is None:
        st.info("Сначала составьте меню в разделе «2. Меню».")
        return None
    if saved.profile != household.profile:
        st.session_state.pop("household_purchase_cache", None)
        st.warning("Профиль изменился. Составьте новое меню перед покупками и приготовлением.")
        return None
    if saved.revision != household.revision:
        st.info("Запасы изменились. Список покупок показывает остатки на момент расчета.")
    return saved


def render_menu() -> None:
    context = _view_context()
    if context is None:
        return
    store, household = context
    _calculate_menu(store, household, reviewed_planning_recipes())
    if duration := st.session_state.pop("menu_duration", None):
        st.caption(duration)
    saved = _saved_plan_for_view(household)
    if saved is None:
        return
    st.subheader("Ваше меню")
    st.caption(f"Сохранено {saved.saved_at:%d.%m.%Y %H:%M} UTC")
    seen = set()
    for issue in saved.result.violations:
        if issue.code not in {"no_compatible_offer", "provider_unavailable"}:
            message = VIOLATIONS.get(issue.code, issue.message)
            if message not in seen:
                st.warning(message)
                seen.add(message)
    if saved.result.recommendations:
        with st.expander("Рекомендации критика"):
            for recommendation in saved.result.recommendations:
                st.write(recommendation)
    meals = saved.result.plan.meals
    days = sorted({meal.day for meal in meals})
    for day, tab in zip(days, st.tabs([f"День {day}" for day in days])):
        with tab:
            columns = st.columns(2)
            for index, meal in enumerate(m for m in meals if m.day == day):
                recipe = saved.recipes[meal.recipe_id]
                with columns[index % 2]:
                    status = "Приготовлено" if (meal.day, meal.slot) in household.cooked_meals else "Запланировано"
                    st.markdown(
                        f'<div class="sg-meal"><div class="sg-meal-slot">{escape(_SLOTS.get(meal.slot, meal.slot))}</div>'
                        f'<div class="sg-meal-title">{escape(recipe.title)}</div>'
                        f'<div class="sg-meal-meta">{recipe.cook_minutes} мин · Порций: {meal.servings:g} · {status}</div></div>',
                        unsafe_allow_html=True,
                    )


    st.button("Перейти к покупкам", on_click=_navigate, args=("3. Покупки",), type="primary")


def _navigate(section):
    st.session_state["section"] = section


def render_purchases() -> None:
    context = _view_context()
    if context is None:
        return
    _, household = context
    saved = _saved_plan_for_view(household)
    if saved is None:
        return
    st.subheader("Список покупок")
    shopping = saved.result.shopping_list
    if shopping is None:
        st.info("Для этого плана нет расчета покупок.")
        return
    if not shopping.lines:
        st.success("По расчету все продукты есть в запасах.")
        return
    needed = [line for line in shopping.lines if line.missing_quantity > 0]
    st.caption(f"Позиций к покупке: {len(needed)} · Полностью в запасах: {len(shopping.lines)-len(needed)}")
    st.dataframe([{"Продукт": NAMES.get(line.ingredient_id, line.ingredient_id),
                   "Нужно купить": f"{format_quantity(line.missing_quantity)} {UNITS[line.unit]}"}
                  for line in shopping.lines if line.missing_quantity > 0], hide_index=True)
    conflicts = [issue.message for issue in saved.result.violations if issue.code == "unit_mismatch"]
    balances = [IngredientBalance(ingredient_id=line.ingredient_id, unit=line.unit,
                required_quantity=line.required_quantity, inventory_quantity=line.inventory_quantity,
                unit_compatible=not any(f" for {line.ingredient_id};" in message for message in conflicts))
                for line in shopping.lines]
    render_purchase_preview(balances, allergies=saved.profile.allergies, currency=shopping.currency,
                            key="household_purchase", recipe_ids=[meal.recipe_id for meal in saved.result.plan.meals])


    st.button("К приготовлению", on_click=_navigate, args=("4. Приготовление",))


def render_cooking() -> None:
    context = _view_context()
    if context is None:
        return
    store, household = context
    saved = _saved_plan_for_view(household)
    if saved is None:
        return
    st.subheader("Приготовление")
    meals = {(meal.day, meal.slot): meal for meal in saved.result.plan.meals}
    def label(key):
        recipe = saved.recipes[meals[key].recipe_id]
        return f"День {key[0]} · {_SLOTS.get(key[1], key[1])} · {recipe.title}"
    selected = st.selectbox("Блюдо из плана", list(meals), format_func=label, key="household_meal")
    meal = meals[selected]
    recipe = saved.recipes[meal.recipe_id]
    st.subheader(recipe.title)
    st.caption(f"Время: {recipe.cook_minutes} мин · Порций: {meal.servings:g}")
    st.markdown("#### Ингредиенты")
    for item in recipe.ingredients:
        quantity = item.quantity * meal.servings / recipe.servings
        st.write(f"{NAMES.get(item.ingredient_id, item.ingredient_id)}: {format_quantity(quantity)} {UNITS[item.unit]}")
    st.markdown("#### Приготовление")
    for index, step in enumerate(recipe.instructions or [], 1):
        st.write(f"{index}. {step}")
    if not recipe.instructions:
        st.info("В этом рецепте нет инструкции приготовления.")
    if recipe.source:
        st.link_button("Источник рецепта", recipe.source)
    if st.button("Приготовлено — списать запасы", disabled=selected in household.cooked_meals, key="household_cooked"):
        try:
            store.confirm_cooking(household.profile.user_id, saved.plan_id, *selected)
        except InsufficientStock as error:
            missing = ", ".join(f"{NAMES.get(item.ingredient_id, item.ingredient_id)} · {format_quantity(item.quantity)} {UNITS[item.unit]}" for item in error.shortages)
            st.warning(f"В запасах не хватает продуктов: {missing}.")
        except StaleState:
            st.warning("Это меню устарело. Составьте новое меню.")
        else:
            st.session_state["household_notice"] = "Блюдо отмечено, запасы списаны."
            st.rerun()
