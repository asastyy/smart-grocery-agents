"""Relate measured deficits to catalogue quotes without changing purchase validity."""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from pydantic import Field

from smart_grocery.retail.matching import SPECS, resolve_ingredient
from smart_grocery.retail.models import PackageQuote, RetailOffer, NormalizationIssue
from smart_grocery.retail.requirements import ProductRequirements
from smart_grocery.retail.measurements import KitchenMeasurement
from smart_grocery.retail.equivalents import RecipeEquivalent, reference_for_recipe
from smart_grocery.retail.purchasing import eligibility_reasons, quote_packages
from smart_grocery.schemas.foodcom import IngredientBalance, Model
from smart_grocery.schemas.integration import ProductOffer
from smart_grocery.tools.grocery_provider import ProviderUnavailable


class UnaggregatedNeeds(ValueError):
    """Stock ownership is ambiguous until identical ingredient needs are combined."""


class OfferQuote(Model):
    offer: RetailOffer | ProductOffer
    quote: PackageQuote | None = None
    blockers: list[str] = Field(default_factory=list)


class PreviewLine(Model):
    ingredient_id: str
    retail_ingredient_id: str | None = None
    retail_unit: str | None = None
    retail_missing_quantity: Decimal | None = None
    measurement: KitchenMeasurement | None = None
    reference_equivalent: RecipeEquivalent | None = None
    unit: str
    required_quantity: Decimal
    inventory_quantity: Decimal
    missing_quantity: Decimal
    mode: str
    issues: list[str] = Field(default_factory=list)
    offers: list[OfferQuote] = Field(default_factory=list)
    catalogue_quote: OfferQuote | None = None
    confirmed_quote: OfferQuote | None = None


InventorySource = Literal["unknown", "manual_input", "synthetic_demo_fixture"]


class PurchasePreview(Model):
    generated_at: datetime
    recipe_id: str | None = None
    inventory_source: InventorySource = "unknown"
    calculation_context: str = "default"
    source_choices: list[str] = Field(default_factory=list)
    currency: str
    mode: str
    lines: list[PreviewLine]
    match_reviews: list[NormalizationIssue] = Field(default_factory=list)
    product_requirements: dict[str, ProductRequirements] = Field(default_factory=dict)
    recipe_requirement_evidence: list[dict] = Field(default_factory=list)
    catalogue_subtotal: Decimal = Decimal(0)
    catalogue_total: Decimal | None = None
    confirmed_subtotal: Decimal = Decimal(0)
    confirmed_total: Decimal | None = None
    uses_reference_equivalents: bool = False
    note: str = "Каталожная оценка не подтверждает наличие, аллергенный состав или возможность покупки."


