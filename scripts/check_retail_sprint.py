"""Audit 8 dishes, source units and real catalogue quotes. Offline unless --live."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from smart_grocery.catalog.reviewed import scale_recipe
from smart_grocery.retail.demo_data import demo_recipes, ingredient_matrix
from smart_grocery.retail.export import preview_csv
from smart_grocery.retail.mcp import MCPClient
from smart_grocery.retail.preview import ResilientProvider, build_purchase_preview
from smart_grocery.retail.snapshot import sprint_snapshot_provider
from smart_grocery.retail.vkusvill import VkusVillProvider
from smart_grocery.schemas.foodcom import IngredientBalance


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--output', type=Path, default=ROOT/'outputs/retail-sprint')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    client = MCPClient() if args.live else None  # Public only. No OAuth or cookies captured.
    provider = ResilientProvider(VkusVillProvider(client), sprint_snapshot_provider()) if args.live else sprint_snapshot_provider()
    matrix = ingredient_matrix()
    report = {'generated_at': datetime.now(timezone.utc).isoformat(),
              'mode': 'live_with_snapshot_fallback' if args.live else 'snapshot',
              'recipe_count': 8, 'matrix_summary':dict(Counter(x['status'] for x in matrix)),
              'ingredient_matrix':matrix, 'recipes':[],
              'physical_cooking_validation':'not_performed',
              'note':'Prices from a saved response retain its original timestamp; no order or payment.'}
    try:
        for recipe in demo_recipes():
            balances = [IngredientBalance(ingredient_id=i.ingredient_id, unit=i.unit,
                        required_quantity=i.quantity, inventory_quantity=0) for i in scale_recipe(recipe, 2)]
            preview = build_purchase_preview(balances, provider, mode='mixed' if args.live else 'snapshot')
            report['recipes'].append({'recipe_id':recipe.recipe_id,'title':recipe.title,
                                      'people':2,'preview':preview.model_dump(mode='json')})
            (args.output/(recipe.recipe_id+'.csv')).write_bytes(preview_csv(preview))
        if client:
            report['mcp_request_count'] = client.request_count
            report['live_search_responses'] = len(client.responses)
            report['fallback_ingredients'] = list(provider.errors)
            if client.responses:
                (args.output/'public_capture.json').write_text(json.dumps({
                    'source':client.endpoint,'kind':'real_public_catalogue_snapshot','personalized':False,
                    'records':client.responses},ensure_ascii=False,indent=2)+'\n')
    finally:
        provider.close()
    (args.output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ('mode','recipe_count','matrix_summary')},ensure_ascii=False))
    if client:print('Live search responses:',report['live_search_responses'])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
