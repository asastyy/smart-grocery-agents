"""Auditable dictionary of food identities; volume and prepared states stay distinct.

Fuzzy matches are suggestions only. A search hit is not evidence of equivalence.
"""
from dataclasses import dataclass
from difflib import SequenceMatcher
from html import unescape
import re

from smart_grocery.retail.models import MatchDecision
from smart_grocery.retail.requirements import ProductRequirements, check_requirements, breast_from_composition


def clean_text(value: str) -> str:
    text = re.sub(r"<[^>]*>", " ", unescape(str(value)))
    return " ".join(text.casefold().replace("ё", "е").split())


@dataclass(frozen=True)
class IngredientSpec:
    ingredient_id: str
    query: str
    unit: str
    aliases: tuple[str, ...]
    blocked: tuple[str, ...] = ()
    allowed_processed: tuple[str, ...] = ()


SPECS = {
    "rice": IngredientSpec("rice", "рис", "g", ("рис", "rice"), allowed_processed=("с овощами",)),
    "egg": IngredientSpec("egg", "яйца", "pcs", ("яйцо куриное", "яйца куриные", "egg", "eggs"), ("перепел", "варен")),
    "chicken_breast": IngredientSpec("chicken_breast", "куриная грудка", "g", ("куриная грудка", "chicken breast"), ("на кости", "с костью", "без кожи на кости")),
    "milk": IngredientSpec("milk", "молоко", "ml", ("молоко", "milk"), ("кокос", "миндал", "овсян", "соев", "козье", "сухое", "сгущ")),
    "tomato": IngredientSpec("tomato", "помидоры", "g", ("томаты", "томат", "помидор", "помидоры", "tomato", "tomatoes")),
    "olive_oil": IngredientSpec("olive_oil", "масло оливковое", "ml", ("масло оливковое", "оливковое масло", "olive oil"), ("смесь",)),
}
SPECS.update({
    "ground_beef": IngredientSpec("ground_beef", "фарш говяжий", "g", ("фарш говяжий", "говяжий фарш", "фарш из говядины", "ground beef"), ("свини", "свин", "курин", "куриц", "индей", "баран", "телят", "крол", "конин", "смесь", "специ")),
    "dry_spaghetti": IngredientSpec("dry_spaghetti", "спагетти", "g", ("спагетти", "spaghetti"), ("цельнозер", "безглютен", "без глют", "чечев", "нута", "ц/з", "полб", "рисов", "греч", "готов", "отвар", "том ям", "с соус")),
    "parmesan": IngredientSpec("parmesan", "сыр пармезан", "g", ("пармезан", "parmesan"), ("соус", "смесь", "плавлен")),
    "cheddar": IngredientSpec("cheddar", "сыр чеддер", "g", ("чеддер", "cheddar"), ("соус", "плавлен", "заменител", "свисс")),
    "butter": IngredientSpec("butter", "масло сливочное", "g", ("масло сливочное", "сливочное масло", "butter"), ("спред", "раститель", "шоколад", "топлен", "гхи", "трюф", "с трав")),
    "firm_tofu": IngredientSpec("firm_tofu", "тофу твердый", "g", ("тофу", "tofu"), ("шелков", "мягк", "silken", "soft", "специ", "с трав")),
    "vegetable_oil": IngredientSpec("vegetable_oil", "масло подсолнечное рафинированное", "ml", ("масло подсолнечное", "подсолнечное масло", "sunflower oil"), ("нераф", "смесь", "спрей")),
    "mozzarella": IngredientSpec("mozzarella", "моцарелла", "g", ("моцарелла", "моцареллы", "mozzarella"), ("рассол", "салат", "соус", "шарик", "мини", "перлини", "пикколо", "фиор ди латте")),
})
# Identity-only aliases: never map cooked rice, cooked chicken, cloves to bulbs,
# canned tomatoes to fresh tomatoes, or a volume of dry food to its mass.
IDENTITY_ALIASES = {"dry_rice": "rice"}
SPECS.update({
    "dry_wholegrain_spelt_elbows": IngredientSpec("dry_wholegrain_spelt_elbows", "макароны ц/з из полбы рожки", "g", ('макароны ц/з из полбы "рожки"',), ("готов", "соус", "отвар")),
    "prepared_dijon_mustard": IngredientSpec("prepared_dijon_mustard", "горчица дижонская", "g", ('горчица "дижонская"',), ("порош", "сух", "соус")),
    "salt": IngredientSpec("salt", "соль", "g", ("соль поваренная", "соль пищевая", "соль морская", "соль экстра", "соль йодированная сорт экстра"), ("смесь", "приправ", "для ванн", "конфет", "солев")),
    "sugar": IngredientSpec("sugar", "сахар белый", "g", ("сахар белый", "сахар-песок", "сахар песок"), ("ванил", "тростник", "коричнев", "пудра", "кусков")),
    "brown_sugar": IngredientSpec("brown_sugar", "сахар тростниковый", "g", ("сахар тростниковый", "сахар коричневый"), ("пудра", "ванил", "кусков")),
    "baking_powder": IngredientSpec("baking_powder", "разрыхлитель", "g", ("разрыхлитель",), ("смесь для",)),
    "all_purpose_flour": IngredientSpec("all_purpose_flour", "мука пшеничная", "g", ("мука пшеничная", "пшеничная мука"), ("цельнозер", "блин", "самопод", "смесь", "крупчат", "макарон", "высокобел"), ("мука",)),
    "rolled_oats": IngredientSpec("rolled_oats", "хлопья овсяные", "g", ("хлопья овсяные", "овсяные хлопья", "геркулес"), ("моменталь", "быстрого", "сахар", "смесь", "отруби", "не требующ", "медом", "мед", "хрустящ"), ("хлопья",)),
    "cinnamon": IngredientSpec("cinnamon", "корица молотая", "g", ("корица молотая", "молотая корица"), ("сахар", "смесь", "палоч")),
    "black_pepper": IngredientSpec("black_pepper", "перец черный молотый", "g", ("перец черный молотый", "черный молотый перец"), ("смесь", "горош")),
    "garlic_powder": IngredientSpec("garlic_powder", "чеснок сушеный", "g", ("чеснок сушеный молотый", "чеснок молотый", "чеснок гранулированный"), ("смесь", "соль")),
    "dried_basil": IngredientSpec("dried_basil", "базилик сушеный", "g", ("базилик сушеный",), ("смесь",)),
    "dried_oregano": IngredientSpec("dried_oregano", "орегано", "g", ("орегано",), ("свеж", "смесь", "масло")),
    "dried_parsley": IngredientSpec("dried_parsley", "петрушка сушеная", "g", ("петрушка сушеная",), ("смесь",)),
    "dried_rosemary": IngredientSpec("dried_rosemary", "розмарин сушеный", "g", ("розмарин сушеный",), ("смесь",)),
    "cayenne_pepper": IngredientSpec("cayenne_pepper", "перец кайенский", "g", ("перец кайенский", "кайенский перец"), ("смесь", "соус")),
    "mustard_powder": IngredientSpec("mustard_powder", "горчичный порошок", "g", ("горчичный порошок", "горчица порошок"), ("смесь",)),
    "dry_whole_wheat_spaghetti": IngredientSpec("dry_whole_wheat_spaghetti", "спагетти цельнозерновые", "g", ("спагетти цельнозерновые", "цельнозерновые спагетти"), ("готов", "рисов", "безглютен")),
    "dry_macaroni": IngredientSpec("dry_macaroni", "макароны рожки", "g", ("макароны рожки", "рожки"), ("цельнозер", "рисов", "греч", "безглютен", "без глют", "ц/з", "полб", "готов", "соус")),
    "frozen_spinach": IngredientSpec("frozen_spinach", "шпинат замороженный", "g", ("шпинат замороженный", "шпинат резаный замороженный", "шпинат измельченный замороженный"), ("сливк", "соус", "смесь", "пюре")),
    "onion": IngredientSpec("onion", "лук репчатый", "g", ("лук репчатый", "репчатый лук"), ("сушен", "зелен", "жарен", "смесь", "заморож")),
    "garlic": IngredientSpec("garlic", "чеснок", "g", ("чеснок",), ("сушен", "молот", "гранул", "порош", "смесь", "приправ", "соль", "масло")),
    "banana": IngredientSpec("banana", "бананы", "g", ("бананы", "банан"), ("сушен", "чипс", "конфет", "смесь", "заморож")),
    "zucchini": IngredientSpec("zucchini", "кабачки", "g", ("кабачки", "кабачок", "цукини"), ("смесь", "заморож", "икра", "жарен")),
    "bell_pepper": IngredientSpec("bell_pepper", "перец сладкий", "g", ("перец сладкий", "сладкий перец"), ("смесь", "заморож", "фарширов")),
    "green_bell_pepper": IngredientSpec("green_bell_pepper", "перец зеленый сладкий", "g", ("перец зеленый сладкий", "перец сладкий зеленый"), ("смесь", "заморож", "фарширов", "красн", "желт", "оранж")),
    "fresh_basil": IngredientSpec("fresh_basil", "базилик свежий", "g", ("базилик свежий", "базилик зеленый"), ("сушен", "смесь", "масло")),
    "raspberry": IngredientSpec("raspberry", "малина", "g", ("малина",), ("смесь", "сушен", "сублим", "варень", "джем", "заморож", "протерт", "сахар", "ассорти")),
    "celery": IngredientSpec("celery", "сельдерей стеблевой", "g", ("сельдерей стеблевой", "стебли сельдерея"), ("корень", "смесь", "сушен")),
    "vanilla_extract": IngredientSpec("vanilla_extract", "экстракт ванили", "ml", ("экстракт ванили", "ванильный экстракт"), ("ароматизатор", "сахар", "паста")),
})
SPECS.update({
    "tomato_pasta_sauce": IngredientSpec("tomato_pasta_sauce", "соус для макарон с кусочками томатов", "g",
        ("соус для макарон с кусочками томатов", "соус томатный с итальянскими травами"),
        ("слив", "сыр", "гриб", "мяс", "болоньез", "барбекю", "сальса"), ("соус",)),
    "water": IngredientSpec("water", "вода питьевая негазированная", "ml",
        ("вода питьевая негазированная", "вода родниковая негазированная"),
        ("вкус", "сок", "лечеб", "детск")),
})
PROCESSED = ("соус", "салат", "суп", "каша", "мука", "лапша", "напиток", "десерт", "котлет", "паниров", "копчен", "консерв", "маринован", "хлопья", "пюре", "готов", "вялен", "с овощами", "с соусом", "шоколад", "клубнич", "конфет", "семена ", "для ванн", "сэндвич", "чипсы", "клаб-", "по-грузин", "отварн")


