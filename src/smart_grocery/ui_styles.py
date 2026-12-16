"""Styles shared by the planner and public demo."""
from pathlib import Path

import streamlit as st


def apply_styles() -> None:
    css = Path(__file__).with_name("kitchen.css").read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)
