"""Recipe and portion controls shared by the public home and shopping list."""
from pathlib import Path

import streamlit as st

from smart_grocery.retail.demo_data import demo_recipes

DISH = "ml_one_pan_spaghetti"
PHOTO = Path(__file__).with_name("spaghetti.jpg")


def featured_recipe():
    return next(r for r in demo_recipes() if r.recipe_id == DISH)


def photo():
    st.image(str(PHOTO), width="stretch")


def limits():
    # The controls move between columns. Keep their values even after visiting the catalogue.
    with st.container(horizontal=True, vertical_alignment="bottom", key="guest_limits"):
        people = st.radio("Порции", [1, 2, 3, 4], index=1, horizontal=True, key="sample_people")
        budget = st.number_input("Бюджет, ₽", min_value=0, value=750, step=50,
                                 key="sample_budget", width=156)
    return people, budget


def instructions(recipe):
    with st.expander("Как приготовить"):
        for n, step in enumerate(recipe.instructions, 1):
            st.write(f"{n}. {step}")
        st.link_button("Рецепт на MedlinePlus", recipe.source)


def change_example(opened):
    st.session_state["guest_example"] = opened


def render_home():
    recipe = featured_recipe()
    with st.container(key="cover"):
        image, intro = st.columns([1.12, 1], gap="large", vertical_alignment="center")
        with image:
            photo()
        with intro, st.container(key="intro"):
            st.markdown(f"""
<div class="sg-meta">Ужин <i></i> {recipe.cook_minutes} мин <i></i> {len(recipe.ingredients)} ингредиентов</div>
<h1 class="sg-title">Спагетти<br>с мясным соусом</h1>""", unsafe_allow_html=True)
            limits()
            st.button("Рассчитать покупки", type="primary", width="stretch", key="guest_start",
                      on_click=change_example, args=(True,), icon=":material/arrow_forward:", icon_position="right")
            instructions(recipe)
