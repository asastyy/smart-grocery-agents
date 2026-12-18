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

st.set_page_config(page_title="Smart Grocery Agents", page_icon=":material/restaurant:", layout="wide")
apply_styles()
examples = ["Каталог рецептов", "Товары магазинов", "Демо: профиль и запасы", "Демо Food.com"]
demo_only = os.getenv("GROCERY_DEMO_ONLY", "false").strip().lower() == "true"
steps = ["1. Профиль и запасы", "2. Меню", "3. Покупки", "4. Приготовление", "Каталог и примеры"]
sections = [examples[2], examples[3], examples[0], examples[1]] if demo_only else steps
guest = not demo_only and not st.session_state.get("household_id")
if guest:
    sections = [steps[0], steps[-1]]
    # Persist guest inputs when Streamlit removes widgets on another page.
    for setting in ("sample_people", "sample_budget", "sample_stock", "sample_covered"):
        if setting in st.session_state:
            st.session_state[setting] = st.session_state[setting]

with st.container(key="masthead", horizontal=True, vertical_alignment="center"):
    st.markdown("""
    <div class="sg-brand"><svg width="38" height="38" viewBox="0 0 40 40" aria-hidden="true">
    <path fill="#db5129" d="M20 12C-3 2 -4 38 20 38S43 2 20 12Z"/>
    <path fill="#28472f" d="M21 12Q20 0 35 2Q32 11 21 12M20 12Q8 12 8 3Q18 1 20 12"/>
    <path d="M8 23Q9 18 13 17" stroke="white" fill="none" stroke-width="2.5" stroke-linecap="round"/>
    </svg>Smart Grocery Agents</div>""", width="content", unsafe_allow_html=True)
    home = "Моя кухня"
    titles = dict(zip(steps, [home if guest else "Профиль и запасы", "Меню", "Покупки", "Приготовление", "Каталог"]))
    section = st.radio("Раздел", sections, horizontal=True, key="section", label_visibility="collapsed",
                       format_func=lambda name: titles.get(name, name))
    if guest:
        from smart_grocery.household_ui import render_login
        with st.popover("Войти", type="tertiary"):
            render_login()
if guest and section == steps[0] and st.session_state.get("guest_example"):
    from smart_grocery.guest_basket import render_example
    render_example()
elif not demo_only and section != "Каталог и примеры":
    from smart_grocery.household_ui import render_profile_and_pantry, render_menu, render_purchases, render_cooking
    views = dict(zip(steps, [render_profile_and_pantry, render_menu, render_purchases, render_cooking]))
    views[section]()
else:
    example = section if demo_only else st.selectbox("Открыть", examples, key="extra_section", label_visibility="collapsed", width=350)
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
