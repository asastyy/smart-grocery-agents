"""One reusable deficit-to-product view for recipes and planned menus."""
import os
import hashlib
import json
from decimal import Decimal
import streamlit as st

from smart_grocery.formatting import format_quantity
from smart_grocery.retail.export import preview_csv, preview_rows, review_message
from smart_grocery.retail.preview import ResilientProvider, UnaggregatedNeeds, build_purchase_preview
from smart_grocery.retail.snapshot import expanded_snapshot_provider
from smart_grocery.retail.vkusvill import VkusVillProvider
from smart_grocery.retail.mcp import MCPClient
from smart_grocery.retail.lavka import LavkaProvider
from smart_grocery.retail.lavka_mcp import LavkaMCPClient
from smart_grocery.retail.matching import resolve_ingredient
from smart_grocery.retail.requirements import ProductRequirements
from smart_grocery.retail.recipe_requirements import recipe_requirements, apply_recipe_requirements, RecipeRequirementConflict
from smart_grocery.catalog.reviewed_ui import NAMES


def render_product_requirements(balances, key, source_fields=None):
    source_fields = source_fields or {}
    ids = set()
    for item in balances:
        if item.missing_quantity <= 0:
            continue
        try:
            ids.add(resolve_ingredient(item.ingredient_id))
        except ValueError:
            pass
    affected = ids & {'tomato', 'rice', 'milk', 'chicken_breast'}
    result = {}
    if not affected:
        return result
    with st.expander('Требования к товарам'):
        if 'tomato' in affected:
            choices = {'Уточнять разновидность': 'ask', 'Любые свежие': 'any', 'Обычные помидоры': 'regular', 'Только черри': 'cherry'}
            locked = source_fields.get('tomato', {}).get('tomato_variety')
            value = st.selectbox('Помидоры', list(choices), index=list(choices.values()).index(locked or 'ask'), disabled=locked is not None, key=f'{key}_tomato_kind')
            result['tomato'] = ProductRequirements(tomato_variety=choices[value])
        if 'rice' in affected:
            choices = {'Любой вид': 'any', 'Уточнять вид': 'ask', 'Белый': 'white', 'Бурый': 'brown', 'Черный': 'black'}
            locked = source_fields.get('rice', {}).get('rice_variety')
            value = st.selectbox('Вид риса', list(choices), index=list(choices.values()).index(locked or 'any'), disabled=locked is not None, key=f'{key}_rice_kind')
            result['rice'] = ProductRequirements(rice_variety=choices[value])
        if 'milk' in affected:
            choices = {'Любая обработка': 'any', 'Уточнять обработку': 'ask', 'Пастеризованное': 'pasteurized', 'Ультрапастеризованное': 'uht'}
            fields = source_fields.get('milk', {})
            locked = fields.get('milk_processing')
            value = st.selectbox('Молоко', list(choices), index=list(choices.values()).index(locked or 'any'), disabled=locked is not None, key=f'{key}_milk_processing')
            fat = None
            fixed_fat = fields.get('milk_fat_percent')
            if fields.get('milk_fat_class') == 'nonfat':
                st.caption('По рецепту: обезжиренное молоко')
            elif fixed_fat is not None:
                fat = fixed_fat
                st.caption(f'По рецепту: жирность молока {fixed_fat}%')
            elif st.checkbox('Задать жирность молока', key=f'{key}_milk_fat_enabled'):
                fat = Decimal(str(st.number_input('Жирность, %', min_value=0.0, max_value=100.0, value=3.2, step=0.1, key=f'{key}_milk_fat')))
            result['milk'] = ProductRequirements(milk_processing=choices[value], milk_fat_percent=fat)
        if 'chicken_breast' in affected:
            choices = {'Уточнять специи': 'ask', 'Без специй': 'plain', 'Специи допускаются': 'allowed'}
            value = st.selectbox('Куриная грудка', list(choices), key=f'{key}_seasoning')
            result['chicken_breast'] = ProductRequirements(seasoning=choices[value])
    return result


