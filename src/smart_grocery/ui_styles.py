"""Shared presentation styles for the Streamlit app."""

import streamlit as st


def apply_styles() -> None:
    st.markdown(
        """
        <style>
        :root {
            --primary-color: #1f6f5b;
            --ink: #171717;
            --muted: #6b7280;
            --line: #e5e7eb;
            --soft: #f7f7f5;
            --accent: #1f6f5b;
        }
        html, body, [class*="css"] { font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
        .stApp { background: #ffffff; color: var(--ink); }
        .block-container { max-width: 1160px; padding-top: 3.4rem; padding-bottom: 5rem; }
        [data-testid="stHeader"] { background: rgba(255,255,255,.95); }
        h1, h2, h3, p, label, [data-testid="stMetricLabel"], [data-testid="stMetricValue"] {
            color: var(--ink) !important;
        }
        h1 { font-size: 3rem !important; letter-spacing: -0.045em; font-weight: 680 !important; }
        h2 { font-size: 1.55rem !important; letter-spacing: -0.025em; }
        h3 { font-size: 1.15rem !important; }
        [data-testid="stCaptionContainer"] { color: var(--muted); }
        [data-testid="stExpander"] {
            border: 1px solid var(--line); border-radius: 12px; background: #fff;
        }
        [data-testid="stForm"] { border: 0; padding: 0; }
        [data-testid="stAlert"] { border-radius: 10px; border: 1px solid var(--line); }
        div[data-testid="stButton"] button, div[data-testid="stFormSubmitButton"] button {
            background: #fff !important; border: 1px solid var(--line) !important; color: var(--ink) !important;
            border-radius: 9px; min-height: 2.7rem; font-weight: 600;
        }
        div[data-testid="stButton"] button[kind="primary"], div[data-testid="stFormSubmitButton"] button[kind="primary"] {
            background: var(--accent) !important; border-color: var(--accent) !important; color: #fff !important;
        }
        div[data-testid="stButton"] button[kind="primary"]:hover, div[data-testid="stFormSubmitButton"] button[kind="primary"]:hover {
            background: #185846 !important; border-color: #185846 !important;
        }
        input, textarea, [data-baseweb="input"] > div, [data-baseweb="select"] > div {
            background: #fff !important; color: var(--ink) !important; border-color: var(--line) !important;
        }
        [data-baseweb="input"] input, [data-baseweb="select"] input { color: var(--ink) !important; }
        input[type="radio"] { accent-color: var(--accent) !important; }
        [data-testid="stMetric"] {
            background: var(--soft); border: 1px solid var(--line); border-radius: 12px; padding: 1rem 1.1rem;
        }
        [data-testid="stDataFrame"] { border: 1px solid var(--line); border-radius: 10px; overflow: hidden; }
        [data-testid="stVerticalBlockBorderWrapper"] > div { border-color: var(--line); border-radius: 16px; }
        [data-testid="stTabs"] button[role="tab"] { font-weight: 600; padding: .7rem 1.1rem; }
        [data-testid="stRadio"] > div { gap: .45rem; flex-wrap: wrap; }
        [data-testid="stRadio"] label { border: 1px solid transparent; border-radius: 999px; padding: .35rem .7rem; }
        [data-testid="stRadio"] label:hover { border-color: var(--line); background: var(--soft); }
        button:focus-visible, input:focus-visible, textarea:focus-visible, [role="radio"]:focus-visible {
            outline: 3px solid rgba(31,111,91,.28) !important; outline-offset: 2px;
        }
        .sg-meal { padding: 1.3rem 1.4rem; border: 1px solid var(--line); border-radius: 14px; min-height: 176px; background: #fff; margin: .7rem 0; }
        .sg-meal-slot { color: var(--accent); font-size: .75rem; font-weight: 700; letter-spacing: .09em; text-transform: uppercase; }
        .sg-meal-title { font-size: 1.3rem; font-weight: 650; line-height: 1.35; margin: .7rem 0 1rem; overflow-wrap: anywhere; }
        .sg-meal-meta { font-size: .86rem; color: var(--muted); }
        .sg-empty { padding: 2.2rem; margin-top: 1.8rem; border-radius: 16px; background: var(--soft); text-align: center; }
        .sg-empty strong { display: block; font-size: 1.2rem; margin-bottom: .5rem; }
        .sg-empty span { color: var(--muted); font-size: .95rem; }
        .sg-footer { margin-top: 3rem; padding-top: 1rem; border-top: 1px solid var(--line); color: var(--muted); font-size: .8rem; }
        @media (max-width: 640px) { h1 { font-size: 2.1rem !important; } .block-container { padding-top: 2rem; } }
        .sg-kicker { color: var(--accent); font-size: .82rem; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; }
        .sg-lead { max-width: 720px; color: var(--muted); font-size: 1.08rem; line-height: 1.55; margin: .35rem 0 1.2rem; }
        .sg-rule { height: 1px; background: var(--line); margin: 1.4rem 0 2rem; }
        .sg-flow { display: flex; flex-wrap: wrap; gap: .45rem; align-items: center; margin: .35rem 0 1.1rem; color: var(--muted); font-size: .84rem; }
        .sg-flow-step { border: 1px solid var(--line); border-radius: 999px; padding: .32rem .62rem; background: #fff; }
        .sg-flow-step strong { color: var(--accent); margin-right: .25rem; }
        .sg-flow-arrow { color: #a1a1aa; }
        @media (max-width: 640px) { .sg-flow { gap: .3rem; font-size: .76rem; } .sg-flow-arrow { display: none; } .sg-flow-step { padding: .28rem .5rem; } }
        </style>
        """,
        unsafe_allow_html=True,
    )
