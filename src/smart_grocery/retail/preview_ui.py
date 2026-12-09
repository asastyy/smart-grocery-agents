"""One reusable deficit-to-product view for recipes and planned menus."""
import os
from decimal import Decimal
import streamlit as st

from smart_grocery.retail.export import preview_csv, preview_rows
from smart_grocery.retail.preview import ResilientProvider, UnaggregatedNeeds, build_purchase_preview
from smart_grocery.retail.snapshot import expanded_snapshot_provider
from smart_grocery.retail.vkusvill import VkusVillProvider
from smart_grocery.retail.mcp import MCPClient


def render_purchase_preview(balances, *, allergies=(), currency='RUB', key='purchase', recipe_id=None, measurements=(), use_references=False, inventory_source="unknown", snapshot_factory=None, quote_context="default", source_choices=(), retail_units=None, reference_overrides=()):
    st.markdown('#### Предложения для недостающих продуктов')
    live = st.button('Обновить предложения', key=f'{key}_refresh', disabled=snapshot_factory is not None)
    signature = (tuple((x.ingredient_id, str(x.required_quantity), str(x.inventory_quantity), x.unit, x.unit_compatible)
                       for x in balances), tuple(allergies), currency, recipe_id, tuple(m.model_dump_json() for m in measurements), use_references, inventory_source, quote_context, tuple(source_choices), tuple(sorted((retail_units or {}).items())), tuple(r.model_dump_json() for r in reference_overrides))
    cache = st.session_state.get(f'{key}_cache')
    if live or cache is None or cache['signature'] != signature:
        provider = snapshot_factory() if snapshot_factory is not None else expanded_snapshot_provider()
        mode = 'snapshot'
        if live:
            provider = ResilientProvider(VkusVillProvider(MCPClient(token=os.getenv('VKUSVILL_ACCESS_TOKEN')), enrich_details=True, search_limit=10), provider)
            mode = 'mixed'
        try:
            with st.spinner('Получаем предложения…'):
                preview = build_purchase_preview(balances, provider, allergies=allergies, currency=currency, mode=mode, recipe_id=recipe_id, measurements=measurements, use_references=use_references, inventory_source=inventory_source, calculation_context=quote_context, source_choices=source_choices, retail_units=retail_units, reference_overrides=reference_overrides)
            st.session_state[f'{key}_cache'] = {'signature': signature, 'preview': preview}
        except UnaggregatedNeeds:
            st.session_state.pop(f'{key}_cache', None)
            st.error('Один продукт указан несколько раз. Расчет покупки остановлен, чтобы не учесть запасы и упаковки повторно.')
            return
        finally:
            provider.close()
    else:
        preview = cache['preview']
    st.caption(f'Расчет на {preview.generated_at:%d.%m.%Y %H:%M} UTC. Нажмите обновление для нового запроса.')
    dates = [line.catalogue_quote.offer.retrieved_at for line in preview.lines if line.catalogue_quote]
    if dates:
        st.caption(f'Даты цен источника: {min(dates):%d.%m.%Y %H:%M} — {max(dates):%d.%m.%Y %H:%M} UTC.')
    st.markdown('<span class="sg-badge sg-badge-review">требует проверки</span> Цены за целые упаковки. Снимки сохраняют исходную дату; наличие и состав требуют проверки.', unsafe_allow_html=True)
    if any('provider_unavailable' in line.issues for line in preview.lines):
        st.info('Часть свежих данных недоступна. Для доступных позиций показаны сохраненные предложения с исходной датой.')
    rows = preview_rows(preview)
    columns = ['Ингредиент', 'Докупить', 'Товар', 'Упаковок', 'Каталожная оценка', 'Проверка']
    display_rows = [{key: row[key] for key in columns} for row in rows]
    for row in display_rows:
        if 'Докупить' in row and row['Докупить'] is not None and row['Докупить'] != '—':
            try:
                val_str = str(row['Докупить']).replace(',', '.')
                row['Докупить'] = f"{round(float(val_str), 1):g}".replace('.', ',')
            except Exception:
                pass
        for k, v in row.items():
            if v is None: 
                row[k] = '—'
    st.dataframe(display_rows, hide_index=True,
                 column_config={"Упаковок": st.column_config.NumberColumn("Упаковок", format="%d")})
    with st.expander('Паспорт товара: ссылки, даты, состав (технические данные)'):
        details = ['Ингредиент', 'Товар', 'Размер упаковки', 'Единица упаковки', 'Цена упаковки', 'Дата предложения UTC', 'Источник', 'Ссылка', 'Состав из карточки', 'Количество для магазина', 'Единица магазина', 'Основание перевода', 'Дата измерения UTC', 'Аллергены: текст карточки', 'Справочник массы', 'Дата справочника UTC', 'Справочная масса, г', 'Справочный объем, мл', 'Проверка', 'Происхождение запасов', 'product_id', 'Магазин', 'Наличие', 'Область проверки наличия']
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
        st.caption('Есть справочные массы: количество упаковок и стоимость приблизительны. Взвешивание имеет приоритет.')
    needed = [line for line in preview.lines if line.missing_quantity > 0]
    st.caption(f'Оценено строк покупки: {sum(line.catalogue_quote is not None for line in needed)} из {len(needed)}.')
    badge_est = '<span class="sg-badge sg-badge-estimate">оценка</span>'
    badge_conf = '<span class="sg-badge sg-badge-confirmed">подтверждено</span>'
    if preview.catalogue_total is not None:
        st.markdown(f'{badge_est} Оценка всей покупки по каталогу: {preview.catalogue_total:.2f} {currency_label}', unsafe_allow_html=True)
    elif any(line.catalogue_quote is not None for line in needed):
        st.markdown(f'{badge_est} Каталожная сумма известных строк: {preview.catalogue_subtotal:.2f} {currency_label}', unsafe_allow_html=True)
    else:
        st.markdown(f'{badge_est} Каталожная сумма известных строк: нет данных', unsafe_allow_html=True)
    
    if preview.confirmed_total is not None:
        st.markdown(f'{badge_conf} Подтвержденная стоимость: {preview.confirmed_total:.2f} {currency_label}', unsafe_allow_html=True)
    else:
        st.markdown(f'{badge_est} Полная подтвержденная стоимость: неизвестна', unsafe_allow_html=True)
    st.download_button('Скачать покупки CSV', preview_csv(preview), file_name='shopping-list.csv',
                       mime='text/csv', key=f'{key}_csv')
    st.download_button('Скачать расчет JSON', preview.model_dump_json(indent=2), file_name='shopping-preview.json',
                       mime='application/json', key=f'{key}_json')
