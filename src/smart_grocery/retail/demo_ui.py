"""Eight source-audited dishes with editable stock in the recipe's own units."""
from decimal import Decimal
from datetime import datetime, timezone
import hashlib
import json

from smart_grocery.retail.matching import SPECS, resolve_ingredient
from smart_grocery.retail.measurements import KitchenMeasurement, load_measurements
from smart_grocery.retail.export import UNITS

import streamlit as st

from smart_grocery.catalog.reviewed import scale_recipe
from smart_grocery.catalog.reviewed_ui import NAMES
from smart_grocery.retail.demo_data import demo_recipes
from smart_grocery.retail.control_variants import full_example_recipe
from smart_grocery.retail.scenarios import load_scenarios
from smart_grocery.retail.full_examples import CASE_IDS, full_example_choices, full_example_provider, full_example_units, full_example_references
from smart_grocery.retail.preview_ui import render_purchase_preview
from smart_grocery.schemas.foodcom import IngredientBalance


def _load_example(scenario):
    rid = scenario['recipe_id']
    st.session_state['retail_people'] = scenario['people']
    st.session_state['retail_recipe_references'] = True
    for item in scenario['inventory']:
        st.session_state[f"stock_{rid}_{item['ingredient_id']}_{item['unit']}"] = float(item['quantity'])
    st.session_state[f'demo_stock_{rid}'] = True


def _clear_stock(recipe):
    for item in recipe.ingredients:
        st.session_state[f'stock_{recipe.recipe_id}_{item.ingredient_id}_{item.unit}'] = 0.0
    st.session_state.pop(f'demo_stock_{recipe.recipe_id}', None)


