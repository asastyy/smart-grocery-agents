"""Synthetic regression cases, not independent human evaluation labels."""
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from smart_grocery.retail.matching import match_product
from smart_grocery.retail.normalization import normalize_product
from smart_grocery.retail.preview import build_purchase_preview
from smart_grocery.schemas.foodcom import IngredientBalance

NOW = datetime(2026, 12, 11, tzinfo=timezone.utc)


@pytest.mark.parametrize('ingredient,title,status', [
    ('ground_beef', 'Фарш из говядины, 500 г', 'accepted'),
    ('ground_beef', 'Фарш из говядины "Постный", 360 г', 'accepted'),
    ('ground_beef', 'Фарш говяжий охлажденный', 'accepted'),
    ('ground_beef', 'Фарш из говядины и свинины', 'rejected'),
    ('ground_beef', 'Фарш из говядины и баранины', 'rejected'),
    ('ground_beef', 'Фарш из говядины и курицы', 'rejected'),
    ('ground_beef', 'Фарш из телятины', 'rejected'),
    ('ground_beef', 'Фарш из говядины с овощами', 'rejected'),
    ('ground_beef', 'Фарш из говядины с солью', 'review'),
    ('ground_beef', 'Котлеты: фарш из говядины', 'rejected'),
    ('olive_oil', 'Масло оливковое Extra Virgin, спрей, 200 мл', 'accepted'),
    ('olive_oil', 'Оливковое масло, 250 мл', 'accepted'),
    ('olive_oil', 'Масло оливковое с базиликом', 'review'),
    ('olive_oil', 'Масло оливковое и подсолнечное, смесь', 'rejected'),
    ('olive_oil', 'Тунец в оливковом масле', 'rejected'),
    ('olive_oil', 'Соус: масло оливковое', 'rejected'),
    ('rice', 'Смесь риса бурого и дикого (пакетики)', 'accepted'),
    ('rice', 'Смесь риса дикого и бурого, 400 г', 'accepted'),
    ('rice', 'Смесь риса бурого и дикого с приправой', 'review'),
    ('rice', 'Смесь риса и пшеницы', 'review'),
    ('rice', 'Рис Басмати с овощами "Бириани"', 'review'),
    ('rice', 'Рис с овощами готовый', 'rejected'),
    ('rice', 'Рис с грибами', 'review'),
    ('rice', 'Суп: рис с овощами', 'rejected'),
    ('rice', 'Каша из смеси риса бурого и дикого', 'rejected'),
    ('rice', 'Рисовая мука', 'rejected'),
    ('rice', 'Рис Жасмин, 500 г', 'accepted'),
    ('tomato', 'Томаты черри "Сладкие", 500 г', 'review'),
    ('tomato', 'Томаты черри "Сладкие", 250 г', 'review'),
    ('tomato', 'Томаты мини на ветке', 'review'),
    ('tomato', 'Помидоры черри', 'review'),
    ('tomato', 'Cherry tomatoes, 250 g', 'review'),
    ('tomato', 'Томаты сливка, 450 г', 'accepted'),
    ('tomato', 'Томаты черри маринованные', 'rejected'),
    ('tomato', 'Салат с томатами черри', 'rejected'),
])
def test_identity_rules_and_uncertainty(ingredient, title, status):
    assert match_product(ingredient, title).status == status


def raw_product(title, weight_unit='мл'):
    return {'id': 999999, 'name': title, 'unit': 'шт',
            'weight': {'value': 200, 'unit': weight_unit},
            'price': {'current': 300, 'currency': 'RUB'},
            'properties': [], 'url': 'https://example.com/product/999999'}


@pytest.mark.parametrize('title,weight_unit,expected_issue', [
    ('Масло оливковое, спрей', 'г', 'package_quantity_unverified'),
    ('Масло оливковое, спрей, 200 мл', 'мл', None),
    ('Масло оливковое, спрей, 200 мл', 'г', None),
])
def test_spray_identity_does_not_invent_mass_to_volume(title, weight_unit, expected_issue):
    offer, issue = normalize_product(raw_product(title, weight_unit), 'olive_oil', NOW)
    if expected_issue:
        assert offer is None and issue.code == expected_issue
    else:
        assert issue is None and offer.package_quantity == 200 and offer.package_unit == 'ml'
        assert offer.availability == 'unknown' and offer.allergens_status == 'unknown'


@pytest.mark.parametrize('ingredient,title', [
    ('tomato', 'Томаты черри, 500 г'),
    ('rice', 'Рис с овощами, 500 г'),
])
def test_review_candidates_cannot_enter_purchase_calculation(ingredient, title):
    offer, issue = normalize_product(raw_product(title, 'г'), ingredient, NOW)
    assert offer is None and issue.code == 'match_review'


def test_new_alias_reaches_quote_but_does_not_confirm_purchase():
    offer, issue = normalize_product(raw_product('Фарш из говядины, 200 г', 'г'), 'ground_beef', NOW)
    assert issue is None

    class Provider:
        def search_products(self, ingredient_id):
            assert ingredient_id == 'ground_beef'
            return [offer]

    balance = IngredientBalance(ingredient_id='ground_beef', unit='g',
                                required_quantity=350, inventory_quantity=0, unit_compatible=True)
    preview = build_purchase_preview([balance], Provider(), now=NOW)
    assert preview.lines[0].catalogue_quote.quote.package_count == 2
    assert preview.catalogue_total == Decimal('600')
    assert preview.confirmed_total is None
    assert 'availability_unknown' in preview.lines[0].catalogue_quote.blockers
    allergic = build_purchase_preview([balance], Provider(), now=NOW, allergies=('milk',))
    assert allergic.confirmed_total is None
    assert 'allergens_unknown' in allergic.lines[0].catalogue_quote.blockers
