"""Official VkusVill MCP adapter implementing the role 4 GroceryProvider."""
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse

from smart_grocery.retail.matching import SPECS, resolve_ingredient
from smart_grocery.retail.requirements import ProductRequirements
from smart_grocery.retail.mcp import MCPClient
from smart_grocery.retail.models import NormalizationIssue, RetailOffer
from smart_grocery.retail.normalization import normalize_product
from smart_grocery.tools.grocery_provider import CartItem, GroceryProvider, NotSupported, ProviderUnavailable


class VkusVillProvider(GroceryProvider):
    def __init__(self, client: MCPClient | None = None, *, enable_cart_links: bool = False, clock=None,
                 enrich_details: bool = False, delivery_context_verified: bool = False, search_limit: int = 3, requirements: dict | None = None):
        self.client = client or MCPClient()
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.enable_cart_links = enable_cart_links
        if search_limit not in range(1, 11):
            raise ValueError("Search limit must be 1..10")
        self.requirements = {resolve_ingredient(k): ProductRequirements.model_validate(v) for k, v in (requirements or {}).items()}
        self.search_limit = search_limit
        self.enrich_details = enrich_details
        self.delivery_context_verified = delivery_context_verified
        self._detail_calls = 0
        self._detail_failed = False
        self.issues: list[NormalizationIssue] = []
        self._match_reviews: dict[str, list[NormalizationIssue]] = {}
        self._offers: dict[str, RetailOffer] = {}
        self._queries: dict[str, list[RetailOffer]] = {}
        self._query_times: dict[str, datetime] = {}
        self._quarantined: set[str] = set()

    @property
    def requirements(self):
        return dict(self._requirements)

    @requirements.setter
    def requirements(self, value):
        self._requirements = {resolve_ingredient(k): ProductRequirements.model_validate(v) for k, v in value.items()}
        # A stricter recipe must not reuse accepted offers from an earlier context.
        for name in ('_queries', '_query_times', '_offers', '_match_reviews'):
            if hasattr(self, name):
                getattr(self, name).clear()

    def _quarantine(self, product_id: str):
        self._quarantined.add(product_id)
        self._offers.pop(product_id, None)
        for key in self._queries:
            self._queries[key] = [offer for offer in self._queries[key] if offer.product_id != product_id]

    def close(self):
        self.client.close()

    def search_products(self, ingredient_id: str) -> list[RetailOffer]:
        try:
            canonical = resolve_ingredient(ingredient_id)
        except ValueError:
            return []
        if canonical in self._queries:
            cached = self._queries[canonical]
            if timedelta(0) <= self.clock() - self._query_times[canonical] <= timedelta(minutes=5):
                return list(cached)
        data = self.client.call_tool("vkusvill_products_search", {
            "q": SPECS[canonical].query, "limit": self.search_limit, "page": 1, "mode": "full",
        })
        items = data.get("items")
        if not isinstance(items, list):
            raise ProviderUnavailable("invalid_search_payload")
        timestamp = self.clock()
        self._match_reviews[canonical] = []
        offers = []
        for item in items:
            offer, issue = normalize_product(item, canonical, timestamp,
                                            personalized=self.delivery_context_verified and data.get("meta", {}).get("personalized") is True,
                                            requirements=self.requirements.get(canonical))
            if issue:
                self.issues.append(issue)
                if issue.code == "match_review":
                    self._match_reviews[canonical].append(issue)
            if offer:
                if offer.product_id in self._quarantined:
                    continue
                previous = self._offers.get(offer.product_id)
                if previous and (previous.package_unit, previous.package_quantity) != (offer.package_unit, offer.package_quantity):
                    self.issues.append(NormalizationIssue(product_id=offer.product_id, code="conflicting_package_size", message="Sources disagree on package size"))
                    self._quarantine(offer.product_id)
                    continue
                self._offers[offer.product_id] = offer
                offers.append(offer)
        if self.enrich_details:
            enriched = []
            for offer in offers:
                if self._detail_calls < 10 and not self._detail_failed:
                    self._detail_calls += 1
                    try:
                        detail = self.get_product_details(offer.product_id)
                        if detail is None:
                            continue  # Invalid/conflicting details cannot fall back to a usable offer.
                        offer = detail
                    except ProviderUnavailable as exc:
                        if str(exc) == "product_id_mismatch":
                            self._quarantine(offer.product_id)
                            continue
                        self._detail_failed = True
                        self.issues.append(NormalizationIssue(product_id=offer.product_id,
                            code="product_details_unavailable", message="Search data retained; details unavailable"))
                if offer.product_id not in self._quarantined:
                    enriched.append(offer)
            offers = enriched
        self._queries[canonical] = offers
        self._query_times[canonical] = timestamp
        return list(offers)

    def get_match_reviews(self, ingredient_id: str):
        seen = set()
        result = []
        for issue in self._match_reviews.get(ingredient_id, []):
            if (issue.product_id, issue.message) not in seen:
                seen.add((issue.product_id, issue.message))
                result.append(issue)
        return result

    def get_product_details(self, product_id: str) -> RetailOffer | None:
        prior = self._offers.get(product_id)
        if prior is None:
            return None  # A SKU must first be bound to a reviewed ingredient.
        data = self.client.call_tool("vkusvill_product_details", {"id": int(product_id)})
        if str(data.get("id")) != product_id:
            raise ProviderUnavailable("product_id_mismatch")
        offer, issue = normalize_product(data, prior.ingredient_id, self.clock(),
                                        personalized=prior.availability_scope == "delivery_context",
                                        requirements=self.requirements.get(prior.ingredient_id))
        if issue:
            self.issues.append(issue)
            if issue.code == "match_review":
                self._match_reviews.setdefault(prior.ingredient_id, []).append(issue)
            self._quarantine(product_id)
        if offer and (offer.package_quantity, offer.package_unit) != (prior.package_quantity, prior.package_unit):
            self.issues.append(NormalizationIssue(product_id=product_id, code="conflicting_package_size", message="Search and details disagree"))
            self._quarantine(product_id)
            return None
        if offer:
            self._offers[product_id] = offer
        return offer

    def check_availability(self, product_id: str):
        # Never promote catalogue presence to address-specific availability.
        offer = self.get_product_details(product_id)
        return offer.availability if offer else "unknown"

    def cart_link(self, items: Sequence[CartItem]) -> str | NotSupported:
        if not self.enable_cart_links:
            return NotSupported(operation="cart_link")
        if not items:
            raise ValueError("Cart cannot be empty")
        quantities = defaultdict(int)
        for item in items:
            if item.product_id not in self._offers or not item.product_id.isdecimal():
                raise ValueError("Only previously normalized fixed-package SKUs may be exported")
            quantities[item.product_id] += item.package_count
        if len(quantities) > 100 or any(count > 40 for count in quantities.values()):
            raise ValueError("Cart exceeds upstream limits")
        data = self.client.call_tool("vkusvill_cart_link_create", {"products": [
            {"id": int(key), "q": count} for key, count in sorted(quantities.items())
        ]})
        link = data.get("link", "")
        parsed = urlparse(link)
        if parsed.scheme != "https" or parsed.hostname not in {"vkusvill.ru", "www.vkusvill.ru"} or parsed.username or parsed.password:
            raise ProviderUnavailable("invalid_cart_link")
        return link
