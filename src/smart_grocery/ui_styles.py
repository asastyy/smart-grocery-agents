"""Shared presentation styles for the Streamlit app."""

import streamlit as st


def apply_styles() -> None:
    st.markdown(
        """
        <style>
        :root {
            --ink: #171717;
            --muted: #6b7280;
            --line: #e5e7eb;
            --soft: #f7f7f5;
            --accent: #2E7D32;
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
        .sg-badge-confirmed { background: #E8F5E9; color: #2E7D32; border: 1px solid #A5D6A7; }
        .sg-badge-estimate { background: #FFF8E1; color: #8D6E00; border: 1px solid #FFE082; }
        .sg-badge-review { background: #FCE4EC; color: #AD1457; border: 1px solid #F48FB1; }
        
        
        
        
        /* === 1. СЕГМЕНТИРОВАННЫЙ КОНТРОЛЬ (Верхнее меню и Дни) === */
        div[data-testid="stRadio"] > div[role="radiogroup"] {
            display: flex;
            flex-direction: row;
            gap: 0;
            border: 1px solid var(--line);
            border-radius: 8px;
            overflow: hidden;
            background-color: #fff;
            width: fit-content;
        }
        div[data-testid="stRadio"] > div[role="radiogroup"] label {
            margin: 0 !important;
            padding: 10px 24px !important;
            border-right: 1px solid var(--line);
            cursor: pointer;
            text-align: center;
            display: flex;
            justify-content: center;
            align-items: center;
            height: 44px !important;
            transition: background 0.2s;
        }
        div[data-testid="stRadio"] > div[role="radiogroup"] label:last-child {
            border-right: none;
        }
        
        /* Скрываем стандартные кружочки и все их внутренние обертки */
        div[data-testid="stRadio"] div[data-baseweb="radio"] > div:first-child,
        div[data-testid="stRadio"] div[role="presentation"],
        div[data-testid="stRadio"] input[type="radio"] + div {
            display: none !important;
        }
        
        /* АКТИВНАЯ ЯЧЕЙКА: Принудительно делаем ВЕСЬ текст белым */
        div[data-testid="stRadio"] > div[role="radiogroup"] label:has(input:checked) {
            background-color: var(--accent) !important;
        }
        div[data-testid="stRadio"] > div[role="radiogroup"] label:has(input:checked) * {
            color: #FFFFFF !important; /* Применяем белый цвет ко всем вложенным тегам (p, span, div) */
            font-weight: 600 !important;
        }
        
        /* Наведение на неактивные кнопки */
        div[data-testid="stRadio"] > div[role="radiogroup"] label:hover:not(:has(input:checked)) {
            background-color: var(--soft);
        }

        /* === 2. ОБЫЧНЫЕ КНОПКИ (Составить меню, Скачать и т.д.) === */
        div[data-testid="stButton"] > button,
        div[data-testid="stFormSubmitButton"] > button,
        div[data-testid="stDownloadButton"] > button {
            background-color: var(--accent) !important;
            color: #FFFFFF !important;
            border: 1px solid var(--accent) !important;
            border-radius: 8px !important;
            height: 44px !important;
            padding: 0 24px !important;
            font-weight: 600 !important;
            font-size: 1rem !important;
            transition: all 0.2s ease;
            min-width: 180px; /* Задаем минимальную ширину для всех кнопок */
        }
        
        /* Принудительно делаем текст внутри обычных кнопок белым (на случай вложенности) */
        div[data-testid="stButton"] > button *,
        div[data-testid="stFormSubmitButton"] > button *,
        div[data-testid="stDownloadButton"] > button * {
            color: #FFFFFF !important;
        }

        div[data-testid="stButton"] > button:hover,
        div[data-testid="stFormSubmitButton"] > button:hover,
        div[data-testid="stDownloadButton"] > button:hover {
            background-color: #1B5E20 !important;
            border-color: #1B5E20 !important;
            color: #FFFFFF !important;
        }
    
        
        /* Защита полей ввода (Number Input) от глобальных стилей кнопок */
        div[data-testid="stNumberInput"] button {
            background-color: transparent !important;
            color: inherit !important;
            border: none !important;
            min-width: unset !important;
        }
    
        
        
        /* === Скрываем кнопки +/- ТОЛЬКО у поля "Бюджет, ₽" === */
        div[data-testid="stNumberInput"]:has(input[aria-label="Бюджет, ₽"]) button {
            display: none !important;
        }
        
        /* Для поля "Бюджет" делаем поле шире, так как кнопки исчезли */
        div[data-testid="stNumberInput"]:has(input[aria-label="Бюджет, ₽"]) input {
            padding-right: 10px !important; /* убираем лишний отступ справа */
        }

        /* === Красим кнопки +/- в остальных полях в зеленый при наведении === */
        div[data-testid="stNumberInput"] button:hover {
            color: var(--accent) !important;
            border-color: var(--accent) !important;
            background-color: var(--soft) !important;
        }
        /* При нажатии (активном состоянии) делаем кнопку полностью зеленой с белым текстом */
        div[data-testid="stNumberInput"] button:active {
            background-color: var(--accent) !important;
            color: #FFFFFF !important;
            border-color: var(--accent) !important;
        }
    
        /* Let navigation and actions fit narrow screens without hiding controls. */
        div[data-testid="stRadio"] > div[role="radiogroup"] {
            flex-wrap: wrap;
            max-width: 100%;
        }
        div[data-testid="stRadio"] > div[role="radiogroup"] label {
            min-width: 0;
            max-width: 100%;
            height: auto !important;
            min-height: 44px;
            white-space: normal;
        }
        div[data-testid="stButton"] > button,
        div[data-testid="stFormSubmitButton"] > button,
        div[data-testid="stDownloadButton"] > button {
            min-width: 0;
            max-width: 100%;
            height: auto !important;
            min-height: 44px;
            white-space: normal;
        }
        @media (max-width: 640px) {
            .block-container { padding-left: 1rem; padding-right: 1rem; padding-top: 4rem !important; }
            div[data-testid="stRadio"] > div[role="radiogroup"] { width: 100%; }
            div[data-testid="stRadio"] > div[role="radiogroup"] label { padding: 10px 12px !important; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
