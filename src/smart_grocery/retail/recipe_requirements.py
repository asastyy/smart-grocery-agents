"""Conservative requirements from audited selected ingredient lines, never dish titles."""
from functools import lru_cache
from decimal import Decimal
import re

from smart_grocery.catalog.reviewed import load_reviewed_records
from smart_grocery.retail.matching import resolve_ingredient
from smart_grocery.retail.requirements import ProductRequirements, normalized


class RecipeRequirementConflict(ValueError):
    pass


@lru_cache(maxsize=1)
def _records():
    # Loader checks frozen source hashes and the reviewed choice before extraction.
    return {row['recipe_id']: row for row in load_reviewed_records()}


def extract_selected_requirements(ingredient_id, selected_text):
    """Only supported explicit attributes; absence is not permission or prohibition."""
    text = normalized(selected_text)
    result = {}
    # Unresolved alternatives are not parsed as one mandatory requirement.
    if re.search(r'\b(?:or|либо|или)\b', text):
        return result
    if ingredient_id == 'milk':
        percentages = {Decimal(x.replace(',', '.')) for x in re.findall(r'(\d+(?:[.,]\d+)?)\s*%', text)}
        if len(percentages) == 1:
            result['milk_fat_percent'] = percentages.pop()
        elif re.search(r'\bnonfat\b|\bобезжир\w*', text):
            result['milk_fat_class'] = 'nonfat'
        if re.search(r'\bultra[- ]?pasteuri[sz]ed\b|ультрапастер', text):
            result['milk_processing'] = 'uht'
        elif re.search(r'\bpasteuri[sz]ed\b|\bпастериз', text):
            result['milk_processing'] = 'pasteurized'
    if ingredient_id == 'rice':
        if len(set(re.findall(r"\b(?:brown|white|black)\b", text))) > 1:
            return {}
        for value, pattern in [('brown', r'\bbrown rice\b'), ('white', r'\bwhite rice\b'), ('black', r'\bblack rice\b')]:
            if re.search(pattern, text):
                if 'rice_variety' in result:
                    return {}
                result['rice_variety'] = value
    if ingredient_id == 'tomato' and re.search(r'\bcherry tomatoes?\b|\bтоматы? черри\b|\bпомидоры? черри\b', text):
        result['tomato_variety'] = 'cherry'
    return result


def recipe_requirements(recipe_ids, *, records=None, ingredient_ids=None):
    """Return explicit fields and provenance. Conflicting shared needs must be split.

    Unknown recipe IDs are left unknown, rather than borrowing a similar title.
    ingredient_ids restricts checks to actual deficits (no purchase, no conflict).
    """
    records = _records() if records is None else records
    fields, evidence = {}, []
    allowed = set(ingredient_ids) if ingredient_ids is not None else None
    for recipe_id in sorted(set(recipe_ids)):
        row = records.get(recipe_id)
        if row is None:
            continue
        for item in row['ingredients']:
            try:
                iid = resolve_ingredient(item['ingredient_id'])
            except ValueError:
                continue
            if allowed is not None and iid not in allowed:
                continue
            values = extract_selected_requirements(iid, item['selected_text'])
            if not values:
                continue
            target = fields.setdefault(iid, {})
            for field, value in values.items():
                if field in target and target[field] != value:
                    raise RecipeRequirementConflict(f'Для {iid} рецепты требуют разные свойства: {field}. Нужны отдельные позиции покупки.')
                target[field] = value
            if target.get('milk_fat_class') == 'nonfat' and 'milk_fat_percent' in target:
                raise RecipeRequirementConflict('Для молока нужны разные варианты жирности. Нужны отдельные позиции покупки.')
            evidence.append({'recipe_id': recipe_id, 'ingredient_id': iid,
                             'source': row['source'], 'selected_text': item['selected_text'],
                             'requirements': ProductRequirements(**values).model_dump(mode='json', exclude_unset=True)})
    return fields, evidence


def apply_recipe_requirements(user_requirements, source_fields):
    """Recipe constraints are mandatory; optional preferences cannot relax them."""
    result = {key: ProductRequirements.model_validate(value) for key, value in user_requirements.items()}
    for iid, fields in source_fields.items():
        values = result.get(iid, ProductRequirements()).model_dump()
        values.update(fields)
        # A source fat class supersedes an optional exact-fat preference and vice versa.
        if 'milk_fat_class' in fields:
            values['milk_fat_percent'] = None
        if 'milk_fat_percent' in fields:
            values['milk_fat_class'] = 'any'
        result[iid] = ProductRequirements(**values)
    return result
