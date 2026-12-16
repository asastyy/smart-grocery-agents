"""Guest example, isolated from saved households and live providers."""
from html import escape
from pathlib import Path

import streamlit as st

from smart_grocery.catalog.reviewed_ui import NAMES
from smart_grocery.formatting import format_quantity
from smart_grocery.retail.demo_data import demo_recipes
from smart_grocery.retail.export import preview_csv, UNITS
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


def render_example():
    st.button("На главную", on_click=change_example, args=(False,), icon=":material/arrow_back:")
    case = next(c for c in load_scenarios() if c["recipe_id"] == DISH)
    recipe = next(r for r in demo_recipes() if r.recipe_id == DISH)
    left, right = st.columns([1, 1.25], gap="large")
    with left, st.container(key="sample_controls"):
        photo()

        people = st.radio("Порции", [1, 2, 3, 4], index=1, horizontal=True, key="sample_people")
        stocked = st.toggle("Учесть домашние запасы", value=True, key="sample_stock")
    balances = scenario_balances(case, empty=not stocked, people=people)
    provider = expanded_snapshot_provider()
    try:
        preview = build_purchase_preview(
            balances, provider, recipe_id=DISH, use_references=True,
            inventory_source="synthetic_demo_fixture",
        )
    finally:
        provider.close()
    with right:
        st.markdown(f'<h1 class="sg-recipe">{escape(recipe.title)}</h1>', unsafe_allow_html=True)
        st.caption(f"{recipe.cook_minutes} мин · Порций: {people} · ВкусВилл")
        needed = [item for item in preview.lines if item.missing_quantity > 0]
        complete = preview.catalogue_total is not None
        amount = preview.catalogue_total if complete else preview.catalogue_subtotal
        st.metric("Оценка покупки" if complete else "Сумма известных позиций", f"{format_quantity(amount)} ₽")
        if not complete:
            st.warning("Сумма неполная. Для части ингредиентов нужно уточнить товар или количество.")
        for item in needed:
            quote = item.catalogue_quote.quote if item.catalogue_quote else None
            name = escape(NAMES.get(item.ingredient_id, item.ingredient_id))
            detail = f"{format_quantity(item.missing_quantity)} {UNITS.get(item.unit, item.unit)}"
            price = f"{quote.package_count} уп. · {format_quantity(quote.total)} ₽" if quote else "Уточнить"
            st.markdown(f'<div class="sg-row"><span>{name} <small>{escape(detail)}</small></span>'
                        f'<strong>{price}</strong></div>', unsafe_allow_html=True)
        dates = [i.catalogue_quote.offer.retrieved_at for i in needed if i.catalogue_quote]
        stamp = f" от {min(dates):%d.%m.%Y}" if dates else ""
        st.caption(f"Цены из каталога{stamp}. Часть масс рассчитана по справочнику. Проверьте наличие и аллергены.")
        st.download_button("Скачать список покупок", preview_csv(preview), "shopping.csv", "text/csv", icon=":material/download:", type="primary", width="stretch")
    with st.expander("Ингредиенты и запасы"):
        for b in balances:
            unit = UNITS.get(b.unit, b.unit)
            st.write(f"{NAMES.get(b.ingredient_id,b.ingredient_id)} · нужно {format_quantity(b.required_quantity)} {unit}"
                     f" · дома {format_quantity(b.inventory_quantity)} {unit}")
    with st.expander("Как приготовить"):
        for n, step in enumerate(recipe.instructions, 1):
            st.write(f"{n}. {step}")
        st.link_button("Источник рецепта", recipe.source)
