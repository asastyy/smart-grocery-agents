"""Minimal four-step household flow with source-backed catalogue examples."""
import os
from pathlib import Path
import sys

import streamlit as st
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
load_dotenv(ROOT / ".env", override=False)

from smart_grocery.ui_styles import apply_styles

st.set_page_config(page_title="Smart Grocery Agents", page_icon="🥗", layout="wide")
apply_styles()
st.markdown('<div class="sg-kicker">Планирование питания</div>', unsafe_allow_html=True)
st.title("Smart Grocery Agents")
st.markdown('<div class="sg-lead">Ваши запасы, меню и покупки в одном месте</div>', unsafe_allow_html=True)

examples = ["Каталог рецептов", "Товары магазинов", "Демо: профиль и запасы", "Демо Food.com"]
demo_only = os.getenv("GROCERY_DEMO_ONLY", "false").strip().lower() == "true"
steps = ["1. Профиль и запасы", "2. Меню", "3. Покупки", "4. Приготовление", "Каталог и примеры"]
sections = [examples[2], examples[3], examples[0], examples[1]] if demo_only else steps
section = st.radio("Раздел", sections, horizontal=True, key="section", label_visibility="collapsed")

if not demo_only and section != "Каталог и примеры":
    from smart_grocery.household_ui import render_profile_and_pantry, render_menu, render_purchases, render_cooking
    views = dict(zip(steps, [render_profile_and_pantry, render_menu, render_purchases, render_cooking]))
    views[section]()
else:
    example = section if demo_only else st.selectbox("Открыть", examples, key="extra_section")
    if example == "Каталог рецептов":
        from smart_grocery.catalog.ui import render_catalog
        render_catalog()
    elif example == "Товары магазинов":
        from smart_grocery.retail.ui import render_retail_demo
        render_retail_demo()
    elif example == "Демо: профиль и запасы":
        from smart_grocery.sprint_ui import render_integration_demo
        render_integration_demo()
    else:
        from smart_grocery.foodcom_demo_ui import render_foodcom_demo
        render_foodcom_demo()

st.markdown('<div class="sg-footer">Smart Grocery Agents</div>', unsafe_allow_html=True)
