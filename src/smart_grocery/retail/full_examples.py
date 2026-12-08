"""Bounded empty-stock examples; missing measurements never become guessed data."""
from datetime import datetime
import json
from pathlib import Path
import re

from smart_grocery.catalog.reviewed import load_reviewed_records, scale_recipe
from smart_grocery.retail.demo_data import demo_recipes
from smart_grocery.retail.control_variants import full_example_recipe, variant_record
from smart_grocery.retail.matching import clean_text, resolve_ingredient
from smart_grocery.retail.measurements import load_measurements
from smart_grocery.retail.equivalents import RecipeEquivalent, ReferenceEquivalent, REFERENCE_PATH
from smart_grocery.retail.normalization import normalize_product
from smart_grocery.retail.preview import build_purchase_preview
from smart_grocery.retail.scenarios import fingerprint
from smart_grocery.retail.snapshot import expanded_snapshot_provider
from smart_grocery.schemas.foodcom import IngredientBalance
from smart_grocery.tools.grocery_provider import ProviderUnavailable

ROOT = Path(__file__).resolve().parents[3]
CASE_IDS = ('ml_zucchini_pizza_boats', 'ml_skillet_mac_and_cheese')
CAPTURE = ROOT/'fixtures/retail/full_purchase_capture_2026-12-08.json'
# These are manually reviewed source identities, not arbitrary search results.
SOURCE_PRODUCTS = {'tomato_pasta_sauce': {'65085'},
                   'water': {'79663', '373', '107572'},
                   'zucchini': {'68894'}, 'salt': {'66801'},
                   'dry_wholegrain_spelt_elbows': {'99466'}, 'prepared_dijon_mustard': {'62717'}}


class FullExampleProvider:
    def __init__(self, recipe_id):
        self.base = expanded_snapshot_provider()
        self.recipe_id = recipe_id
        self.supplement = {key: [] for key in SOURCE_PRODUCTS}
        self.source_milk = []
        row = next(r for r in load_reviewed_records() if r['recipe_id']=='ml_skillet_mac_and_cheese')
        milk_source = next(i['source_text'] for i in row['ingredients'] if i['ingredient_id']=='milk')
        if '1% milk' not in milk_source:
            raise ValueError('Source no longer permits the 1% milk control variant')
        capture = json.loads(CAPTURE.read_text())
        for record in capture['records']:
            result = record['response']
            payload = result.get('structuredContent')
            if payload is None:
                payload = json.loads(result['content'][0]['text'])
            payload = payload.get('data', payload)
            items = payload.get('items', []) if record['tool']=='vkusvill_products_search' else [payload]
            date = datetime.fromisoformat(record['retrieved_at'])
            for raw in items:
                pid = str(raw.get('id'))
                for ingredient, ids in SOURCE_PRODUCTS.items():
                    if pid in ids:
                        offer, issue = normalize_product(raw, ingredient, date, preferred_unit='pcs' if ingredient=='zucchini' else None)
                        if offer is not None:
                            self.supplement[ingredient].append(offer)
                title = clean_text(raw.get('name', ''))
                if pid == '36862' and re.search(r'(?<![\d.,])1\s*%', title):
                    offer, issue = normalize_product(raw, 'milk', date)
                    if offer is not None:
                        self.source_milk.append(offer)
        for key, offers in self.supplement.items():
            self.supplement[key] = list({o.product_id: o for o in offers}.values())

    def search_products(self, ingredient_id):
        if ingredient_id == 'milk' and self.recipe_id == 'ml_skillet_mac_and_cheese':
            # This control case explicitly selects the 1% alternative in the source.
            return list({o.product_id: o for o in self.source_milk}.values())
        if ingredient_id in self.supplement:
            return list(self.supplement[ingredient_id])
        return self.base.search_products(ingredient_id)

    def close(self):
        self.base.close()


def full_example_provider(recipe_id):
    if recipe_id not in CASE_IDS:
        raise ValueError('Not a control example')
    return FullExampleProvider(recipe_id)


def full_example_choices(recipe_id, *, approved_variant=False):
    choices = (["Молоко 1%: явная альтернатива в исходном рецепте"] if recipe_id == "ml_skillet_mac_and_cheese" else
            ["Кабачки покупаются поштучно: 2 шт в упаковке; размер овощей не подтвержден, средняя масса не используется",
             "Выбран томатный соус для пасты с луком и чесноком; масса оценивается по соответствующей справке Health Canada"])

    if approved_variant:
        row = variant_record(recipe_id)
        choices += ['Отдельный вариант: ' + row['variant_id'], *row['choices']]
    return choices


def full_example_units(recipe_id):
    return {'zucchini': 'pcs'} if recipe_id == 'ml_zucchini_pizza_boats' else {}


