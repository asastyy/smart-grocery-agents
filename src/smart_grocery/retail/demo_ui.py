"""Eight source-audited dishes with editable stock in the recipe's own units."""
from decimal import Decimal

import streamlit as st

from smart_grocery.catalog.reviewed import scale_recipe
from smart_grocery.catalog.reviewed_ui import NAMES
from smart_grocery.retail.demo_data import demo_recipes
from smart_grocery.retail.preview_ui import render_purchase_preview
from smart_grocery.schemas.foodcom import IngredientBalance


def render_recipe_purchase_demo():
    recipes = {r.recipe_id: r for r in demo_recipes()}
    st.markdown('### Покупки для выбранного блюда')
    rid = st.selectbox('Блюдо для расчета', list(recipes), format_func=lambda k: recipes[k].title, key='retail_recipe')
    recipe = recipes[rid]
    people = st.number_input('Число порций', min_value=1, max_value=100, value=2, key='retail_people')
    allergies = st.text_input('Аллергены для проверки', key='retail_recipe_allergies').strip()
    if allergies:
        st.warning('Состав рецептов не подтвержден для аллергий. Подбор товаров остановлен.')
        return
    st.caption('Данные сверены с источником; пробное приготовление не проводилось. Количества запасов вводятся в единицах рецепта.')
    balances = []
    with st.expander('Указать домашние запасы'):
        for item in scale_recipe(recipe, people):
            amount = st.number_input(f'{NAMES[item.ingredient_id]} · дома, {item.unit}', min_value=0.0,
                                     value=0.0, key=f'stock_{rid}_{item.ingredient_id}_{item.unit}')
            balances.append(IngredientBalance(ingredient_id=item.ingredient_id, unit=item.unit,
                            required_quantity=item.quantity, inventory_quantity=Decimal(str(amount))))
    render_purchase_preview(balances, key='recipe_purchase')
    with st.expander('Приготовление и источник'):
        st.caption(f'В исходнике {recipe.servings:g} порций. Время относится к исходной партии: до {recipe.cook_minutes} минут.')
        for step in recipe.instructions:
            st.write(step)
        st.link_button('Источник рецепта', recipe.source)
