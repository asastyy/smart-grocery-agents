"""One reusable deficit-to-product view for recipes and planned menus."""
import os
import streamlit as st

from smart_grocery.retail.export import preview_csv, preview_rows
from smart_grocery.retail.preview import ResilientProvider, build_purchase_preview
from smart_grocery.retail.snapshot import expanded_snapshot_provider
from smart_grocery.retail.vkusvill import VkusVillProvider
from smart_grocery.retail.mcp import MCPClient


def render_purchase_preview(balances, *, allergies=(), currency='RUB', key='purchase', recipe_id=None, measurements=()):
    st.markdown('#### Предложения для недостающих продуктов')
    live = st.button('Обновить предложения', key=f'{key}_refresh')
    signature = (tuple((x.ingredient_id, str(x.required_quantity), str(x.inventory_quantity), x.unit, x.unit_compatible)
                       for x in balances), tuple(allergies), currency, recipe_id, tuple(m.model_dump_json() for m in measurements))
    cache = st.session_state.get(f'{key}_cache')
    if live or cache is None or cache['signature'] != signature:
        provider = expanded_snapshot_provider()
        mode = 'snapshot'
        if live:
            provider = ResilientProvider(VkusVillProvider(MCPClient(token=os.getenv('VKUSVILL_ACCESS_TOKEN')), enrich_details=True, search_limit=10), provider)
            mode = 'mixed'
        try:
            with st.spinner('Получаем предложения…'):
                preview = build_purchase_preview(balances, provider, allergies=allergies, currency=currency, mode=mode, recipe_id=recipe_id, measurements=measurements)
            st.session_state[f'{key}_cache'] = {'signature': signature, 'preview': preview}
        finally:
            provider.close()
    else:
        preview = cache['preview']
    st.caption(f'Расчет на {preview.generated_at:%d.%m.%Y %H:%M} UTC. Нажмите обновление для нового запроса.')
    st.caption('Цены за целые упаковки. Снимки сохраняют исходную дату; наличие и состав требуют проверки.')
    if any('provider_unavailable' in line.issues for line in preview.lines):
        st.info('Часть свежих данных недоступна. Для доступных позиций показаны сохраненные предложения с исходной датой.')
    rows = preview_rows(preview)
    columns = ['Ингредиент', 'Докупить', 'Единица', 'Товар', 'Упаковок', 'Каталожная оценка', 'Проверка']
    st.dataframe([{key: row[key] for key in columns} for row in rows], hide_index=True)
    with st.expander('Товары, даты и источники цен'):
        details = ['Ингредиент', 'Товар', 'Размер упаковки', 'Цена упаковки', 'Дата предложения UTC', 'Источник', 'Ссылка', 'Состав из карточки', 'Количество для магазина', 'Единица магазина', 'Основание перевода', 'Дата измерения UTC', 'Аллергены: текст карточки']
        st.dataframe([{key: row[key] for key in details} for row in rows], hide_index=True,
                     column_config={'Ссылка': st.column_config.LinkColumn('Ссылка')})
    currency_label = '₽' if preview.currency == 'RUB' else preview.currency
    st.write(f'Каталожная сумма известных строк: {preview.catalogue_subtotal:.2f} {currency_label}')
    st.write('Полная подтвержденная стоимость: неизвестна' if preview.confirmed_total is None
             else f'Подтвержденная стоимость: {preview.confirmed_total:.2f} {currency_label}')
    st.download_button('Скачать покупки CSV', preview_csv(preview), file_name='shopping-list.csv',
                       mime='text/csv', key=f'{key}_csv')
    st.download_button('Скачать расчет JSON', preview.model_dump_json(indent=2), file_name='shopping-preview.json',
                       mime='application/json', key=f'{key}_json')
