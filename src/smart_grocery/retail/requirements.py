"""Explicit recipe/user constraints, separate from quantities and purchase safety."""
from decimal import Decimal
from html import unescape
import re
from typing import Literal

from pydantic import Field, ConfigDict
from smart_grocery.retail.models import MatchDecision
from smart_grocery.schemas.foodcom import Model


class ProductRequirements(Model):
    model_config = ConfigDict(frozen=True, extra="forbid")
    tomato_variety: Literal['ask', 'any', 'regular', 'cherry'] = 'ask'
    rice_variety: Literal['any', 'ask', 'white', 'brown', 'black'] = 'any'
    milk_processing: Literal['any', 'ask', 'pasteurized', 'uht'] = 'any'
    milk_fat_class: Literal['any', 'nonfat'] = 'any'
    milk_fat_percent: Decimal | None = Field(default=None, ge=0, le=100)
    seasoning: Literal['ask', 'plain', 'allowed'] = 'ask'


def normalized(value):
    return ' '.join(unescape(re.sub(r'<[^>]*>', ' ', str(value or ''))).casefold().replace('ё', 'е').split())


def composition_parts(value):
    return [x.split(":", 1)[-1].strip() for x in re.split(r"[;\n]", normalized(value)) if x.split(":", 1)[-1].strip()]


def decision(status, reason):
    return MatchDecision(status=status, method='rule', reason=reason)


def check_requirements(ingredient_id, title, *, composition=None, requirements=None):
    """Return a blocker/question only. Compatibility never bypasses identity checks."""
    name = normalized(title)
    ingredients = "; ".join(composition_parts(composition))
    req = requirements or ProductRequirements()
    if ingredient_id == 'egg' and re.search(r'^(?:белок|желток|меланж)\b|яичн\w*\s+(?:белок|желток|порошок)', name):
        return decision('rejected', 'Нужно целое яйцо, а не отдельный компонент или смесь')
    if ingredient_id in {'chicken_breast', 'ground_beef', 'egg', 'rice'} and re.search(r'\b(?:запеч\w*|обжар\w*|жарен\w*|отвар\w*|варен\w*|готов\w*)', name):
        return decision('rejected', 'Готовый продукт не соответствует сырому или сухому ингредиенту')
    if ingredient_id == 'rice' and re.search(r'(?:крупа рисов\w*|рис)\s+отвар', ingredients):
        return decision('rejected', 'В составе уже отваренный рис вместо сухого')
    if ingredient_id == 'ground_beef' and ingredients and re.search(r'свин|куриц|курин|индей|баран|телят|крол|треск|рыб', ingredients):
        return decision('rejected', 'Состав не подтверждает говяжий фарш без другого мяса')
    if ingredient_id == 'chicken_breast' and re.search(r'с перц|с чеснок|маринад|приправ|пряност|перец|чеснок', name + ' ' + ingredients):
        if req.seasoning == 'plain':
            return decision('rejected', 'Нужна грудка без специй и маринада')
        if req.seasoning == 'ask':
            return decision('review', 'Нужно уточнить, допускает ли рецепт специи или маринад')
    if ingredient_id == 'tomato':
        cherry = bool(re.search(r'\b(?:черри|cherry|мини)\b', name))
        if req.tomato_variety == 'regular' and cherry:
            return decision('rejected', 'По требованиям нужны обычные помидоры, не черри или мини')
        if req.tomato_variety == 'cherry' and not cherry:
            if re.search(r'томат|помидор', name):
                return decision('review', 'Нужно подтвердить, что товар является помидорами черри')
    if ingredient_id == 'rice' and req.rice_variety != 'any':
        if req.rice_variety == 'ask':
            return decision('review', 'Нужно уточнить допустимый вид риса для рецепта')
        found = {v for v, pattern in [('white', r'\bбел(?:ый|ого|ому|ым|ом)\b'), ('brown', r'\bбур(?:ый|ого|ому|ым|ом)\b'), ('black', r'\bчерн(?:ый|ого|ому|ым|ом)\b')] if re.search(pattern, name)}
        if len(found) != 1:
            return decision('review', 'Вид риса не подтвержден однозначно')
        if req.rice_variety not in found:
            return decision('rejected', 'Вид риса отличается от требования рецепта')
    if ingredient_id == 'milk':
        processing = 'uht' if 'ультрапастер' in name else ('pasteurized' if 'пастериз' in name else None)
        if req.milk_processing == 'ask':
            return decision('review', 'Нужно уточнить допустимую обработку молока')
        if req.milk_processing != 'any':
            if processing is None:
                return decision('review', 'Обработка молока не указана в названии')
            if processing != req.milk_processing:
                return decision('rejected', 'Обработка молока не соответствует требованию')
        if req.milk_fat_class == 'nonfat':
            values = {Decimal(x.replace(',', '.')) for x in re.findall(r'(\d+(?:[.,]\d+)?)\s*%', name)}
            labelled = bool(re.search(r'\bобезжир\w*\b', name))
            if labelled and any(value != 0 for value in values):
                return decision('review', 'Название противоречиво: нужно подтвердить обезжиренное молоко')
            if not labelled:
                if not values:
                    return decision('review', 'Нужно подтвердить обезжиренное молоко по рецепту')
                if values != {Decimal(0)}:
                    return decision('rejected', 'Рецепту нужно обезжиренное молоко')
        if req.milk_fat_percent is not None:
            values = {Decimal(x.replace(',', '.')) for x in re.findall(r'(\d+(?:[.,]\d+)?)\s*%', name)}
            if len(values) != 1:
                return decision('review', 'Жирность молока не подтверждена однозначно')
            if req.milk_fat_percent not in values:
                return decision('rejected', 'Жирность молока отличается от заданной')
    return None


def breast_from_composition(title, composition):
    """A generic poultry fillet is not automatically a breast."""
    name = normalized(title)
    if not re.match(r'филе\b', name) or not re.search(r'цып|кур', name) or 'груд' in name:
        return None
    if re.search(r'бедр', name):
        return decision('rejected', 'Указана другая часть птицы')
    variants = composition_parts(composition)
    if any(re.search(r'на кости|с костью', x) for x in variants):
        return decision('rejected', 'Состав указывает грудку на кости')
    if variants and all('груд' in x and re.search(r'цып|кур', x) and not re.search(r'бедр|кож', re.sub(r'\bбез\s+кож\w*', '', x)) for x in variants):
        return decision('accepted', 'Часть птицы подтверждена во всех указанных составах')
    return decision('review', 'Нужно подтвердить грудку: в названии указано только филе птицы')
