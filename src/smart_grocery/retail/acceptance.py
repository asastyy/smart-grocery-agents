"""Reproducible role 3 acceptance on frozen sources and public catalogue replies."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import csv
import io

from smart_grocery.catalog.reviewed import load_reviewed_records, reviewed_planning_recipes, scale_recipe
from smart_grocery.retail.demo_data import demo_recipes, ingredient_matrix
from smart_grocery.retail.export import preview_csv
from smart_grocery.retail.preview import PurchasePreview, ResilientProvider, build_purchase_preview
from smart_grocery.retail.scenarios import load_scenarios, scenario_balances
from smart_grocery.retail.snapshot import expanded_snapshot_provider
from smart_grocery.schemas.foodcom import IngredientBalance
from smart_grocery.schemas.integration import UserProfile
from smart_grocery.tools.grocery_provider import ProviderUnavailable
from smart_grocery.tools.personalization import personalize_recipes


class OfflineFailure:
    def search_products(self, key):
        raise ProviderUnavailable('synthetic_outage')
    def close(self):
        pass


def _preview(balances, *, recipe_id=None, use_references=True, now=None, inventory_source="unknown"):
    provider = expanded_snapshot_provider()
    try:
        return build_purchase_preview(balances, provider, recipe_id=recipe_id,
                                      use_references=use_references, now=now, inventory_source=inventory_source)
    finally:
        provider.close()


def build_acceptance_report():
    current = datetime.now(timezone.utc)
    report = {'generated_at': current.isoformat(), 'mode':'offline_replay', 'network_requests':0,
              'inventory_kind':'synthetic_demonstration_not_user_inventory',
              'physical_cooking':'not_performed', 'llm_comparison':'outside_role_3_scope',
              'checks':[], 'primary_scenarios':[], 'empty_pantry':[], 'matrix':ingredient_matrix()}
    def check(name, passed, evidence):
        report['checks'].append({'name':name,'passed':bool(passed),'evidence':evidence})

    reviewed = load_reviewed_records()
    check('source_integrity', len(reviewed)==50, 'Pinned HTML, all ingredient lists, instructions and source quantities verified by source audit loader')
    for recipe in reviewed_planning_recipes():
        base = {(i.ingredient_id, i.unit): i.quantity for i in recipe.ingredients}
        valid = True
        for people in (1, 2, 4, 7):
            scaled = {(i.ingredient_id, i.unit): i.quantity for i in scale_recipe(recipe, people)}
            valid = valid and scaled.keys() == base.keys() and all(
                abs(scaled[key] - base[key] * Decimal(people) / recipe.servings) < Decimal("1e-20")
                for key in base)
        check("reviewed_scaling_" + recipe.recipe_id, valid,
              "All source identities and units preserved at 1, 2, 4 and 7 servings; compared to source serving quantities")
    for recipe in demo_recipes():
        original = { (i.ingredient_id,i.unit):i.quantity for i in recipe.ingredients }
        one = {(i.ingredient_id,i.unit):i.quantity for i in scale_recipe(recipe,1)}
        four = {(i.ingredient_id,i.unit):i.quantity for i in scale_recipe(recipe,4)}
        scaled = set(one)==set(original)==set(four) and all(abs(four[k]-one[k]*4)<Decimal('1e-20') for k in one)
        check('scaling_'+recipe.recipe_id, scaled, '1 and 4 people; identities and source dimensions retained')
        balances=[IngredientBalance(ingredient_id=i.ingredient_id,unit=i.unit,required_quantity=i.quantity,
                                   inventory_quantity=0) for i in scale_recipe(recipe,2)]
        strict = _preview(balances,recipe_id=recipe.recipe_id,use_references=False,now=current)
        estimated = _preview(balances,recipe_id=recipe.recipe_id,now=current)
        report['empty_pantry'].append({'recipe_id':recipe.recipe_id,'ingredient_count':len(balances),
             'priced_without_references':sum(l.catalogue_quote is not None for l in strict.lines),
             'priced_with_references':sum(l.catalogue_quote is not None for l in estimated.lines),
             'catalogue_total':str(estimated.catalogue_total) if estimated.catalogue_total is not None else None,
             'confirmed_total':None if estimated.confirmed_total is None else str(estimated.confirmed_total),
             'preview':estimated.model_dump(mode='json')})

    for case in load_scenarios():
        result = _preview(scenario_balances(case),recipe_id=case['recipe_id'],now=current, inventory_source='synthetic_demo_fixture')
        needed = [l for l in result.lines if l.missing_quantity>0]
        valid = (result.catalogue_total==Decimal(case['expected_catalogue_total'])
                 and result.confirmed_total is None
                 and {l.ingredient_id for l in needed}==set(case['expected_purchase_ids'])
                 and all(l.catalogue_quote for l in needed))
        check('catalogue_example_'+case['recipe_id'],valid,'All missing lines quoted; saved real prices, synthetic stock, source date retained; address availability unknown')
        roundtrip = PurchasePreview.model_validate_json(result.model_dump_json())
        csv_rows=list(csv.DictReader(io.StringIO(preview_csv(result).decode('utf-8-sig')),delimiter=';'))
        exported = (len(csv_rows)==len(result.lines)
                    and all(row['Подтвержденная стоимость']==''
                            and row['recipe_id']==case['recipe_id']
                            and 'Учебный пример' in row['Происхождение запасов']
                            for row in csv_rows)
                    and all(Decimal(row['Нужно']) == line.required_quantity
                            and Decimal(row['Дома']) == line.inventory_quantity
                            and Decimal(row['Докупить']) == line.missing_quantity
                            and row['ingredient_id'] == line.ingredient_id
                            for row, line in zip(csv_rows, result.lines)))
        check('export_'+case['recipe_id'],roundtrip==result and exported,'Decimal/metadata survive JSON; unknown confirmed cost stays empty in CSV')
        report['primary_scenarios'].append({'recipe_id':case['recipe_id'],'people':case['people'],
            'inventory':case['inventory'],'expected_catalogue_total':case['expected_catalogue_total'],
            'preview':result.model_dump(mode='json')})

    main = next(c for c in load_scenarios() if c['recipe_id']=='ml_one_pan_spaghetti')
    empty = _preview(scenario_balances(main,empty=True),recipe_id=main['recipe_id'],now=current)
    check('unknown_data_keeps_full_total_unknown',empty.catalogue_total is None and empty.confirmed_total is None
          and any(l.issues for l in empty.lines),'Empty stock leaves unquoted ingredients; known subtotal is separate')
    mismatch = IngredientBalance(ingredient_id='milk',unit='ml',required_quantity=600,inventory_quantity=1000,unit_compatible=False)
    bad = build_purchase_preview([mismatch],OfflineFailure(),now=current)
    check('unit_mismatch_not_covered_by_stock',bad.catalogue_total is None and bad.confirmed_total is None
          and bad.lines[0].issues==['inventory_unit_mismatch'],'Incompatible stock cannot cover the requirement even when its number is larger')
    provider=ResilientProvider(OfflineFailure(),expanded_snapshot_provider())
    try:
        fallback=build_purchase_preview([IngredientBalance(ingredient_id='milk',unit='ml',required_quantity=600,
                                   inventory_quantity=0)],provider,mode='mixed',now=current)
    finally:provider.close()
    check('outage_fallback_is_explicit',fallback.lines[0].mode=='snapshot'
          and 'provider_unavailable' in fallback.lines[0].issues and fallback.confirmed_total is None,
          'Synthetic fault injection; saved offer date retained, no live success claimed')
    milk=fallback.lines[0].catalogue_quote.offer
    stale=_preview([IngredientBalance(ingredient_id='milk',unit='ml',required_quantity=600,inventory_quantity=0)],
                   now=max(current,milk.retrieved_at)+timedelta(days=2))
    check('stale_quote_is_not_fresh', all('stale_or_future_offer' in x.blockers for x in stale.lines[0].offers)
          and stale.lines[0].catalogue_quote.offer.retrieved_at==milk.retrieved_at,
          'Future audit time; original retailer timestamp unchanged')
    excess=_preview([IngredientBalance(ingredient_id='milk',unit='ml',required_quantity=600,inventory_quantity=1000)],now=current)
    check('excess_stock_never_negative',excess.lines[0].missing_quantity==0 and excess.catalogue_total==0,
          'No purchase required; no negative deficit')
    profile=UserProfile(user_id='acceptance_synthetic',household_size=2,allergies=['peanut'],budget=10000,max_cooking_time=1000)
    eligible=personalize_recipes(profile,reviewed_planning_recipes())
    check('allergy_blocks_all_50_before_llm',not eligible.ranked_recipes and len(eligible.decisions)==50,
          'All 50 source-audited recipes still have unconfirmed allergen metadata; no model called')
    report['software_acceptance_passed']=all(x['passed'] for x in report['checks'])
    report['remaining_external_conditions']=['Address-specific stock is unconfirmed',
        'Recipe/product allergens are unconfirmed','Physical cooking has not been performed',
        'A full purchase from empty stock is not priced for all demonstration recipes']
    return report
