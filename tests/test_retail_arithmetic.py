"""Boundary arithmetic must cover demand and must not duplicate identity aliases."""
from datetime import datetime, timezone
from decimal import Decimal, localcontext
from fractions import Fraction

import pytest

from smart_grocery.retail.models import RetailOffer
from smart_grocery.retail.preview import build_purchase_preview
from smart_grocery.retail.purchasing import quote_packages
from smart_grocery.schemas.foodcom import IngredientBalance


def offer():
    return RetailOffer(retailer='synthetic_test', product_id='test', ingredient_id='rice',
        title='Тестовая упаковка риса', package_quantity=Decimal('600'), package_unit='g',
        price=Decimal('100.01'), currency='RUB', retrieved_at=datetime.now(timezone.utc),
        price_source='synthetic', package_source='synthetic')


@pytest.mark.parametrize('amount,expected_count', [
    ('600.00000000000000000000000001', 2),
    ('1200.0000000000000000000000001', 3),
    ('599.99999999999999999999999999', 1),
    ('600', 1),
    ('0.00000000000000000000000001', 1),
])
@pytest.mark.parametrize('precision', [6, 28])
def test_exact_cover_and_minimal_count_at_package_boundaries(amount, expected_count, precision):
    product = offer()
    with localcontext() as context:
        context.prec = precision
        result = quote_packages(product, amount)
    required = Fraction(Decimal(amount))
    package = Fraction(product.package_quantity)
    assert result.package_count == expected_count
    assert Fraction(result.purchased_quantity) == expected_count * package
    assert Fraction(result.purchased_quantity) >= required
    assert (expected_count - 1) * package < required
    assert Fraction(result.surplus_quantity) == expected_count * package - required
    assert Fraction(result.total) == expected_count * Fraction(product.price)


def test_reviewed_aliases_require_one_aggregated_need_instead_of_two_purchases():
    class Provider:
        def search_products(self, key):
            return [offer()]
    balances = [IngredientBalance(ingredient_id=key, unit='g', required_quantity=300, inventory_quantity=0)
                for key in ('rice', 'dry_rice')]
    with pytest.raises(ValueError, match='including reviewed aliases'):
        build_purchase_preview(balances, Provider())


def render_overlapping_needs():
    from smart_grocery.retail.preview_ui import render_purchase_preview
    from smart_grocery.schemas.foodcom import IngredientBalance
    render_purchase_preview([IngredientBalance(ingredient_id=key, unit='g',
        required_quantity=300, inventory_quantity=0) for key in ('rice', 'dry_rice')], key='overlap')


def test_duplicate_identity_in_ui_stops_quote_without_exception_or_old_export(monkeypatch):
    from streamlit.testing.v1 import AppTest
    import smart_grocery.retail.preview_ui as ui
    class Provider:
        def __init__(self):self.closed = False
        def search_products(self, key):return [offer()]
        def close(self):self.closed = True
    provider = Provider()
    monkeypatch.setattr(ui, 'expanded_snapshot_provider', lambda: provider)
    app = AppTest.from_function(render_overlapping_needs).run()
    assert not app.exception and provider.closed
    assert any('Один продукт указан несколько раз' in item.value for item in app.error)
    assert not app.download_button
