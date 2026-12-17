"""Guest example, isolated from saved households and live providers."""
from html import escape
from pathlib import Path

import streamlit as st

from smart_grocery.catalog.reviewed_ui import NAMES
from smart_grocery.formatting import format_quantity
from smart_grocery.retail.demo_data import demo_recipes
from smart_grocery.retail.export import ISSUES, preview_csv, UNITS
from smart_grocery.retail.preview import build_purchase_preview
from smart_grocery.retail.scenarios import load_scenarios, scenario_balances
from smart_grocery.retail.snapshot import expanded_snapshot_provider

PHOTO = Path(__file__).with_name("spaghetti.jpg")
DISH = "ml_one_pan_spaghetti"


def photo():
    st.image(str(PHOTO), width="stretch")


def featured_dish():
    with st.container(key="food"):
        photo()
        st.markdown('<div class="sg-dish"><span>Спагетти с мясным соусом</span><span>40 мин</span></div>',
                    unsafe_allow_html=True)


def features():
    items = [
        ("Запасы", "Учитываем продукты, которые уже есть дома.",
         "M6 4h20v24H6z M6 14h20 M10 8v3 M10 18v4 M9 28v2 M23 28v2"),
        ("Меню", "Подбираем блюда по времени и предпочтениям.",
         "M3 7h26v22H3z M9 3v8 M23 3v8 M3 14h26 M11 21l3 3 7-7"),
        ("Покупки", "Считаем стоимость целых упаковок по каталогу.",
         "M2 5h4l5 17h15l4-12H8 M11 27a1.5 1.5 0 1 0 3 0a1.5 1.5 0 1 0-3 0 M23 27a1.5 1.5 0 1 0 3 0a1.5 1.5 0 1 0-3 0"),
    ]
    rows = "".join(
        f'<div><svg aria-hidden="true" viewBox="0 0 32 32"><path d="{path}"/></svg>'
        f'<div><strong>{title}</strong>{detail}</div></div>' for title, detail, path in items
    )
    st.markdown(f'<div class="sg-features">{rows}</div>', unsafe_allow_html=True)


def change_example(opened):
    st.session_state["guest_example"] = opened


def _quantity(value, unit):
    # Decimal values in the calculation and CSV retain full precision.
    rounded = round(value, 2 if value < 1 else 1)
    prefix = "≈ " if value != rounded else ""
    number = format_quantity(rounded) if rounded else "<0,01"
    return f"{prefix}{number} {UNITS.get(unit, unit)}"


def _purchase_row(item):
    name = escape(NAMES.get(item.ingredient_id, item.ingredient_id))
    missing = _quantity(item.missing_quantity, item.unit)
    selected = item.catalogue_quote
    if selected and selected.quote:
        quote, offer = selected.quote, selected.offer
        pack = _quantity(offer.package_quantity, offer.package_unit)
        detail = f"Не хватает {missing} · {quote.package_count} × {pack}"
        price = f"{format_quantity(quote.total)} ₽"
    else:
        reason = next((ISSUES[key] for key in item.issues if key in ISSUES), "Уточните товар")
        detail = f"Не хватает {missing} · {reason}"
        price = "Уточнить"
    return (f'<div class="sg-row"><span>{name}<small>{escape(detail)}</small></span>'
            f'<strong>{price}</strong></div>')


def _budget_message(preview, budget):
    total = preview.catalogue_total
    if total is None:
        if preview.catalogue_subtotal > budget:
            return "Сумма неполная. Уже известные позиции превышают бюджет."
        return "Сумма неполная. Для части продуктов нужно уточнить товар или количество."
    if total == 0:
        return "Все ингредиенты есть дома"
    difference = budget - total
    if difference < 0:
        return f"Сверх бюджета на {format_quantity(-difference)} ₽"
    if difference == 0:
        return "Ровно в пределах бюджета"
    return f"В бюджете остается {format_quantity(difference)} ₽"


def render_example():
    st.button("На главную", on_click=change_example, args=(False,), icon=":material/arrow_back:")
    case = next(c for c in load_scenarios() if c["recipe_id"] == DISH)
    recipe = next(r for r in demo_recipes() if r.recipe_id == DISH)
    left, right = st.columns([1, 1.24], gap="large")
    with left, st.container(key="sample_controls"):
        photo()
        with st.container(horizontal=True, vertical_alignment="bottom", key="guest_limits"):
            people = st.radio("Порции", [1, 2, 3, 4], index=1, horizontal=True, key="sample_people")
            budget = st.number_input("Бюджет, ₽", min_value=0, value=750, step=50,
                                     key="sample_budget", width=160)
        stocked = st.toggle("Учесть запасы из примера", value=True, key="sample_stock")
        balances = scenario_balances(case, empty=not stocked, people=people)
        missing = {b.ingredient_id: b for b in balances if b.missing_quantity}
        choices = sorted(missing, key=lambda key: key != "sugar")
        covered = st.pills("Чего еще хватает дома?", choices, selection_mode="multi",
                           format_func=lambda key: NAMES.get(key, key), key="sample_covered")
        # The user confirms enough for these portions. Credit exactly the requirement.
        for key in covered:
            if key in missing:
                missing[key].inventory_quantity = missing[key].required_quantity

    provider = expanded_snapshot_provider()
    try:
        preview = build_purchase_preview(
            balances, provider, recipe_id=DISH, use_references=True,
            inventory_source="synthetic_demo_fixture",
        )
    finally:
        provider.close()
    with right, st.container(key="basket"):
        st.markdown(f'<h1 class="sg-recipe">{escape(recipe.title)}</h1>', unsafe_allow_html=True)
        needed = [item for item in preview.lines if item.missing_quantity > 0]
        st.caption(f"{recipe.cook_minutes} мин · Порций: {people} · Дома есть {len(balances) - len(needed)} из {len(balances)} ингредиентов")
        complete = preview.catalogue_total is not None
        amount = preview.catalogue_total if complete else preview.catalogue_subtotal
        message = _budget_message(preview, budget)
        with st.container(key="estimate" if complete and amount <= budget else "over_limit"):
            st.metric("Оценка покупки" if complete else "Сумма известных позиций", f"{format_quantity(amount)} ₽")
            if complete:
                st.markdown(f'<div class="sg-balance">{message}</div>', unsafe_allow_html=True)
        if not complete:
            st.warning(message)
        if needed:
            st.markdown("".join(_purchase_row(item) for item in needed), unsafe_allow_html=True)
            dates = [i.catalogue_quote.offer.retrieved_at for i in needed if i.catalogue_quote]
            stamp = f" от {min(dates):%d.%m.%Y}" if dates else ""
            st.caption(f"Каталог ВкусВилла{stamp}. Часть масс рассчитана по справочнику. Проверьте наличие и аллергены.")
            st.download_button("Скачать список покупок", preview_csv(preview), "shopping.csv",
                               "text/csv", icon=":material/download:", type="primary", width="stretch")
    with st.expander("Ингредиенты и запасы"):
        if covered:
            st.caption("Для отмеченных продуктов учтено ровно столько, сколько нужно на выбранные порции.")
        for b in balances:
            unit = UNITS.get(b.unit, b.unit)
            st.write(f"{NAMES.get(b.ingredient_id,b.ingredient_id)} · нужно {format_quantity(b.required_quantity)} {unit}"
                     f" · дома {format_quantity(b.inventory_quantity)} {unit}")
    with st.expander("Как приготовить"):
        for n, step in enumerate(recipe.instructions, 1):
            st.write(f"{n}. {step}")
        st.link_button("Источник рецепта", recipe.source)
