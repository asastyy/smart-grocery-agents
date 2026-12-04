"""Bounded public search/detail audit. No credentials, orders or guessed weights."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from smart_grocery.retail.matching import SPECS
from smart_grocery.retail.demo_data import ingredient_matrix
from smart_grocery.retail.snapshot import expanded_snapshot_provider, EXPANDED_CAPTURE
from smart_grocery.retail.mcp import MCPClient
from smart_grocery.retail.vkusvill import VkusVillProvider
from smart_grocery.tools.grocery_provider import ProviderUnavailable


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--output', type=Path, default=ROOT/'outputs/retail-limitations')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    client = MCPClient() if args.live else None
    provider = VkusVillProvider(client, enrich_details=True, search_limit=10) if args.live else expanded_snapshot_provider()
    report = {'generated_at': datetime.now(timezone.utc).isoformat(), 'mode': 'real_public_catalogue' if args.live else 'saved_public_catalogue_replay',
              'queries': [], 'offers': [], 'physical_cooking': 'not_performed'}
    try:
        for key in SPECS:
            try:
                offers = provider.search_products(key)
            except ProviderUnavailable as exc:
                report['queries'].append({'ingredient_id': key, 'error': str(exc)})
                break  # Do not amplify an outage/rate limit into dozens of requests.
            report['queries'].append({'ingredient_id': key, 'normalized_count': len(offers)})
            report['offers'].extend(x.model_dump(mode='json') for x in offers)
            print(key, len(offers), flush=True)
    finally:
        provider.close()
    report['mcp_request_count'] = client.request_count if client else 0
    report['successful_tool_responses'] = len(client.responses) if client else 0
    report['issue_counts'] = dict(Counter(x.code for x in provider.issues))
    report['composition_available'] = sum(bool(x['ingredients']) for x in report['offers'])
    report['availability_confirmed'] = sum(x['availability'] != 'unknown' for x in report['offers'])
    (args.output/'expanded_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
    if client:
        (args.output/'expanded_capture.json').write_text(json.dumps({'kind': 'real_public_catalogue_snapshot',
        'source': client.endpoint, 'personalized': False, 'records': client.responses}, ensure_ascii=False, indent=2)+'\n')
    recorded = json.loads(EXPANDED_CAPTURE.read_text())['records'] if not client else client.responses
    summary = {k: report[k] for k in ('generated_at', 'mode', 'mcp_request_count', 'successful_tool_responses', 'issue_counts')}
    summary.update(identity_rules=len(SPECS), normalized_offers=len(report['offers']),
        unique_skus=len({x['product_id'] for x in report['offers']}),
        ingredient_ids_with_offers=len({x['ingredient_id'] for x in report['offers']}),
        composition_available=report['composition_available'],
        allergen_label_text_available=sum(bool(x.get('allergen_declaration')) for x in report['offers']),
        confirmed_availability=report['availability_confirmed'],
        confirmed_allergen_metadata=sum(x['allergens_status']=='confirmed' for x in report['offers']),
        matrix_summary=dict(Counter(x['status'] for x in ingredient_matrix())),
        recorded_tool_responses=len(recorded), physical_cooking='not_performed')
    (args.output/'audit_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(summary,ensure_ascii=False,indent=2))
    return int(any('error' in x for x in report['queries']))


if __name__ == '__main__':
    raise SystemExit(main())
