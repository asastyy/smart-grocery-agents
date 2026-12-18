"""Paged recipe browser backed by SQLite; never load the whole catalogue in UI."""
import math
import streamlit as st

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
MODES={'Все рецепты':'all','Есть порции и время':'metadata','Все количества определены':'quantified','Для расчета порций':'ready'}


@st.cache_data(ttl=60,show_spinner=False)
def cached_search(query,provider,quality,page,db_mtime):
    return search_catalog(query,provider,quality,page=page)


def render_catalog():
    dataset = st.radio('Набор рецептов', ['Подготовленные 50', 'Поисковый каталог'], index=1, horizontal=True, key='catalog_dataset',
                       label_visibility='collapsed', format_func=lambda mode: 'Для меню' if mode == 'Подготовленные 50' else 'Все рецепты')
    if dataset == 'Подготовленные 50':
        from smart_grocery.catalog.reviewed_ui import render_reviewed_catalog
        render_reviewed_catalog()
        return
    if not DEFAULT_DB.exists() and list(DEFAULT_DB.parent.glob('catalog*.building.sqlite')):
        st.info('Идет подготовка поискового индекса каталога.');return
    if DEFAULT_DB.exists():
        path = ensure_database()
    else:
        with st.spinner("Загружаем рецепты…"):
            path = ensure_database()
    report=database_report(path)
    totals=report['by_source']
    st.caption(f"В каталоге: {report['catalog_records']:,} рецептов · Food.com и Wikibooks".replace(',',' '))
    query = st.text_input('Поиск по названию или ингредиенту', key='catalog_query',
                          placeholder='Блюдо или ингредиент', label_visibility='collapsed')
    with st.expander('Фильтры'):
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
    dishes, pagination = st.columns([3,1])
    page=int(pagination.number_input('Страница',min_value=1,max_value=max(1,pages),step=1,key='catalog_page'))
    if page!=int(st.session_state.get('catalog_rendered_page',0)):
        total,rows=cached_search(query,provider,MODES[mode],page,path.stat().st_mtime_ns)
    st.session_state.catalog_rendered_page=page
    if query or source != "Все источники" or mode != "Все рецепты":
        st.caption(f'Найдено {total:,} · Страница {page} из {pages}'.replace(',',' '))
    labels={r['recipe_id']:r['title']+' · '+r['provider'] for r in rows}
    selected=dishes.selectbox('Блюдо',list(labels),format_func=labels.get)
    recipe=get_recipe(selected,path)
    if recipe is None:return
    st.subheader(recipe['title'], anchor=False)
    meta = [recipe['provenance']['provider']]
    if recipe['servings']:
        meta.append(f"Порций: {recipe['servings']}")
    if recipe['cook_minutes'] is not None:
        meta.append(f"{recipe['cook_minutes']} мин")
    meta.append("Аллергены не подтверждены")
    st.caption(" · ".join(meta))
    ingredients, directions = st.columns([1, 1.65], gap="large")
    with ingredients:
        st.markdown('#### Ингредиенты')
        for item in recipe['ingredient_details']:
            st.write('• ' + item['text'])
        if 'unresolved_quantities_or_units' in recipe['quality']['issues']:
            st.caption('Для части продуктов нет точных количеств или единиц.')
    with directions:
        st.markdown('#### Приготовление')
        for n, step in enumerate(recipe['instructions'] or [], 1):
            st.write(f'{n}. {step}')
        if not recipe['instructions']:
            st.caption('В источнике нет инструкции.')
    st.link_button('Открыть рецепт', recipe['source'])
    with st.expander('О рецепте'):
        for issue in recipe['quality']['issues']:
            st.write(ISSUES.get(issue, issue))
        if recipe['provenance']['provider'] == 'Food.com':
            st.caption('Числа без единиц измерения не означают количество штук.')
        st.json({'source':recipe['provenance'],'quality':recipe['quality'],'ingredients':recipe['ingredient_details']}, expanded=False)
