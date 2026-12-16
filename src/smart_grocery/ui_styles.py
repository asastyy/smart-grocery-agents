"""Shared presentation styles for the Streamlit app."""

import streamlit as st


def apply_styles() -> None:
    st.markdown(
        """
        <style>
        :root {
            --ink: #172b23;
            --muted: #52665c;
            --line: #e5e7eb;
            --soft: #f3f7f2;
            --accent: #165941;
        }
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
            border-radius: 9px; min-height: 2.7rem; font-weight: 600;
        }
        div[data-testid="stFormSubmitButton"] button[kind="primary"] {
            background: var(--accent); border-color: var(--accent); color: #fff;
        }
        div[data-testid="stFormSubmitButton"] button[kind="primary"]:hover {
            background: #1B5E20; border-color: #1B5E20;
        }
        [data-testid="stMetric"] {
            background: var(--soft); border: 1px solid var(--line); border-radius: 12px; padding: 1rem 1.1rem;
        }
        [data-testid="stDataFrame"] { border: 1px solid var(--line); border-radius: 10px; overflow: hidden; }
        [data-testid="stVerticalBlockBorderWrapper"] > div { border-color: var(--line); border-radius: 16px; }
        [data-testid="stTabs"] button[role="tab"] { font-weight: 600; padding: .7rem 1.1rem; }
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
                .sg-badge { display: inline-block; padding: 1px 8px; border-radius: 10px; font-size: .75em; font-weight: 600; line-height: 1.5; }
        .sg-badge-confirmed { background: #E8F5E9; color: #165941; border: 1px solid #A5D6A7; }
        .sg-badge-estimate { background: #FFF8E1; color: #8D6E00; border: 1px solid #FFE082; }
        .sg-badge-review { background: #FCE4EC; color: #AD1457; border: 1px solid #F48FB1; }





        .sg-brand {font-size:1.35rem; font-weight:750; letter-spacing:-.045em; display:flex; align-items:center; gap:.55rem}
        .sg-brand span {font-size:2.1rem; color:var(--accent); line-height:1}
        .sg-row {display:flex; align-items:baseline; justify-content:space-between; gap:1rem; border-bottom:1px solid var(--line); padding-bottom:.65rem; font-variant-numeric:tabular-nums}
        .sg-row small {display:block; color:var(--muted)}
        .sg-row strong {white-space:nowrap}
        .sg-meal {background:var(--soft); border:0; min-height:145px}
        .sg-lead {font-size:1.15rem; margin:0 0 .6rem; max-width:39ch}
        h1 {font-size:clamp(2.2rem,4vw,3.55rem)!important; line-height:1.04!important; text-wrap:balance; padding-bottom:0!important}
        [data-testid="stImage"] img {border-radius:22px}
        [data-testid="stRadio"] [role="radiogroup"] {display:flex; flex-wrap:wrap; gap:4px; max-width:100%}
        [data-testid="stRadio"] [role="radiogroup"] label {display:flex!important; margin:0; padding:.55rem 1rem; border-radius:10px; min-height:44px; background:var(--soft)}
        [data-testid="stRadio"] [role="radiogroup"] label > div > div:first-child:not([data-testid]) {width:0; margin:0; opacity:0}
        [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) {background:var(--accent)}
        [data-testid="stRadio"] label:has(input:checked) p, button[kind="primary"] p,button[kind="primaryFormSubmit"] p {color:white!important}
        [data-testid="stRadio"] label:has(input:focus-visible), button:focus-visible {outline:3px solid #bc762e!important; outline-offset:2px}
        .st-key-section {margin:.5rem 0 1.25rem; padding-bottom:1rem; border-bottom:1px solid var(--line)}
        .st-key-section [role="radiogroup"] label:not(:has(input:checked)){background:white}
        [data-testid="stRadio"] [role="radiogroup"] label:not(:has(input:checked)):hover {background:#e7f0e9}
        [data-testid="stButton"] button, [data-testid="stFormSubmitButton"] button, [data-testid="stDownloadButton"] button {min-height:46px; padding:.6rem 1.1rem; border-radius:12px}
        @media(prefers-reduced-motion:no-preference){
          [data-testid="stButton"] button {transition:transform .12s,background-color .15s}
          [data-testid="stButton"] button:active {transform:scale(.98)}
        }
        @media(max-width:700px){
          .block-container {padding:4rem 1rem 2rem!important}
          [data-testid="stRadio"] [role="radiogroup"] label {padding:.4rem .6rem; flex:1 1 auto; justify-content:center}
          .st-key-section {margin:0; padding-bottom:.5rem}
          .sg-lead {font-size:1rem}
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