def build_purchase_preview(balances, provider, *, currency="RUB", allergies=(), mode="snapshot", now=None, recipe_id=None, measurements=(), use_references=False, inventory_source: InventorySource = "unknown", calculation_context="default", source_choices=(), retail_units=None, reference_overrides=(), requirements=None, recipe_requirement_evidence=()):
    """Call once per supported identity; unknown units/food states never trigger search."""
    if requirements is not None:
        declared = {resolve_ingredient(k): ProductRequirements.model_validate(v) for k, v in requirements.items()}
        applied = getattr(provider, 'requirements', {})
        if any(v != applied.get(k, ProductRequirements()) for k, v in declared.items()):
            raise ValueError('Purchase preview requirements must match the configured provider')
        requirements = declared
    recipe_requirement_evidence = list(recipe_requirement_evidence)
    applied = getattr(provider, 'requirements', {})
    for evidence in recipe_requirement_evidence:
        iid = resolve_ingredient(evidence['ingredient_id'])
        expected = ProductRequirements.model_validate(evidence['requirements'])
        actual = ProductRequirements.model_validate(applied.get(iid, {}))
        if any(getattr(expected, field) != getattr(actual, field) for field in evidence['requirements']):
            raise ValueError('Recipe requirement evidence must match the configured provider')
    retail_units = dict(retail_units or {})
    if any(key not in SPECS or unit not in ("g", "ml", "pcs") for key, unit in retail_units.items()):
        raise ValueError("Unknown retail identity or package dimension")
    current = now or datetime.now(timezone.utc)
    lines = []
    cache = {}
    seen = set()
    references = {}
    for raw in reference_overrides:
        reference = RecipeEquivalent.model_validate(raw)
        key = (reference.ingredient_id, reference.source_unit)
        if (not recipe_id or reference.recipe_id != recipe_id
                or reference.ingredient_id != reference.reference.ingredient_id or key in references):
            raise ValueError("Reference scope or ingredient identity disagrees with recipe")
        references[key] = reference
    measures = {}
    for raw in measurements:
        measured = KitchenMeasurement.model_validate(raw)
        if not recipe_id or measured.recipe_id != recipe_id:
            raise ValueError("Measurement belongs to a different recipe")
        key = (measured.ingredient_id, measured.source_unit)
        if key in measures:
            raise ValueError("Duplicate kitchen measurement")
        measures[key] = measured
    for raw in balances:
        balance = IngredientBalance.model_validate(raw)
        key = (balance.ingredient_id, balance.unit)
        try:
            identity_key = (resolve_ingredient(balance.ingredient_id), balance.unit)
        except ValueError:
            identity_key = key
        if identity_key in seen:
            raise UnaggregatedNeeds("Aggregate ingredient balances, including reviewed aliases, before quoting whole packages")
        seen.add(identity_key)
        line = PreviewLine(**balance.model_dump(), missing_quantity=balance.missing_quantity, mode=mode)
        lines.append(line)
        if not balance.unit_compatible:
            line.issues.append("inventory_unit_mismatch")
            continue
        if balance.missing_quantity == 0:
            continue
        try:
            canonical = resolve_ingredient(balance.ingredient_id)
        except ValueError:
            line.issues.append("ingredient_not_mapped")
            continue
        line.retail_ingredient_id = canonical
        retail_unit = retail_units.get(canonical, SPECS[canonical].unit)
        if retail_unit != SPECS[canonical].unit and retail_unit != balance.unit:
            raise ValueError("A retail unit override cannot invent a conversion")
        missing = balance.missing_quantity
        if retail_unit != balance.unit:
            measured = measures.get(key)
            if measured is not None and measured.target_unit == retail_unit:
                if measured.measured_at > current:
                    raise ValueError("Measurement is later than the quotation")
                line.measurement = measured
                missing = measured.convert(missing)
            else:
                reference = (references.get(key) or reference_for_recipe(recipe_id, balance.ingredient_id, balance.unit)) if use_references and recipe_id and retail_unit == 'g' else None
                if reference is None:
                    line.issues.append("unit_conversion_unverified")
                    continue
                if reference.reference.retrieved_at > current:
                    raise ValueError("Reference is later than the quotation")
                line.reference_equivalent = reference
                missing = reference.convert(missing)
        line.retail_unit = retail_unit
        line.retail_missing_quantity = missing
        if canonical not in cache:
            try:
                cache[canonical] = (provider.search_products(canonical), False)
            except ProviderUnavailable:
                cache[canonical] = ([], True)
        offers, error = cache[canonical]
        line.mode = getattr(provider, "sources", {}).get(canonical, mode)
        if error or canonical in getattr(provider, "errors", {}):
            line.issues.append("provider_unavailable")
        for offer in offers:
            # A provider response still must belong to this ingredient and dimension.
            if offer.ingredient_id != canonical or offer.package_unit != retail_unit or offer.currency != currency:
                continue
            blockers = eligibility_reasons(offer, unit=retail_unit, currency=currency,
                                           allergies=tuple(allergies), now=current)
            if line.reference_equivalent is not None:
                blockers.append('reference_mass_estimate')
            form_compatible = True
            if line.reference_equivalent is not None and line.reference_equivalent.reference.reference_id == 'kab_table_salt':
                # Table-salt volume is not a density for unspecified rock/coarse salt.
                from smart_grocery.retail.matching import clean_text
                title = clean_text(offer.title)
                form_compatible = any(word in title for word in ('экстра', 'мелкая', 'мелкого помола')) and not any(
                    word in title for word in ('крупн', 'хлопья', 'kosher'))
                if not form_compatible:
                    blockers.append('reference_product_form_unverified')
            quote = quote_packages(offer, missing) if offer.price is not None and form_compatible else None
            line.offers.append(OfferQuote(offer=offer, quote=quote, blockers=blockers))
        candidates = [o for o in line.offers if o.quote is not None and o.offer.availability != "out_of_stock"]
        if candidates:
            line.catalogue_quote = min(candidates, key=lambda o: (o.quote.total, o.quote.surplus_quantity, o.offer.product_id))
        safe = [o for o in candidates if not o.blockers]
        if safe:
            line.confirmed_quote = min(safe, key=lambda o: (o.quote.total, o.quote.surplus_quantity, o.offer.product_id))
        if not line.offers:
            line.issues.append("no_matching_offer")
        elif not candidates and any('reference_product_form_unverified' in o.blockers for o in line.offers):
            line.issues.append('reference_product_form_unverified')
    needed = [line for line in lines if line.missing_quantity > 0]
    catalog_sum = sum((l.catalogue_quote.quote.total for l in needed if l.catalogue_quote), Decimal(0))
    safe_sum = sum((l.confirmed_quote.quote.total for l in needed if l.confirmed_quote), Decimal(0))
    units_valid = not any("inventory_unit_mismatch" in line.issues for line in lines)
    return PurchasePreview(
        generated_at=current, recipe_id=recipe_id, inventory_source=inventory_source,
        calculation_context=calculation_context, source_choices=list(source_choices),
        currency=currency, mode=mode, lines=lines,
        product_requirements=requirements or getattr(provider, "requirements", {}),
        recipe_requirement_evidence=list(recipe_requirement_evidence),
        match_reviews=[issue for canonical in cache for issue in getattr(provider, "get_match_reviews", lambda _: [])(canonical)],
        uses_reference_equivalents=any(l.reference_equivalent is not None for l in lines),
        catalogue_subtotal=catalog_sum,
        catalogue_total=catalog_sum if units_valid and all(l.catalogue_quote for l in needed) else None,
        confirmed_subtotal=safe_sum,
        confirmed_total=safe_sum if units_valid and all(l.confirmed_quote for l in needed) else None,
    )


class ResilientProvider:
    """Snapshot fallback with original timestamps and a circuit breaker after one error."""
    def __init__(self, live, snapshot):
        if getattr(live, "requirements", {}) != getattr(snapshot, "requirements", {}):
            raise ValueError("Live and fallback providers must apply the same product requirements")
        self.requirements = getattr(live, "requirements", {})
        self.live, self.snapshot = live, snapshot
        self.errors, self.sources = {}, {}
        self._circuit_open = False

    def search_products(self, ingredient_id):
        if not self._circuit_open:
            try:
                offers = self.live.search_products(ingredient_id)
                self.sources[ingredient_id] = "live"
                return offers
            except ProviderUnavailable:
                self._circuit_open = True
        self.errors[ingredient_id] = "provider_unavailable"
        self.sources[ingredient_id] = "snapshot"
        try:
            return self.snapshot.search_products(ingredient_id)
        except ProviderUnavailable:
            return []

    def get_match_reviews(self, ingredient_id):
        provider = self.snapshot if self.sources.get(ingredient_id) == 'snapshot' else self.live
        return getattr(provider, 'get_match_reviews', lambda _: [])(ingredient_id)

    def close(self):
        self.live.close()
        self.snapshot.close()