def resolve_ingredient(value: str) -> str:
    if value in IDENTITY_ALIASES:
        return IDENTITY_ALIASES[value]
    if value in SPECS:
        return value
    normalized = clean_text(value)
    for key, spec in SPECS.items():
        if normalized in {clean_text(alias) for alias in (*spec.aliases, spec.query)}:
            return key
    raise ValueError("Ingredient is outside the reviewed retail dictionary")


# The reviewed generic rice ingredient permits brown/wild rice. This is an
# identity rule, not a claim about cooking time or substitution in every recipe.
_PLAIN_RICE_BLEND = re.compile(
    r'смесь риса (?:бурого и дикого|дикого и бурого)'
    r'(?: \(пакетики\))?(?:,? \d+(?:[.,]\d+)? (?:г|кг|g|kg))?'
)


def _variant_decision(ingredient_id: str, name: str, requirements: ProductRequirements) -> MatchDecision | None:
    """Run after incompatible/processed forms are rejected; never promote fuzzy hits."""
    if ingredient_id == "rice" and name.startswith("смесь риса "):
        if _PLAIN_RICE_BLEND.fullmatch(name):
            return MatchDecision(status="accepted", method="alias", reason="Смесь бурого и дикого риса без названных добавок")
        return MatchDecision(status="review", method="rule", reason="Нужно уточнить состав смеси риса и требования рецепта")
    if ingredient_id == "rice" and re.match(r"рис\b", name) and re.search(r"\b(?:с|со)\s", name):
        return MatchDecision(status="review", method="rule", reason="Рис с добавками требует проверки состава и рецепта")
    if ingredient_id == "tomato" and requirements.tomato_variety == "ask" and re.match(r"(?:томаты|помидоры|tomatoes|tomato|cherry tomatoes)\b", name) and re.search(r"\b(?:черри|cherry|мини)\b", name):
        return MatchDecision(status="review", method="rule", reason="Размер и разновидность томатов нужно согласовать с рецептом")
    return None