def full_example_references(recipe_id, *, approved_variant=False):
    recipe = full_example_recipe(recipe_id, approved_variant=approved_variant)
    selections = ([{'ingredient_id': 'tomato_pasta_sauce', 'reference_id': 'cnf_tomato_onion_garlic_sauce'}]
                  if recipe_id == 'ml_zucchini_pizza_boats' else [])
    if approved_variant:
        selections += variant_record(recipe_id)['references']
    refs = {r['reference_id']: ReferenceEquivalent.model_validate(r) for r in json.loads(REFERENCE_PATH.read_text())}
    result = []
    for selected in selections:
        item = next(i for i in recipe.ingredients if i.ingredient_id == selected['ingredient_id'])
        result.append(RecipeEquivalent(recipe_id=recipe_id, ingredient_id=item.ingredient_id,
            recipe_source=recipe.source, source_quantity=item.quantity, source_unit=item.unit,
            form_evidence='Явный выбор контрольного варианта; ' + '; '.join(full_example_choices(recipe_id, approved_variant=approved_variant)),
            reference=refs[selected['reference_id']]))
    return result


def build_full_example(recipe_id, *, people=2, measurements=(), approved_variant=False):
    if recipe_id not in CASE_IDS:
        raise ValueError('Not a control example')
    recipe = full_example_recipe(recipe_id, approved_variant=approved_variant)
    # Validate provenance and the exact source anchor even for programmatic callers.
    measured = load_measurements(json.dumps([m.model_dump(mode='json') for m in measurements]).encode(), recipe)
    balances = [IngredientBalance(ingredient_id=i.ingredient_id, unit=i.unit,
        required_quantity=i.quantity, inventory_quantity=0) for i in scale_recipe(recipe, people)]
    provider = full_example_provider(recipe_id)
    try:
        preview = build_purchase_preview(balances, provider, recipe_id=recipe_id,
            measurements=measured, use_references=True, inventory_source='synthetic_demo_fixture',
            calculation_context='empty_stock_control_approved_variant' if approved_variant else 'empty_stock_control',
            source_choices=full_example_choices(recipe_id, approved_variant=approved_variant),
            retail_units=full_example_units(recipe_id), reference_overrides=full_example_references(recipe_id, approved_variant=approved_variant))
        offer_coverage = []
        for item in recipe.ingredients:
            try:
                offers = provider.search_products(resolve_ingredient(item.ingredient_id))
                status = 'saved_offers' if offers else 'no_reviewed_offer'
            except (ValueError, ProviderUnavailable):
                offers, status = [], 'no_saved_response'
            offer_coverage.append({'ingredient_id':item.ingredient_id, 'status':status,
                                   'catalogue_offer_count':len(offers), 'address_stock_confirmed':False})
    finally:
        provider.close()
    gaps = [{'ingredient_id':line.ingredient_id, 'quantity':str(line.required_quantity),
             'unit':line.unit, 'issues':line.issues} for line in preview.lines if not line.catalogue_quote]
    return {'recipe_id':recipe_id,'title':recipe.title,'people':people,'recipe_fingerprint':fingerprint(recipe),
            'variant_id':variant_record(recipe_id)['variant_id'] if approved_variant else None,
            'base_recipe_fingerprint':fingerprint(full_example_recipe(recipe_id)),
            'inventory_scenario':'empty_no_hidden_stock','all_ingredients_priced':preview.catalogue_total is not None,
            'cooking_tested':False,'source':recipe.source,
            'catalogue_total':str(preview.catalogue_total) if preview.catalogue_total is not None else None,
            'confirmed_total':str(preview.confirmed_total) if preview.confirmed_total is not None else None,
            'uses_reference_equivalents':preview.uses_reference_equivalents,
            'source_choices':preview.source_choices,
            'gaps':gaps,'offer_coverage':offer_coverage,'preview':preview}


def measurement_template(recipe_id, *, approved_variant=False):
    if recipe_id not in CASE_IDS:
        raise ValueError('Not a control example')
    recipe = full_example_recipe(recipe_id, approved_variant=approved_variant)
    needs = {'ml_zucchini_pizza_boats': ('parmesan',),
             'ml_skillet_mac_and_cheese': ('dry_macaroni','mustard_powder')}
    return {'recipe_id':recipe_id,'recipe_fingerprint':fingerprint(recipe),
            'source':recipe.source,'source_servings':str(recipe.servings),
            'status':'reference_estimates_not_actual_measurements' if approved_variant else 'awaiting_real_measurements_not_an_import_file',
            'variant_id':variant_record(recipe_id)['variant_id'] if approved_variant else None,
            'measurements':[{'ingredient_id':i.ingredient_id,'source_quantity':str(i.quantity),
                'source_unit':i.unit,'target_quantity_g':None,'evidence':None,'measured_at':None,
                'purchase_form_confirmed':False} for i in recipe.ingredients if not approved_variant and i.ingredient_id in needs[recipe_id]]}
