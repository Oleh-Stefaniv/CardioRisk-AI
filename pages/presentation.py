import os
import streamlit as st
import streamlit.components.v1 as components


def render_presentation_page():
    # Шлях до очищеного HTML презентації
    base_dir = os.path.dirname(os.path.dirname(__file__))
    html_file = os.path.join(base_dir, "presentation_site", "presentation_clean.html")

    if not os.path.exists(html_file):
        st.error("Помилка: файл презентації не знайдено.")
        return

    with open(html_file, "r", encoding="utf-8") as f:
        html_content = f.read()

    # Інтегруємо презентацію прямо на сторінку через components.html з автопідгонкою висоти
    # Початкова висота 8400px з scrolling=False ідеально вміщує сторінку разом з футером (без чорного блоку),
    # а вбудований скрипт динамічно фіксує точну нижню межу футера, щоб сторінка не горталася у порожнечу.
    components.html(html_content, height=8400, scrolling=False)


# Точка входу сторінки
render_presentation_page()
