"""Experimental read-only Lavka provider. Unknown stock and composition stay unknown."""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from html import unescape
import re
from urllib.parse import quote
from pydantic import ValidationError

from smart_grocery.retail.lavka_mcp import LavkaMCPClient
from smart_grocery.retail.matching import SPECS, match_product, resolve_ingredient
from smart_grocery.retail.models import NormalizationIssue, RetailOffer
from smart_grocery.retail.normalization import COUNT_PRODUCE
from smart_grocery.retail.requirements import ProductRequirements
from smart_grocery.tools.grocery_provider import GroceryProvider, ProviderUnavailable


def number(value):
    if isinstance(value, bool):
        raise ValueError('Invalid number')
    result = Decimal(str(value).replace(',', '.'))
    if not result.is_finite() or result < 0:
        raise ValueError('Invalid number')
    return result


def valid_product_id(value):
    return type(value) in (str, int) and bool(re.fullmatch(r'[a-zA-Z0-9_-]{1,160}', str(value)))


def normalize_lavka_product(raw, ingredient_id, retrieved_at, *, requirements=None):
    """Only explicit 0.1.6 fields. Description is not a composition list."""
    product_id = str(raw.get('id', 'unknown')) if isinstance(raw, dict) else 'unknown'
    try:
        if not isinstance(raw, dict) or not valid_product_id(raw.get('id')):
            raise ValueError('invalid_product_fields')
        title = raw.get('title')
        if not isinstance(title, str) or not title.strip():
            raise ValueError('invalid_product_fields')
        slug = raw.get('slug')
        url = 'https://lavka.yandex.ru/good/' + quote(slug, safe='-_') if isinstance(slug, str) and re.fullmatch(r'[\w-]{1,300}', slug) else None
        match = match_product(ingredient_id, title, requirements=requirements)
        if match.status != 'accepted':
            return None, NormalizationIssue(product_id=product_id, code='match_' + match.status,
                message=match.reason, ingredient_id=ingredient_id, title=unescape(title), url=url)
        label = raw.get('quantity_label')
        package = re.fullmatch(r'\s*(\d+(?:[.,]\d+)?)\s*(кг|г|мл|л|шт\.?)\s*', label, re.I) if isinstance(label, str) else None
        if package is None:
            raise ValueError('package_quantity_unverified')
        factor, unit = {'кг': (1000, 'g'), 'г': (1, 'g'), 'мл': (1, 'ml'), 'л': (1000, 'ml'), 'шт': (1, 'pcs'), 'шт.': (1, 'pcs')}[package[2].lower()]
        quantity = number(package[1]) * factor
        if quantity <= 0:
            raise ValueError('package_quantity_unverified')
        price = number(raw['price']) if raw.get('price') is not None else None
        old = number(raw['old_price']) if raw.get('old_price') is not None else None
        warnings = ['allergens_not_verified', 'availability_not_confirmed_for_address', 'lavka_trimmed_fields']
        price_source = 'lavka_mcp_0.1.6.price_RUB'
        if old is not None and price is not None and old > price:
            price, price_source = old, 'lavka_mcp_0.1.6.old_price:discount_not_assumed'
            warnings.append('discount_requires_confirmation')
        if ingredient_id in COUNT_PRODUCE and unit == 'pcs':
            warnings.append('produce_size_unverified')
        availability = 'out_of_stock' if raw.get('in_stock') is False else 'unknown'
        return RetailOffer(retailer='lavka', product_id=product_id, ingredient_id=ingredient_id,
            title=unescape(title), brand=raw.get('brand') or None, package_quantity=quantity,
            package_unit=unit, price=price, currency='RUB', availability=availability,
            retrieved_at=retrieved_at, url=url, ingredients=None, allergens_status='unknown', allergens=None,
            availability_scope='unknown', package_source='lavka_mcp.quantity_label',
            price_source=price_source, warnings=warnings), None
    except (ValueError, TypeError, KeyError, InvalidOperation, ValidationError):
        return None, NormalizationIssue(product_id=product_id, code='unverified_lavka_offer',
            message='Не подтверждены поля карточки Лавки; товар не участвует в расчете')


