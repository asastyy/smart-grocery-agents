"""Check optional Lavka setup. Search is opt-in; never prints account data."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from dotenv import load_dotenv
load_dotenv(ROOT / '.env')
from smart_grocery.retail.lavka import LavkaProvider
from smart_grocery.retail.lavka_mcp import LavkaMCPClient
from smart_grocery.retail.matching import SPECS
from smart_grocery.tools.grocery_provider import ProviderUnavailable


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--search', choices=sorted(SPECS), help='Explicitly request public product cards for this ingredient')
    args = parser.parse_args()
    client = LavkaMCPClient()
    result = {'configuration': client.configuration_status(), 'live_search_verified': False,
              'cart_or_order_calls': False}
    try:
        if result['configuration'] != 'configured_not_verified':
            print(json.dumps(result, ensure_ascii=False))
            return 2
        status = client.call_tool('lavka_status', {})
        result.update(session_configured=status.get('session_configured') is True,
                      location_set=status.get('location_set') is True)
        if not args.search or not result['session_configured'] or not result['location_set']:
            print(json.dumps(result, ensure_ascii=False))
            return 2
        provider = LavkaProvider(client)
        offers = provider.search_products(args.search)
        result.update(live_search_verified=True, normalized_offers=len(offers),
                      availability_verified=False, allergens_verified=False)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except ProviderUnavailable as error:
        result['error'] = str(error)
        print(json.dumps(result, ensure_ascii=False))
        return 2
    finally:
        client.close()


if __name__ == '__main__':
    raise SystemExit(main())
