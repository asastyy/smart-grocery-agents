"""Portable quantity/quote exports. Unknowns stay empty; Decimal stays textual."""
import csv
from datetime import timezone
import io
import json

from smart_grocery.catalog.reviewed_ui import NAMES

ISSUES = {
    "produce_size_unverified": "Количество штук известно, размер овощей не подтвержден",
    "reference_product_form_unverified": "Форма товара не подтверждена для справочного перевода массы",
    "reference_mass_estimate": "Масса и число упаковок определены приблизительно по справочнику",
    "ingredient_not_mapped": "Нет проверенного соответствия товару",
    "unit_conversion_unverified": "Нельзя перевести единицы без подтвержденных данных",
    "inventory_unit_mismatch": "Единицы рецепта и запасов различаются",
    "provider_unavailable": "Свежий запрос недоступен",
    "no_matching_offer": "Подходящих предложений нет",
    "availability_unknown": "Наличие по адресу неизвестно",
    "out_of_stock": "Нет в наличии",
    "allergens_unknown": "Аллергены не подтверждены",
    "allergen_conflict": "Конфликт с аллергией",
    "stale_or_future_offer": "Нужно обновить предложение",
    "unknown_price": "Цена неизвестна",
    "currency_mismatch": "Другая валюта",
    "unit_mismatch": "Несовместимые единицы",
}
REVIEW_MESSAGES = {
    "Text similarity requires human confirmation": "Сходство названий требует проверки продукта",
    "Tofu firmness is not stated": "Нужно уточнить плотность тофу",
}


def review_message(value):
    return REVIEW_MESSAGES.get(value, value)


UNITS = {"g": "г", "ml": "мл", "pcs": "шт."}
MODES = {"snapshot": "Снимок", "live": "Свежий запрос", "mixed": "Свежие данные и снимки"}


INVENTORY_SOURCES = {
    "unknown": "Происхождение запасов не указано",
    "manual_input": "Ручной ввод пользователя, без независимой проверки",
    "synthetic_demo_fixture": "Учебный пример, возможно измененный вручную",
}


def preview_rows(preview):
    rows = []
    for line in preview.lines:
        selected = line.catalogue_quote or (line.offers[0] if line.offers else None)
        offer = selected.offer if selected else None
        quote = selected.quote if selected else None
        blockers = [*line.issues, *(selected.blockers if selected else [])]
        rows.append({
            "Ингредиент": NAMES.get(line.ingredient_id, line.ingredient_id),
            "ingredient_id": line.ingredient_id,
            "recipe_id": preview.recipe_id,
            "Режим расчета": {"empty_stock_control_approved_variant": "Согласованный вариант: покупка без запасов", "empty_stock_control": "Контрольная покупка без запасов", "default": "Обычный расчет"}.get(preview.calculation_context, preview.calculation_context),
            "Вариант по источнику": "; ".join(preview.source_choices) or None,
            "Происхождение запасов": INVENTORY_SOURCES[preview.inventory_source],
            "Дата расчета UTC": preview.generated_at.astimezone(timezone.utc).isoformat(),
            "Нужно": str(line.required_quantity), "Дома": str(line.inventory_quantity),
            "Докупить": str(line.missing_quantity), "Единица": UNITS[line.unit],
            "Количество для магазина": str(line.retail_missing_quantity) if line.retail_missing_quantity is not None else None,
            "Единица магазина": UNITS.get(line.retail_unit),
            "Основание перевода": line.measurement.evidence if line.measurement else (line.reference_equivalent.reference.product_form if line.reference_equivalent else None),
            "Способ расчета массы": 'Взвешивание' if line.measurement else ('Справочная оценка' if line.reference_equivalent else 'Исходная единица'),
            "Справочник массы": str(line.reference_equivalent.reference.source) if line.reference_equivalent else None,
            "Дата справочника UTC": line.reference_equivalent.reference.retrieved_at.isoformat() if line.reference_equivalent else None,
            "Справочная масса, г": str(line.reference_equivalent.reference.mass_g) if line.reference_equivalent else None,
            "Справочный объем, мл": str(line.reference_equivalent.reference.volume_ml) if line.reference_equivalent else None,
            "Покупаемая форма и потери учтены": line.measurement.purchase_form_confirmed if line.measurement else None,
            "Блюдо измерения": line.measurement.recipe_id if line.measurement else None,
            "Измерено: исходное количество": str(line.measurement.source_quantity) if line.measurement else None,
            "Измерено: масса, г": str(line.measurement.target_quantity) if line.measurement else None,
            "Дата измерения UTC": line.measurement.measured_at.isoformat() if line.measurement else None,
            "Источник": MODES.get(line.mode, line.mode),
            "Товар": offer.title if offer else None,
            "Нужно уточнить": "; ".join(dict.fromkeys(review_message(x.message) for x in preview.match_reviews if x.ingredient_id == line.retail_ingredient_id)) or None,
            "Основание требований рецепта": json.dumps([x for x in preview.recipe_requirement_evidence if x['ingredient_id'] == line.retail_ingredient_id], ensure_ascii=False) if any(x['ingredient_id'] == line.retail_ingredient_id for x in preview.recipe_requirement_evidence) else None,
            "Требования к товару": preview.product_requirements[line.retail_ingredient_id].model_dump_json() if line.retail_ingredient_id in preview.product_requirements else None,
            "Состав из карточки": offer.ingredients if offer else None,
            "Аллергены: текст карточки": getattr(offer, "allergen_declaration", None),
            "product_id": offer.product_id if offer else None,
            "Магазин": offer.retailer if offer else None,
            "Размер упаковки": format(offer.package_quantity.normalize(), "f") if offer else None,
            "Единица упаковки": UNITS.get(offer.package_unit) if offer else None,
            "Наличие": offer.availability if offer else None,
            "Область проверки наличия": getattr(offer, "availability_scope", "unknown") if offer else None,
            "Источник цены": getattr(offer, "price_source", None),
            "Источник размера упаковки": getattr(offer, "package_source", None),
            "Цена упаковки": str(offer.price) if offer and offer.price is not None else None,
            "Упаковок": quote.package_count if quote else None,
            "Излишек": str(quote.surplus_quantity) if quote else None,
            "Единица излишка": UNITS.get(offer.package_unit) if offer else None,
            "Каталожная оценка": str(quote.total) if quote else None,
            "Валюта": preview.currency,
            "Товар с подтвержденными условиями": line.confirmed_quote.offer.title if line.confirmed_quote else None,
            "Подтвержденная стоимость": str(line.confirmed_quote.quote.total) if line.confirmed_quote else None,
            "Дата предложения UTC": offer.retrieved_at.astimezone(timezone.utc).isoformat() if offer else None,
            "Проверка": "; ".join(dict.fromkeys(ISSUES.get(x, x) for x in blockers)) if line.missing_quantity or line.issues else "Покупка не нужна",
            "Ссылка": str(offer.url) if offer and offer.url else None,
        })
    return rows


def preview_csv(preview):
    rows = preview_rows(preview)
    if not rows:
        return '\ufeff'.encode('utf-8')
    output = io.StringIO(newline='')
    writer = csv.DictWriter(output, fieldnames=list(rows[0]), delimiter=';', lineterminator='\r\n')
    writer.writeheader()
    for row in rows:
        # Spreadsheet formula injection applies to untrusted product titles as well.
        writer.writerow({key: ("'" + str(value) if str(value).lstrip().startswith(('=', '+', '-', '@')) else value)
                         for key, value in row.items()})
    return ('\ufeff' + output.getvalue()).encode('utf-8')
