"""Public home page and guest navigation."""
from pathlib import Path

import streamlit as st

PHOTO = Path(__file__).with_name("spaghetti.jpg")


def photo():
    st.image(str(PHOTO), width="stretch")


def featured_dish():
    with st.container(key="food"):
        photo()
        st.markdown('<div class="sg-dish"><span>Спагетти с мясным соусом</span><span>40 мин</span></div>',
                    unsafe_allow_html=True)


def features():
    items = [
        ("Запасы", "Учитываем продукты, которые уже есть дома.",
         "M6 4h20v24H6z M6 14h20 M10 8v3 M10 18v4 M9 28v2 M23 28v2"),
        ("Меню", "Подбираем блюда по времени и предпочтениям.",
         "M3 7h26v22H3z M9 3v8 M23 3v8 M3 14h26 M11 21l3 3 7-7"),
        ("Покупки", "Считаем стоимость целых упаковок по каталогу.",
         "M2 5h4l5 17h15l4-12H8 M11 27a1.5 1.5 0 1 0 3 0a1.5 1.5 0 1 0-3 0 M23 27a1.5 1.5 0 1 0 3 0a1.5 1.5 0 1 0-3 0"),
    ]
    rows = "".join(
        f'<div><svg aria-hidden="true" viewBox="0 0 32 32"><path d="{path}"/></svg>'
        f'<div><strong>{title}</strong>{detail}</div></div>' for title, detail, path in items
    )
    st.markdown(f'<div class="sg-features">{rows}</div>', unsafe_allow_html=True)


def change_example(opened):
    st.session_state["guest_example"] = opened
