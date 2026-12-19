"""Paged recipe browser backed by SQLite; never load the whole catalogue in UI."""
from collections import Counter
import math
import streamlit as st

from smart_grocery.catalog.search import verified_names

from smart_grocery.catalog.database import DEFAULT_DB,database_report,ensure_database,get_recipe,search_catalog

ISSUES={
 'unresolved_quantities_or_units':'Не все количества и единицы определены',
 'unknown_servings':'Не указано точное число порций',
 'unknown_total_time':'Не указано однозначное время',
 'source_quality_warning':'Источник помечен как требующий доработки',
 'additional_wait_time_requires_review':'В инструкции есть дополнительное ожидание',
 'unresolved_instruction_template':'Нужна проверка разметки инструкции',
 'ingredient_quantity_alignment':'Количество позиций и количеств в источнике различается',
 'unknown_ingredient':'Часть ингредиентов неизвестна',
 'partial_instructions':'Инструкция неполная',
 'unsupported_ingredient_structure':'Структуру ингредиентов нужно проверить',
}
MODES={'Все рецепты':'all','Есть порции и время':'metadata','Все количества определены':'quantified','Без структурных блокеров':'ready'}


@st.cache_data(ttl=60,show_spinner=False)
def cached_search(query,provider,quality,page,db_mtime):
    return search_catalog(query,provider,quality,page=page)


def render_catalog():
    dataset = st.radio('Набор рецептов', ['Подготовленные 50', 'Поисковый каталог'], index=1, horizontal=True, key='catalog_dataset')
    if dataset == 'Подготовленные 50':
        from smart_grocery.catalog.reviewed_ui import render_reviewed_catalog
        render_reviewed_catalog()
        return
    st.subheader('Рецепты')
    if not DEFAULT_DB.exists() and list(DEFAULT_DB.parent.glob('catalog*.building.sqlite')):
        st.info('Идет подготовка поискового индекса каталога.');return
    path=ensure_database()
    report=database_report(path)
    totals=report['by_source']
    st.caption(f"В каталоге: {report['catalog_records']:,} рецептов".replace(',',' '))
    st.caption('Food.com и Wikibooks · импортированные рецепты. Безопасность при аллергиях не подтверждена.')
    if 'sample' in report['source_scope'].casefold():
        st.caption('В демо доступна часть каталога Food.com.')
    query=st.text_input('Поиск по названию или ингредиенту',key='catalog_query',
                        placeholder='Борщ, куриный суп или chicken soup')
    with st.expander('Фильтры каталога'):
        left,right=st.columns(2)
        source=left.selectbox('Источник',['Все источники',*sorted(totals)])
        mode=right.selectbox('Полнота данных',list(MODES))
    signature=(query,source,mode)
    if st.session_state.get('catalog_signature')!=signature:
        st.session_state.catalog_page=1;st.session_state.catalog_signature=signature
    provider=None if source=='Все источники' else source
    # Read one page of titles, then a single selected recipe; JSON stays on disk.
    page=int(st.session_state.get('catalog_page',1))
    total,rows=cached_search(query,provider,MODES[mode],page,path.stat().st_mtime_ns)
    if not total:
        st.info('Рецепты не найдены.');return
    pages=math.ceil(total/50)
    page=int(st.number_input('Страница',min_value=1,max_value=max(1,pages),step=1,key='catalog_page'))
    if page!=int(st.session_state.get('catalog_rendered_page',0)):
        total,rows=cached_search(query,provider,MODES[mode],page,path.stat().st_mtime_ns)
    st.session_state.catalog_rendered_page=page
    st.caption(f'Найдено: {total:,} · страница {page} из {pages}'.replace(',',' '))
    translations = verified_names()

    def result_label(row):
        title = row['title']
        label = f"{translations[title]} ({title})" if title in translations else title
        suffix = " · по составу" if row.get("tier") == 4 else ""
        return f"{label} · {row['provider']}{suffix}"

    labels = {row['recipe_id']: result_label(row) for row in rows}
    # Identical titles from the same source must still select distinct records.
    counts = Counter(labels.values())
    seen = Counter()
    for key, label in labels.items():
        if counts[label] > 1:
            seen[label] += 1
            labels[key] = f"{label} · {seen[label]}"
    if st.session_state.get('catalog_selection') != (signature, page):
        st.session_state.pop('catalog_result', None)
        st.session_state.catalog_selection = (signature, page)
    selected = st.selectbox('Блюдо', list(labels), format_func=labels.get, key='catalog_result')
    recipe = get_recipe(selected, path)
    if recipe is None:
        return
    original = recipe['title']
    st.subheader(translations.get(original, original))
    if original in translations:
        st.caption(original)
    servings=recipe['servings'] or 'не указаны'
    minutes=f"{recipe['cook_minutes']} мин" if recipe['cook_minutes'] is not None else 'не указано'
    st.caption(f'Порции: {servings} · Время по источнику: {minutes}')
    if recipe['quality']['issues']:
        st.markdown('<span class="sg-badge sg-badge-review">требует проверки</span> ' + ' · '.join(ISSUES.get(x,x) for x in recipe['quality']['issues']), unsafe_allow_html=True)
    if recipe['provenance']['provider']=='Food.com':
        st.caption('В исходной выгрузке многие количества не имеют единиц. Число без единицы не считается штуками.')
    st.markdown('#### Ингредиенты')
    for item in recipe['ingredient_details']:st.write('• '+item['text'])
    st.markdown('#### Приготовление')
    for n,step in enumerate(recipe['instructions'] or [],1):st.write(f'{n}. {step}')
    st.link_button('Открыть источник',recipe['source'])
    with st.expander('Качество и происхождение данных'):
        st.write('Ручная проверка: не выполнена. Аллергены: неизвестны.')
        st.json({'source':recipe['provenance'],'quality':recipe['quality'],'ingredients':recipe['ingredient_details']})
