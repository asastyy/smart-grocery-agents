from datetime import datetime, timezone
from decimal import Decimal

import pytest

from smart_grocery.retail.normalization import normalize_product
from smart_grocery.retail.preview import build_purchase_preview
from smart_grocery.retail.full_examples import build_full_example
from smart_grocery.schemas.foodcom import IngredientBalance

NOW=datetime.now(timezone.utc)


def raw(name='Кабачки, 2 шт'):
    return {'id':68894,'name':name,'unit':'шт','weight':{'value':0.6,'unit':'кг'},
            'price':{'current':358,'currency':'RUB'}}


def test_explicit_count_never_becomes_average_gram_mass():
    assert normalize_product(raw(),'zucchini',NOW)[0] is None
    product,issue=normalize_product(raw(),'zucchini',NOW,preferred_unit='pcs')
    assert issue is None and product.package_quantity==2 and product.package_unit=='pcs'
    assert product.package_source=='title' and 'produce_size_unverified' in product.warnings
    assert normalize_product(raw('Кабачки'),'zucchini',NOW,preferred_unit='pcs')[0] is None
    assert normalize_product(raw(),'zucchini',NOW,preferred_unit='ml')[0] is None


def test_count_quote_covers_pieces_and_does_not_confirm_size_or_delivery():
    product,_=normalize_product(raw(),'zucchini',NOW,preferred_unit='pcs')
    product=product.model_copy(update={'availability':'in_stock','allergens_status':'confirmed','allergens':[]})
    class Provider:
        def search_products(self,key):return [product]
    preview=build_purchase_preview([IngredientBalance(ingredient_id='zucchini',unit='pcs',
        required_quantity=3,inventory_quantity=0)],Provider(),now=NOW,retail_units={'zucchini':'pcs'})
    assert preview.catalogue_total==716 and preview.confirmed_total is None
    quote=preview.lines[0].catalogue_quote
    assert quote.quote.package_count==2 and quote.quote.purchased_quantity==4
    assert quote.quote.surplus_quantity==1
    assert 'produce_size_unverified' in quote.blockers


def test_dimension_override_cannot_turn_volume_into_count():
    with pytest.raises(ValueError,match='cannot invent'):
        build_purchase_preview([IngredientBalance(ingredient_id='zucchini',unit='ml',
            required_quantity=100,inventory_quantity=0)],None,retail_units={'zucchini':'pcs'})


def test_new_control_quotes_known_count_sauce_and_fine_salt_without_measurements():
    boats=build_full_example('ml_zucchini_pizza_boats')
    assert {x['ingredient_id'] for x in boats['gaps']}=={'parmesan'}
    zucchini=next(line for line in boats['preview'].lines if line.ingredient_id=='zucchini')
    assert zucchini.catalogue_quote.offer.product_id=='68894' and zucchini.retail_unit=='pcs'
    sauce=next(line for line in boats['preview'].lines if line.ingredient_id=='tomato_pasta_sauce')
    assert sauce.catalogue_quote.offer.product_id=='65085'
    assert 'cnf-fce/serving-portion?id=6322' in str(sauce.reference_equivalent.reference.source)
    mac=build_full_example('ml_skillet_mac_and_cheese')
    salt=next(line for line in mac['preview'].lines if line.ingredient_id=='salt')
    assert salt.catalogue_quote.offer.product_id=='66801' and salt.measurement is None
    assert mac['preview'].confirmed_total is None and not mac['all_ingredients_priced']


def test_reference_override_is_recipe_scoped_and_keeps_measurement_priority():
    from smart_grocery.retail.full_examples import full_example_references,full_example_provider
    from smart_grocery.retail.measurements import KitchenMeasurement
    from datetime import timedelta
    reference=full_example_references('ml_zucchini_pizza_boats')[0]
    need=IngredientBalance(ingredient_id='tomato_pasta_sauce',unit='ml',required_quantity=100,inventory_quantity=0)
    with pytest.raises(ValueError,match='scope'):
        build_purchase_preview([need],None,recipe_id='different_recipe',reference_overrides=[reference])
    measurement=KitchenMeasurement(recipe_id='ml_zucchini_pizza_boats',ingredient_id='tomato_pasta_sauce',
        source_quantity=reference.source_quantity,source_unit='ml',target_quantity=150,target_unit='g',
        evidence='SYNTHETIC TEST: measured mass, not a real kitchen weighing',
        measured_at=NOW-timedelta(seconds=1),purchase_form_confirmed=True)
    provider=full_example_provider('ml_zucchini_pizza_boats')
    try:
        result=build_purchase_preview([need],provider,recipe_id='ml_zucchini_pizza_boats',
            use_references=True,reference_overrides=[reference],measurements=[measurement])
    finally:provider.close()
    assert result.lines[0].measurement is not None and result.lines[0].reference_equivalent is None


def test_iodized_salt_is_not_mistaken_for_bath_salt():
    from smart_grocery.retail.matching import match_product
    assert match_product('salt', 'Соль йодированная сорт экстра').status == 'accepted'
    assert match_product('salt', 'Соль морская для ванн').status == 'rejected'