class LavkaProvider(GroceryProvider):
    def __init__(self, client=None, *, requirements=None, clock=None, max_requests=8):
        self.client = client or LavkaMCPClient()
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.requirements = {resolve_ingredient(k): ProductRequirements.model_validate(v) for k, v in (requirements or {}).items()}
        if type(max_requests) is not int or not 1 <= max_requests <= 12:
            raise ValueError('Lavka request budget must be 1..12')
        self.max_requests, self.request_count = max_requests, 0
        self.issues, self._reviews, self._offers, self._queries = [], {}, {}, {}
        self._quarantined, self._ready = set(), False

    @property
    def requirements(self):
        return dict(self._requirements)

    @requirements.setter
    def requirements(self, value):
        self._requirements = {resolve_ingredient(k): ProductRequirements.model_validate(v) for k, v in value.items()}
        for name in ('_reviews', '_offers', '_queries'):
            if hasattr(self, name):
                getattr(self, name).clear()

    def _call(self, name, args):
        if self.request_count >= self.max_requests:
            raise ProviderUnavailable('lavka_request_budget_exhausted')
        self.request_count += 1
        result = self.client.call_tool(name, args)
        if not isinstance(result, dict) or (name != 'lavka_status' and result.get('ok') is not True):
            raise ProviderUnavailable('lavka_tool_failed')
        return result

    def search_products(self, ingredient_id):
        canonical = resolve_ingredient(ingredient_id)
        if canonical in self._queries:
            return list(self._queries[canonical])
        if not self._ready:
            status = self._call('lavka_status', {})
            if status.get('session_configured') is not True or status.get('location_set') is not True:
                raise ProviderUnavailable('lavka_session_or_location_missing')
            self._ready = True
        result = self._call('search_products', {'query': SPECS[canonical].query, 'limit': 3})
        if not isinstance(result.get('products'), list):
            raise ProviderUnavailable('invalid_lavka_products')
        self._reviews[canonical] = []
        offers = []
        for item in result['products'][:3]:
            if not isinstance(item, dict):
                continue
            product_id = str(item.get('id', ''))
            if not valid_product_id(item.get('id')) or product_id in self._quarantined:
                continue
            detail = self._call('get_product', {'product': product_id}).get('product')
            if not isinstance(detail, dict) or str(detail.get('id')) != product_id:
                raise ProviderUnavailable('lavka_detail_identity_changed')
            offer, issue = normalize_lavka_product(detail, canonical, self.clock(), requirements=self.requirements.get(canonical))
            search_offer, _ = normalize_lavka_product(item, canonical, self.clock(), requirements=self.requirements.get(canonical))
            previous = self._offers.get(product_id)
            anchors = [x for x in (search_offer, previous) if x]
            if offer and any((x.package_quantity, x.package_unit, x.ingredient_id) != (offer.package_quantity, offer.package_unit, offer.ingredient_id) for x in anchors):
                self._quarantined.add(product_id)
                self._offers.pop(product_id, None)
                for iid in self._queries:
                    self._queries[iid] = [x for x in self._queries[iid] if x.product_id != product_id]
                self.issues.append(NormalizationIssue(product_id=product_id, code='conflicting_package_size', message='Сведения о товаре Лавки противоречат друг другу'))
                continue
            if issue:
                self.issues.append(issue)
                if issue.code == 'match_review':
                    self._reviews[canonical].append(issue)
            if offer:
                self._offers[product_id] = offer
                offers.append(offer)
        self._queries[canonical] = offers
        return list(offers)

    def get_product_details(self, product_id):
        return self._offers.get(product_id)

    def get_match_reviews(self, ingredient_id):
        return list(self._reviews.get(resolve_ingredient(ingredient_id), []))

    def check_availability(self, product_id):
        offer = self._offers.get(product_id)
        return offer.availability if offer else 'unknown'

    def close(self):
        self.client.close()