def render_purchase_preview(balances, *, allergies=(), currency='RUB', key='purchase', recipe_id=None, measurements=(), use_references=False, inventory_source="unknown", snapshot_factory=None, quote_context="default", source_choices=(), retail_units=None, reference_overrides=(), recipe_ids=()):
    balances = list(balances)
    st.markdown('#### Цены и упаковки')
    source_fields, evidence = {}, []
    if snapshot_factory is None:
        deficit_ids = set()
        for item in balances:
            if item.missing_quantity > 0:
                try:
                    deficit_ids.add(resolve_ingredient(item.ingredient_id))
                except ValueError:
                    pass
        try:
            source_fields, evidence = recipe_requirements(tuple(recipe_ids) + ((recipe_id,) if recipe_id else ()), ingredient_ids=deficit_ids)
        except RecipeRequirementConflict as error:
            st.session_state.pop(f'{key}_cache', None)
            st.warning(str(error))
            return
        context = hashlib.sha256(json.dumps(evidence, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12] if evidence else ''
        if evidence:
            with st.expander('Требования из рецептов'):
                for item in evidence:
                    st.write(item['selected_text'])
                    st.link_button('Источник рецепта', item['source'])
        requirements = apply_recipe_requirements(render_product_requirements(balances, f'{key}_{recipe_id or "menu"}' + (f'_{context}' if context else ''), source_fields), source_fields)
    else:
        # Fixed control variants have their own reviewed, explicit source choices.
        requirements = {}
    retailer = st.selectbox('Магазин для расчета', ['ВкусВилл', 'Яндекс Лавка'], key=f'{key}_store') if snapshot_factory is None else 'ВкусВилл'
    lavka_client = LavkaMCPClient() if retailer == 'Яндекс Лавка' else None
    if lavka_client is not None:
        if lavka_client.configuration_status() != 'configured_not_verified':
            st.session_state.pop(f'{key}_cache', None)
            st.info('Лавка пока не настроена. Подключите сессию и адрес доставки или выберите ВкусВилл.')
            st.link_button('Настройка Лавки', 'https://github.com/asastyy/smart-grocery-agents/blob/main/docs/LAVKA_INTEGRATION.md')
            return
        st.caption('Экспериментальная Лавка: поиск и карточки по настроенному адресу.')
    live = st.button('Обновить предложения', key=f'{key}_refresh', disabled=snapshot_factory is not None)
    signature = (retailer, lavka_client.revision() if lavka_client else None, tuple((x.ingredient_id, str(x.required_quantity), str(x.inventory_quantity), x.unit, x.unit_compatible)
                       for x in balances), tuple(allergies), currency, recipe_id, tuple(m.model_dump_json() for m in measurements), use_references, inventory_source, quote_context, tuple(source_choices), tuple(sorted((retail_units or {}).items())), tuple(r.model_dump_json() for r in reference_overrides), tuple((k, v.model_dump_json()) for k, v in sorted(requirements.items())), json.dumps(evidence, sort_keys=True))
    cache = st.session_state.get(f'{key}_cache')
    if lavka_client and not live and (cache is None or cache['signature'] != signature):
        st.session_state.pop(f'{key}_cache', None)
        st.info('Нажмите «Обновить предложения», чтобы проверить Лавку по настроенному адресу.')
        return
    if live or cache is None or cache['signature'] != signature:
        provider = snapshot_factory() if snapshot_factory is not None else expanded_snapshot_provider()
        if isinstance(provider, VkusVillProvider):
            provider.requirements = requirements
        mode = 'snapshot'
        if lavka_client is not None:
            provider.close()
            provider = LavkaProvider(lavka_client, requirements=requirements)
            mode = 'live'
        elif live:
            provider = ResilientProvider(VkusVillProvider(MCPClient(token=os.getenv('VKUSVILL_ACCESS_TOKEN')), enrich_details=True, search_limit=10, requirements=requirements), provider)
            mode = 'mixed'
        try:
            with st.spinner('Получаем предложения…'):
                preview = build_purchase_preview(balances, provider, allergies=allergies, currency=currency, mode=mode, recipe_id=recipe_id, measurements=measurements, use_references=use_references, inventory_source=inventory_source, calculation_context=quote_context, source_choices=source_choices, retail_units=retail_units, reference_overrides=reference_overrides, requirements=requirements, recipe_requirement_evidence=evidence)
            st.session_state[f'{key}_cache'] = {'signature': signature, 'preview': preview}
        except UnaggregatedNeeds:
            st.session_state.pop(f'{key}_cache', None)
            st.error('Один продукт указан несколько раз. Расчет покупки остановлен, чтобы не учесть запасы и упаковки повторно.')
            return
        finally:
            provider.close()
    else:
        preview = cache['preview']
    dates = [line.catalogue_quote.offer.retrieved_at for line in preview.lines if line.catalogue_quote]
    if dates:
        first, last = min(dates), max(dates)
        period = f"{first:%d.%m.%Y}" if first.date() == last.date() else f"{first:%d.%m.%Y} – {last:%d.%m.%Y}"
        st.caption(f"Цены за упаковку · {period} · Наличие и состав не подтверждены")
    if any('provider_unavailable' in line.issues for line in preview.lines):
        st.info('Лавка не подтвердила часть предложений. Неизвестные цены и наличие не заменяются данными ВкусВилла.' if lavka_client else 'Часть свежих данных недоступна. Для доступных позиций показаны сохраненные предложения с исходной датой.')
    if preview.match_reviews:
        with st.expander('Другие варианты'):
            review_rows = [{'Ингредиент': NAMES.get(x.ingredient_id, x.ingredient_id), 'Товар': x.title,
                            'Что уточнить': review_message(x.message), 'Ссылка': str(x.url) if x.url else ''}
                           for x in preview.match_reviews]
            st.dataframe(review_rows, hide_index=True, column_config={'Ссылка': st.column_config.LinkColumn('Ссылка', display_text='Открыть', width='small'),
                                                                          'Что уточнить': st.column_config.TextColumn('Что уточнить', width='large')})
    rows = preview_rows(preview)
    columns = ['Ингредиент', 'Способ расчета массы', 'Докупить', 'Единица', 'Товар', 'Упаковок', 'Каталожная оценка', 'Проверка']
    display_rows = [{key: row[key] for key in columns} for row in rows]
    for row in display_rows:
        if row['Докупить'] is not None:
            row['Докупить'] = format_quantity(row['Докупить'])
        row['Упаковок'] = str(row['Упаковок']) if row['Упаковок'] is not None else '—'
        for key, value in row.items():
            if value is None:
                row[key] = '—'
    st.dataframe(display_rows, hide_index=True,
                 column_order=("Ингредиент", "Докупить", "Единица", "Товар", "Упаковок", "Каталожная оценка", "Проверка"),
                 column_config={"Упаковок": st.column_config.TextColumn("Упаковок", width="small"),
                                "Каталожная оценка": st.column_config.TextColumn("Сумма"),
                                "Единица": st.column_config.TextColumn("Ед.", width="small")})
    with st.expander('Товары, даты и источники цен'):
        details = ['Ингредиент', 'Способ расчета массы', 'Товар', 'Размер упаковки', 'Единица упаковки', 'Цена упаковки', 'Дата предложения UTC', 'Источник', 'Ссылка', 'Состав из карточки', 'Количество для магазина', 'Единица магазина', 'Основание перевода', 'Дата измерения UTC', 'Аллергены: текст карточки', 'Справочник массы', 'Дата справочника UTC', 'Справочная масса, г', 'Справочный объем, мл', 'Проверка', 'Происхождение запасов', 'product_id', 'Магазин', 'Наличие', 'Область проверки наличия']
        detail_rows = []
        for row in rows:
            detail = {column: row[column] if row[column] is not None else '—' for column in details}
            detail['Источник'] = row['Источник'] if row['Товар'] is not None else '—'
            detail['Ссылка'] = row['Ссылка'] or ''
            detail_rows.append(detail)
        st.dataframe(detail_rows, hide_index=True,
                     column_config={'Ссылка': st.column_config.LinkColumn('Ссылка')})
    currency_label = '₽' if preview.currency == 'RUB' else preview.currency
    if preview.uses_reference_equivalents:
        st.caption('Вес и стоимость части позиций рассчитаны по справочнику.')
    needed = [line for line in preview.lines if line.missing_quantity > 0]
    st.caption(f'С ценой — {sum(line.catalogue_quote is not None for line in needed)} из {len(needed)}.')
    if preview.catalogue_total is not None:
        st.write(f'Оценка всей покупки по каталогу: {preview.catalogue_total:.2f} {currency_label}')
    elif any(line.catalogue_quote is not None for line in needed):
        st.write(f'Каталожная сумма известных строк: {preview.catalogue_subtotal:.2f} {currency_label}')
    else:
        st.write('Каталожная сумма известных строк: нет данных')
    if preview.confirmed_total is not None:
        st.write(f'Подтвержденная стоимость: {preview.confirmed_total:.2f} {currency_label}')
    downloads = st.container(horizontal=True)
    downloads.download_button('Список покупок · CSV', preview_csv(preview), file_name='shopping-list.csv',
                       mime='text/csv', key=f'{key}_csv')
    downloads.download_button('Расчет · JSON', preview.model_dump_json(indent=2), file_name='shopping-preview.json',
                       mime='application/json', key=f'{key}_json')
