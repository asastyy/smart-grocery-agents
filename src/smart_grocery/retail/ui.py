"""Catalogue research UI; never calls checkout or selects unknown stock as safe."""
import os

import streamlit as st

from smart_grocery.retail.matching import SPECS
from smart_grocery.retail.mcp import MCPClient
from smart_grocery.retail.purchasing import eligibility_reasons, quote_packages
from smart_grocery.retail.snapshot import expanded_snapshot_provider as snapshot_provider
from smart_grocery.retail.vkusvill import VkusVillProvider
from smart_grocery.tools.grocery_provider import ProviderUnavailable


LABELS = {"rice": "Рис", "egg": "Куриные яйца", "chicken_breast": "Куриная грудка",
          "milk": "Молоко", "tomato": "Помидоры", "olive_oil": "Оливковое масло"}
LABELS.update({"ground_beef": "Говяжий фарш", "dry_spaghetti": "Сухие спагетти", "parmesan": "Пармезан", "cheddar": "Чеддер", "butter": "Сливочное масло", "firm_tofu": "Твердый тофу", "vegetable_oil": "Подсолнечное масло", "mozzarella": "Моцарелла"})
UNITS = {"g": "г", "ml": "мл", "pcs": "шт."}
REASONS = {"availability_unknown": "Наличие по адресу неизвестно", "allergens_unknown": "Аллергены не подтверждены",
           "stale_or_future_offer": "Нужно обновить предложение", "out_of_stock": "Нет в наличии",
           "allergen_conflict": "Содержит исключенный аллерген", "unknown_price": "Нет подтвержденной цены",
           "unit_mismatch": "Несовместимые единицы", "currency_mismatch": "Другая валюта"}


def render_retail_demo():
    st.subheader("Цены ВкусВилла")
    product, quantity = st.columns([2, 1])
    ingredient = product.selectbox("Ингредиент", list(SPECS), format_func=lambda k: LABELS.get(k, SPECS[k].query.capitalize()), key="retail_ingredient")
    unit = SPECS[ingredient].unit
    amount = quantity.number_input(f"Нужно докупить, {UNITS[unit]}", min_value=1.0,
                             value=4.0 if unit == "pcs" else 600.0, key=f"retail_amount_{unit}")
    with st.container(horizontal=True, vertical_alignment="center"):
        peanut = st.checkbox("Исключить арахис", value=True, key="retail_peanut")
        live = st.button("Обновить предложения ВкусВилла", key="retail_refresh", icon=":material/refresh:", type="tertiary")
    if live:
        provider = VkusVillProvider(MCPClient(token=os.getenv("VKUSVILL_ACCESS_TOKEN")), enrich_details=True, search_limit=10)
        try:
            with st.spinner("Получаем предложения…"):
                found = provider.search_products(ingredient)
            st.session_state.retail_current = {"ingredient": ingredient, "offers": found,
                                               "issues": provider.issues, "mode": "live"}
        except ProviderUnavailable:
            st.error("Каталог сейчас недоступен. Сохраненный снимок остается доступен.")
        finally:
            provider.close()
    current = st.session_state.get("retail_current")
    if not current or current["ingredient"] != ingredient:
        provider = snapshot_provider()
        try:
            found = provider.search_products(ingredient)
        except ProviderUnavailable:
            found = []
        current = {"offers": found, "issues": provider.issues, "mode": "snapshot"}
    offers = current["offers"]
    if offers:
        timestamp = min(offer.retrieved_at for offer in offers)
        st.caption(f"{'Свежий запрос' if current['mode'] == 'live' else 'Сохраненный снимок'} · {timestamp:%d.%m.%Y %H:%M} UTC")

    if not offers:
        st.info("В этом снимке нет товаров с подтвержденным размером подходящей упаковки.")
    rows, export = [], []
    conflicts = []
    for offer in offers:
        blockers = eligibility_reasons(offer, unit=unit, currency="RUB", allergies=("peanut",) if peanut else ())
        if any(code not in {"availability_unknown", "allergens_unknown", "stale_or_future_offer"} for code in blockers):
            conflicts.append(offer.title + " — " + ", ".join(REASONS.get(code, code) for code in blockers))
        quote = quote_packages(offer, str(amount)) if offer.price is not None else None
        rows.append({"Товар": offer.title, "Упаковка": f"{offer.package_quantity.normalize():f} {UNITS[offer.package_unit]}",
                     "Цена, ₽": float(offer.price) if offer.price is not None else None,
                     "Упаковок": quote.package_count if quote else None,
                     "Купить": f"{quote.purchased_quantity.normalize():f} {UNITS[unit]}" if quote else None,
                     "Остаток": f"{quote.surplus_quantity.normalize():f} {UNITS[unit]}" if quote else None,
                     "Оценка, ₽": float(quote.total) if quote else None,
                     "Проверка": "; ".join(REASONS.get(reason, reason) for reason in blockers) or "Условия проверены",
                     "Карточка": str(offer.url) if offer.url else None})
        export.append({"offer": offer.model_dump(mode="json"), "quote": quote.model_dump(mode="json") if quote else None,
                       "selection_blockers": blockers})
    if rows:
        for conflict in conflicts:
            st.warning(conflict)
        st.dataframe(rows, hide_index=True, column_order=("Товар", "Упаковка", "Цена, ₽", "Упаковок", "Оценка, ₽", "Остаток", "Карточка"), column_config={"Карточка": st.column_config.LinkColumn("Карточка", display_text="Открыть"),
                         "Упаковок": st.column_config.NumberColumn("Упаковок", format="%d")})
        import json
        st.caption("Цены за упаковку · Наличие по адресу и аллергены не подтверждены")
        with st.expander("Условия подбора"):
            for row in rows:
                st.write(row['Товар'] + ' — ' + row['Проверка'])
        st.download_button("Скачать сравнение", json.dumps(export, ensure_ascii=False, indent=2),
                           file_name="retail-quotes.json", mime="application/json", key="retail_download")
    if current["issues"]:
        with st.expander("Неоднозначные предложения"):
            issue_labels = {"variable_weight_price_not_package": "Цена за вес — фиксированная упаковка неизвестна",
                            "package_quantity_unverified": "Размер упаковки в нужных единицах неизвестен",
                            "match_rejected": "Товар отличается по составу или форме", "match_review": "Нужно подтвердить соответствие"}
            for issue in current["issues"]:
                st.write(f"SKU {issue.product_id} · {issue_labels.get(issue.code, issue.code)}")

    from smart_grocery.retail.demo_ui import render_recipe_purchase_demo
    with st.expander('Покупки по рецепту'):
        render_recipe_purchase_demo()
