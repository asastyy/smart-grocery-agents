"""The main Streamlit flow for saved profiles, inventory and meal plans."""

from datetime import date
from decimal import Decimal
import os
from pathlib import Path

from openai import OpenAIError
from pydantic import ValidationError
import streamlit as st

from smart_grocery.catalog.reviewed import reviewed_planning_recipes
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
                if st.button("Ключ сохранён", key="household_key_ack"):
                    del st.session_state["household_new_key"]
                    st.rerun()
        return user_id

    st.subheader("Мой план")
    st.write("Создайте профиль или войдите по ключу, чтобы открыть сохранённые запасы и меню.")
    if st.button("Создать профиль", type="primary", key="household_create"):
        profile = UserProfile(user_id="new", household_size=2, budget=5000, max_cooking_time=45)
        key = store.create_household(profile)
        st.session_state["household_id"] = store.authenticate(key)
        st.session_state["household_new_key"] = key
        st.rerun()
    with st.form("household_login"):
        key = st.text_input("Ключ профиля", type="password", max_chars=46, key="household_access_key")
        if st.form_submit_button("Войти", key="household_enter"):
            user_id = store.authenticate(key.strip())
            if user_id is not None:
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
        budget = st.number_input("Бюджет, ₽", min_value=0.0, value=float(profile.budget))
        minutes = st.number_input("Время на блюдо, мин", min_value=1, value=profile.max_cooking_time)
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
                st.session_state["household_notice"] = "Профиль сохранён."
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
                "Годен до": item.expiry_date,
                "Открыт": item.opened,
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
    st.caption("Рецепты сверены с источниками. При активной аллергии подбор из этого набора блокируется.")
    last = household.latest_plan
    last_plan = last.result.plan if last else None
    breakfast = last_plan and any(meal.slot == "breakfast" for meal in last_plan.meals)
    days = st.slider("Дней", 1, 7, last_plan.days if last_plan else 3, key="household_days")
    meal_mode = st.selectbox(
        "Приёмы пищи", ["Обед и ужин", "Только завтрак"], index=int(bool(breakfast)), key="household_slots",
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
        with st.spinner("Составляем меню и рассчитываем покупки…"):
            result = run_integration_workflow(
                household.profile, household.inventory, recipes, provider,
                days=days, mock_planner=not use_llm, slots=slots,
            )
            if result.plan is None:
                for issue in result.violations:
                    st.warning(VIOLATIONS.get(issue.code, issue.message))
                return
            store.save_plan(household, result, recipes)
    except OpenAIError:
        st.error("Модель недоступна. Снимите отметку у модели, чтобы использовать автономный расчёт.")
        return
    except StaleState:
        st.warning("Профиль или запасы изменились во время расчёта. Обновите страницу и повторите.")
        return
    except ValueError:
        st.error("Не удалось сохранить корректное меню. Попробуйте изменить настройки плана.")
        return
    finally:
        provider.close()
    st.rerun()


def _show_plan(store: HouseholdStore, household: Household) -> None:
    saved = household.latest_plan
    if saved is None or saved.result.plan is None:
        return
    profile_changed = saved.profile != household.profile
    st.subheader("Последнее меню")
    st.caption(f"Сохранено {saved.saved_at:%d.%m.%Y %H:%M} UTC")
    if profile_changed:
        st.info("Профиль изменился. Составьте новое меню перед приготовлением.")
        return
    if saved.revision != household.revision:
        st.info("Запасы изменились. Список покупок показывает остатки на момент расчёта.")
    for issue in saved.result.violations:
        if issue.code not in {"no_compatible_offer", "provider_unavailable"}:
            st.warning(VIOLATIONS.get(issue.code, issue.message))
    if saved.result.recommendations:
        with st.expander("Рекомендации критика"):
            for recommendation in saved.result.recommendations:
                st.write(recommendation)
    meals = {(meal.day, meal.slot): meal for meal in saved.result.plan.meals}

    def label(key: tuple[int, str]) -> str:
        recipe = saved.recipes[meals[key].recipe_id]
        return f"День {key[0]} · {_SLOTS.get(key[1], key[1])} · {recipe.title}"

    st.dataframe([
        {
            "Блюдо": label(key), "Порций": f"{meal.servings:g}",
            "Статус": "Приготовлено" if key in household.cooked_meals else "Запланировано",
        }
        for key, meal in meals.items()
    ], hide_index=True)
    if meals:
        selected = st.selectbox("Блюдо из плана", list(meals), format_func=label, key="household_meal")
        recipe = saved.recipes[meals[selected].recipe_id]
        with st.expander("Приготовление и источник"):
            for index, step in enumerate(recipe.instructions, 1):
                st.write(f"{index}. {step}")
            if recipe.source:
                st.link_button("Источник рецепта", recipe.source)
        if st.button("Приготовлено — списать запасы", disabled=selected in household.cooked_meals,
                     key="household_cooked"):
            try:
                store.confirm_cooking(household.profile.user_id, saved.plan_id, *selected)
            except InsufficientStock as error:
                missing = ", ".join(
                    f"{NAMES.get(item.ingredient_id, item.ingredient_id)} · {item.quantity:g} {UNITS[item.unit]}"
                    for item in error.shortages
                )
                st.warning(f"В запасах не хватает продуктов: {missing}. Обновите остатки и повторите.")
            except StaleState:
                st.warning("Это меню устарело. Откройте актуальный план и повторите.")
            else:
                st.session_state["household_notice"] = "Блюдо отмечено, запасы списаны."
                st.rerun()

    st.subheader("Список покупок")
    shopping = saved.result.shopping_list
    if shopping and shopping.lines:
        conflicts = [issue.message for issue in saved.result.violations if issue.code == "unit_mismatch"]
        balances = [
            IngredientBalance(
                ingredient_id=line.ingredient_id, unit=line.unit,
                required_quantity=line.required_quantity, inventory_quantity=line.inventory_quantity,
                unit_compatible=not any(f" for {line.ingredient_id};" in message for message in conflicts),
            )
            for line in shopping.lines
        ]
        render_purchase_preview(
            balances, allergies=saved.profile.allergies, currency=shopping.currency,
            key="household_purchase", recipe_ids=[meal.recipe_id for meal in saved.result.plan.meals],
        )
    elif shopping is not None:
        st.caption("По расчёту все продукты есть в запасах.")


def render_household() -> None:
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
    _calculate_menu(store, household, recipes)
    _show_plan(store, household)