def match_product(ingredient_id: str, title: str, *, composition: str | None = None,
                  requirements: ProductRequirements | None = None) -> MatchDecision:
    spec = SPECS[ingredient_id]
    name = clean_text(title)
    if any(word in name for word in (*[w for w in PROCESSED if w not in spec.allowed_processed], *spec.blocked)):
        return MatchDecision(status="rejected", method="rule", reason="Different ingredient or processed product")
    requirements = requirements or ProductRequirements()
    constrained = check_requirements(ingredient_id, title, composition=composition, requirements=requirements)
    if constrained is not None:
        return constrained
    variant = _variant_decision(ingredient_id, name, requirements)
    if variant is not None:
        return variant
    if ingredient_id == "chicken_breast":
        generic_fillet = breast_from_composition(title, composition)
        if generic_fillet is not None:
            return generic_fillet
        # Bone-in breast is not a boneless ingredient; do not infer edible yield.
        accepted = "филе" in name and "груд" in name and ("цып" in name or "кур" in name)
    else:
        accepted = False
    for alias in spec.aliases:
        pattern = r"(?<!\w)" + re.escape(clean_text(alias)) + r"(?!\w)"
        match = re.search(pattern, name)
        if match:
            if ingredient_id in {"olive_oil", "ground_beef"}:
                # Ingredient names inside another product are not its identity.
                if match.start() != 0:
                    continue
                if re.search(r"\b(?:с|со|и)\s", name[match.end():]):
                    return MatchDecision(status="review", method="rule", reason="Дополнительные ингредиенты требуют проверки состава")
            if ingredient_id == "firm_tofu" and not any(word in name for word in ("тверд", "плотн", "firm")):
                return MatchDecision(status="review", method="rule", reason="Tofu firmness is not stated")
            if ingredient_id != "chicken_breast" or "филе" in name:
                return MatchDecision(status="accepted", method="exact" if name == clean_text(alias) else "alias", reason="Reviewed ingredient name")
    if accepted:
        return MatchDecision(status="accepted", method="alias", reason="Boneless breast fillet name")
    score = max(SequenceMatcher(None, name, clean_text(alias)).ratio() for alias in spec.aliases)
    if score >= 0.70:
        return MatchDecision(status="review", method="fuzzy", reason="Text similarity requires human confirmation")
    return MatchDecision(status="rejected", method="rule", reason="No reviewed name match")