def render_recipe_purchase_demo():
    recipes = {r.recipe_id: r for r in demo_recipes()}
    st.markdown('### Покупки для выбранного блюда')
    rid = st.selectbox('Блюдо для расчета', list(recipes), format_func=lambda k: recipes[k].title, key='retail_recipe')
    recipe = recipes[rid]
    people = st.number_input('Число порций', min_value=1, max_value=100, value=2, key='retail_people')
    allergies = st.text_input('Аллергены для проверки', key='retail_recipe_allergies').strip()
    if allergies:
        st.markdown('<span class="sg-badge sg-badge-review">требует проверки</span> Состав рецептов не подтвержден для аллергий. Подбор товаров остановлен.', unsafe_allow_html=True)
        return
    st.caption('Данные сверены с источником; пробное приготовление не проводилось. Количества запасов вводятся в единицах рецепта.')
    full_case = rid in CASE_IDS and st.checkbox('Контрольная покупка без домашних запасов', key=f'full_case_{rid}')
    approved_variant = full_case and st.checkbox('Согласованный вариант рецепта', value=False, key=f'approved_variant_{rid}')
    if approved_variant:
        recipe = full_example_recipe(rid, approved_variant=True)
        st.caption(recipe.title)
        with st.expander('Изменения рецепта и основания'):
            for choice in full_example_choices(rid, approved_variant=True):
                if not choice.startswith('Отдельный вариант:'):
                    st.caption(choice)
    if full_case:
        st.caption('Цены закреплены в сохраненных ответах. Неизвестные массы и неподходящие товары не подменяются.')
        if rid == 'ml_skillet_mac_and_cheese':
            st.caption('Выбран разрешенный исходником вариант с молоком 1%.')
    measurement_scope = f'{rid}_approved' if approved_variant else rid
    cases = {x['recipe_id']: x for x in load_scenarios()}
    left, right = st.columns(2)
    if rid in cases and not full_case:
        left.button('Пример с запасами', key='retail_load_example', on_click=_load_example,
                    args=(cases[rid],), help='Учебные запасы на 2 порции; справочные массы включены.')
    if not full_case:
        right.button('Очистить запасы', key='retail_clear_stock', on_click=_clear_stock, args=(recipe,))
    if not full_case and st.session_state.get(f'demo_stock_{rid}'):
        st.caption('Запасы загружены из учебного примера, а не из данных пользователя. Их можно изменить ниже.')
    balances = []
    if full_case:
        balances = [IngredientBalance(ingredient_id=item.ingredient_id, unit=item.unit,
                    required_quantity=item.quantity, inventory_quantity=0) for item in scale_recipe(recipe, people)]
    else:
        with st.expander('Домашние запасы (нажмите, чтобы указать)', expanded=False):
            for item in scale_recipe(recipe, people):
                amount = st.number_input(f'{NAMES[item.ingredient_id]} · дома, {UNITS[item.unit]}', min_value=0.0,
                                         value=0.0, key=f'stock_{rid}_{item.ingredient_id}_{item.unit}')
                balances.append(IngredientBalance(ingredient_id=item.ingredient_id, unit=item.unit,
                                required_quantity=item.quantity, inventory_quantity=Decimal(str(amount))))
    use_references = st.checkbox('Использовать справочные массы', value=True, key='retail_recipe_references')
    measurements = []
    with st.expander('Точные измерения в граммах (для продвинутых)', expanded=False):
        st.caption('Укажите массу для покупки, необходимую для исходного количества в рецепте. Потери при очистке и подготовке нужно учесть по взвешиванию, а не по среднему коэффициенту. Измерения действуют только для этого блюда.')
        uploaded = st.file_uploader('Загрузить сохраненные измерения', type=['json'], key=f'measure_file_{measurement_scope}')
        if uploaded is not None:
            payload = uploaded.getvalue()
            digest = hashlib.sha256(payload).hexdigest()
            if st.session_state.get(f'measure_imported_{measurement_scope}') != digest:
                try:
                    imported = load_measurements(payload, recipe)
                except (ValueError, TypeError):
                    st.error('Файл измерений не подходит к этому рецепту или содержит некорректные данные.')
                else:
                    for entry in imported:
                        prefix = f'measure_{measurement_scope}_{entry.ingredient_id}_{entry.source_unit}'
                        st.session_state[prefix+'_grams'] = float(entry.target_quantity)
                        st.session_state[prefix+'_note'] = entry.evidence
                        st.session_state[prefix+'_checked'] = True
                        signature = (str(entry.source_quantity), entry.source_unit, str(float(entry.target_quantity)), entry.evidence)
                        st.session_state[prefix+'_saved'] = (signature, entry)
                    st.session_state[f'measure_imported_{measurement_scope}'] = digest
        for item in recipe.ingredients:
            try:
                canonical = resolve_ingredient(item.ingredient_id)
                target = full_example_units(rid).get(canonical, SPECS[canonical].unit) if full_case else SPECS[canonical].unit
            except ValueError:
                continue
            if target != 'g' or item.unit == 'g':
                continue
            prefix = f'measure_{measurement_scope}_{item.ingredient_id}_{item.unit}'
            grams = st.number_input(f'{NAMES[item.ingredient_id]}: масса {item.quantity:.2f} {UNITS[item.unit]}, г',
                                    min_value=0.0, value=0.0, key=prefix+'_grams')
            note = st.text_input('Какой продукт и в каком виде взвешен', key=prefix+'_note')
            checked = st.checkbox('Взвешено количество для покупки, потери подготовки учтены', key=prefix+'_checked')
            if grams > 0 and len(note.strip()) >= 5 and checked:
                signature = (str(item.quantity), item.unit, str(grams), note.strip())
                saved = st.session_state.get(prefix+'_saved')
                if saved is None or saved[0] != signature:
                    saved = (signature, KitchenMeasurement(recipe_id=rid, ingredient_id=item.ingredient_id,
                        source_quantity=item.quantity, source_unit=item.unit,
                        target_quantity=Decimal(str(grams)), target_unit='g', evidence=note.strip(),
                        measured_at=datetime.now(timezone.utc), purchase_form_confirmed=True))
                    st.session_state[prefix+'_saved'] = saved
                measurements.append(saved[1])
        if measurements:
            st.download_button('Скачать измерения отдельно',
                json.dumps([x.model_dump(mode='json') for x in measurements], ensure_ascii=False, indent=2),
                file_name=f'measurements-{rid}.json', mime='application/json', key=f'measure_save_{rid}')
        st.caption('Пустое поле или неподтвержденное измерение не заменяет неизвестную массу.')
    render_purchase_preview(balances, key='recipe_purchase', recipe_id=rid, measurements=measurements, use_references=use_references,
                            inventory_source='synthetic_demo_fixture' if full_case or st.session_state.get(f'demo_stock_{rid}') else 'manual_input',
                            snapshot_factory=(lambda: full_example_provider(rid)) if full_case else None,
                            quote_context=('empty_stock_control_approved_variant' if approved_variant else 'empty_stock_control') if full_case else 'default',
                            source_choices=full_example_choices(rid, approved_variant=approved_variant) if full_case else (),
                            retail_units=full_example_units(rid) if full_case else None,
                            reference_overrides=full_example_references(rid, approved_variant=approved_variant) if full_case else ())
    with st.expander('Приготовление и источник'):
        st.caption(f'В исходнике {recipe.servings:g} порций. Время относится к исходной партии: до {recipe.cook_minutes} минут.')
        for step in recipe.instructions:
            st.write(step)
        st.link_button('Источник рецепта', recipe.source)
