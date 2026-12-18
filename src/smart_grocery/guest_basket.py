"""Guest purchase preview based on a single audited scenario."""
from html import escape

import streamlit as st

from smart_grocery.catalog.reviewed_ui import NAMES
from smart_grocery.formatting import format_quantity
from smart_grocery.retail.export import ISSUES, preview_csv, UNITS
from smart_grocery.retail.preview import build_purchase_preview
from smart_grocery.retail.scenarios import load_scenarios, scenario_balances
from smart_grocery.retail.snapshot import expanded_snapshot_provider

from smart_grocery.welcome import DISH, change_example, featured_recipe, instructions, limits, photo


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
        if offer.package_unit == "g" and offer.package_quantity == 1000:
            pack = "1 кг"
        detail = f"{quote.package_count} × {pack} · нужно докупить {missing}"
        price = f"{format_quantity(quote.total)} ₽"
    else:
        reason = next((ISSUES[key] for key in item.issues if key in ISSUES), "Уточните товар")
        detail = f"Не хватает {missing} · {reason}"
        price = "Нет цены"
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
    st.button("На главную", type="tertiary", key="guest_back", on_click=change_example, args=(False,), icon=":material/arrow_back:")
    case = next(c for c in load_scenarios() if c["recipe_id"] == DISH)
    recipe = featured_recipe()
    left, right = st.columns([1, 1.24], gap="large")
    summary = right.container(key="summary")
    with left, st.container(key="sample_controls"):
        photo()
        people, budget = limits()
        stocked = st.toggle("Запасы из примера", value=True, key="sample_stock")
        balances = scenario_balances(case, empty=not stocked, people=people)
        missing = {b.ingredient_id: b for b in balances if b.missing_quantity}
        choices = sorted(missing, key=lambda key: key != "sugar")
        covered = st.pills("Уже есть дома", choices, selection_mode="multi",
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
    with summary:
        st.markdown('<h1 class="sg-recipe">Список покупок</h1>', unsafe_allow_html=True)
        needed = [item for item in preview.lines if item.missing_quantity > 0]
        st.caption(f"Спагетти с мясным соусом · Дома есть {len(balances) - len(needed)} из {len(balances)} ингредиентов")
        complete = preview.catalogue_total is not None
        amount = preview.catalogue_total if complete else preview.catalogue_subtotal
        message = _budget_message(preview, budget)
        with st.container(key="estimate" if complete and amount <= budget else "over_limit",
                          horizontal=True, vertical_alignment="center"):
            st.metric("По ценам каталога" if complete else "Сумма известных позиций",
                      f"{format_quantity(amount)} ₽", width="content")
            if complete:
                st.markdown(f'<div class="sg-balance">{message}</div>', unsafe_allow_html=True)
        if not complete:
            st.warning(message)
    with right, st.container(key="basket"):
        if needed:
            st.markdown("".join(_purchase_row(item) for item in needed), unsafe_allow_html=True)
            dates = [i.catalogue_quote.offer.retrieved_at for i in needed if i.catalogue_quote]
            stamp = f" от {min(dates):%d.%m.%Y}" if dates else ""
            st.caption(f"ВкусВилл{stamp} · Вес примерный. Наличие и аллергены не подтверждены.")
            st.download_button("Скачать список покупок", preview_csv(preview), "shopping.csv",
                               "text/csv", icon=":material/download:", type="primary", width="stretch", on_click="ignore")
    with left:
        instructions(recipe)
    with right, st.expander("Ингредиенты и запасы"):
        if covered:
            st.caption("Для отмеченных продуктов учтено ровно столько, сколько нужно на выбранные порции.")
        for b in balances:
            unit = UNITS.get(b.unit, b.unit)
            st.write(f"{NAMES.get(b.ingredient_id,b.ingredient_id)} · нужно {format_quantity(b.required_quantity)} {unit}"
                     f" · дома {format_quantity(b.inventory_quantity)} {unit}")
