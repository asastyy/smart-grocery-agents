from ui_helpers import navigate
"""Regression checks for the portable purchase result and empty-price states."""
import csv
from datetime import datetime, timezone
from decimal import Decimal
import io

import pytest
from streamlit.testing.v1 import AppTest

from smart_grocery.retail.export import preview_csv, preview_rows
from smart_grocery.retail.models import RetailOffer
from smart_grocery.retail.preview import PurchasePreview, build_purchase_preview
from smart_grocery.schemas.foodcom import IngredientBalance

NOW = datetime(2026, 12, 8, 10, tzinfo=timezone.utc)


class Provider:
    def __init__(self, price=None):
        self.price = price
    def search_products(self, key):
        if self.price is None:
            return []
        return [RetailOffer(retailer='synthetic_test', product_id='test_milk', ingredient_id=key,
            title='Тестовое молоко', package_quantity=Decimal('400.000'), package_unit='ml',
            price=self.price, currency='RUB', retrieved_at=NOW, availability='unknown',
            package_source='synthetic_package', price_source='synthetic_price')]
    def close(self):
        pass


def balance(inventory=0):
    return IngredientBalance(ingredient_id='milk', unit='ml', required_quantity=600, inventory_quantity=inventory)


def test_portable_csv_retains_units_identity_and_demo_provenance():
    result = build_purchase_preview([balance()], Provider(120), now=NOW,
        recipe_id='example_recipe', inventory_source='synthetic_demo_fixture')
    row = next(csv.DictReader(io.StringIO(preview_csv(result).decode('utf-8-sig')), delimiter=';'))
    assert row['product_id'] == 'test_milk' and row['Магазин'] == 'synthetic_test'
    assert row['Размер упаковки'] == '400' and row['Единица упаковки'] == 'мл'
    assert row['Источник цены'] == 'synthetic_price'
    assert row['Источник размера упаковки'] == 'synthetic_package'
    assert row['Наличие'] == row['Область проверки наличия'] == 'unknown'
    assert row['recipe_id'] == 'example_recipe' and 'Учебный пример' in row['Происхождение запасов']
    assert row['Дата расчета UTC'] == NOW.isoformat()
    assert row['Подтвержденная стоимость'] == ''
    assert PurchasePreview.model_validate_json(result.model_dump_json()) == result


def test_legacy_json_and_unspecified_inventory_do_not_claim_user_confirmation():
    result = build_purchase_preview([balance()], Provider(), now=NOW)
    raw = result.model_dump(mode='json')
    raw.pop('inventory_source'); raw.pop('recipe_id')
    parsed = PurchasePreview.model_validate(raw)
    row = preview_rows(parsed)[0]
    assert parsed.inventory_source == 'unknown' and parsed.recipe_id is None
    assert 'не указано' in row['Происхождение запасов']
    assert row['Цена упаковки'] is None and row['Каталожная оценка'] is None
    assert row['Единица упаковки'] is None and row['product_id'] is None


def render_single_purchase():
    import streamlit as st
    from smart_grocery.retail.preview_ui import render_purchase_preview
    from smart_grocery.schemas.foodcom import IngredientBalance
    source = st.selectbox('Источник', ['manual_input', 'synthetic_demo_fixture'], key='stock_source')
    amount = st.number_input('Запасы', value=0, min_value=0, key='stock_amount')
    render_purchase_preview([IngredientBalance(ingredient_id='milk', unit='ml',
        required_quantity=600, inventory_quantity=amount)], key='test_purchase', inventory_source=source)


@pytest.mark.parametrize('price', [None, Decimal('0'), Decimal('120')])
def test_ui_distinguishes_no_price_from_free_or_stock_covered_purchase(monkeypatch, price):
    import httpx
    import smart_grocery.retail.preview_ui as ui
    monkeypatch.setattr(ui, 'expanded_snapshot_provider', lambda: Provider(price))
    monkeypatch.setattr(httpx.Client, 'send', lambda *a, **k: pytest.fail('Offline check used network'))
    app = AppTest.from_function(render_single_purchase).run()
    assert not app.exception
    messages = '\n'.join(item.value for item in app.markdown)
    if price is None:
        assert 'Каталожная сумма известных строк: нет данных' in messages
        assert 'сумма известных строк: 0.00' not in messages
    else:
        assert f'Оценка всей покупки по каталогу: {price * 2:.2f}' in messages
        assert 'Каталожная сумма известных строк: нет данных' not in messages
    details = app.dataframe[1].value
    assert 'Проверка' in details and 'Единица упаковки' in details
    if price is None:
        assert 'предложений нет' in details.iloc[0]['Проверка']
    app.selectbox(key='stock_source').set_value('synthetic_demo_fixture').run()
    assert app.session_state['test_purchase_cache']['preview'].inventory_source == 'synthetic_demo_fixture'
    app.number_input(key='stock_amount').set_value(1000).run()
    assert not app.exception
    assert app.session_state['test_purchase_cache']['preview'].catalogue_total == 0
    assert any('Оценка всей покупки по каталогу: 0.00' in item.value for item in app.markdown)


def test_recipe_example_and_clear_propagate_inventory_origin_to_export(monkeypatch):
    from pathlib import Path
    import httpx
    monkeypatch.setenv('MOCK_LLM', 'true')
    monkeypatch.setattr(httpx.Client, 'send', lambda *a, **k: pytest.fail('Offline check used network'))
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / 'app.py', default_timeout=30).run()
    navigate(app, 'Товары магазинов')
    app.selectbox(key='retail_recipe').set_value('ml_one_pan_spaghetti').run()
    app.button(key='retail_load_example').click().run()
    assert not app.exception
    preview = app.session_state['recipe_purchase_cache']['preview']
    assert preview.inventory_source == 'synthetic_demo_fixture' and preview.recipe_id == 'ml_one_pan_spaghetti'
    assert 'Учебный пример' in preview_csv(preview).decode('utf-8-sig')
    app.button(key='retail_clear_stock').click().run()
    assert not app.exception
    assert app.session_state['recipe_purchase_cache']['preview'].inventory_source == 'manual_input'
