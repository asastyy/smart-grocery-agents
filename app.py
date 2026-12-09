"""Минималистичный Streamlit-интерфейс проекта Smart Grocery Agents."""
import streamlit as st
from smart_grocery.ui_styles import apply_styles

st.set_page_config(page_title="Smart Grocery Agents", page_icon="🥗", layout="wide")
apply_styles()

st.markdown('<div class="sg-kicker">Планирование питания</div>', unsafe_allow_html=True)
st.title("Smart Grocery Agents")
st.markdown(
    '<div class="sg-lead">Ваши запасы и планы на неделю. Меню и покупки — в одном месте.</div>',
    unsafe_allow_html=True,
)

# Жесткий путь пользователя
sections = ["1. Профиль и запасы", "2. Меню", "3. Покупки", "4. Приготовление"]
section = st.radio("Раздел", sections, horizontal=True, key="section", label_visibility="collapsed")

from smart_grocery.household_ui import (
    render_profile_and_pantry, 
    render_menu, 
    render_purchases, 
    render_cooking
)

if section == "1. Профиль и запасы":
    render_profile_and_pantry()
elif section == "2. Меню":
    render_menu()
elif section == "3. Покупки":
    render_purchases()
elif section == "4. Приготовление":
    # Возвращаем каталог Food.com как дополнительную опцию
    mode = st.radio("Режим", ["Блюда из моего плана", "Каталог рецептов (Food.com)"], horizontal=True, label_visibility="collapsed")
    if mode == "Блюда из моего плана":
        render_cooking()
    else:
        from smart_grocery.catalog.ui import render_catalog
        render_catalog()

st.markdown(
    '<div class="sg-footer">Smart Grocery Agents · Учебный MVP</div>',
    unsafe_allow_html=True,
)
