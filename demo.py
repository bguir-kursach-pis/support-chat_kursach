"""Демонстрационный интерфейс к REST API."""
import os

import httpx
import streamlit as st

st.set_page_config(page_title="Сводка обращения")
st.title("Сводка обращения")
with st.form("summary"):
    password = st.text_input("Пароль оператора", type="password")
    text = st.text_area("Переписка", height=260, max_chars=60000)
    count = st.selectbox("Число примеров", [0, 2, 5], index=2)
    submit = st.form_submit_button("Подготовить сводку")
if submit:
    if not password or not text.strip():
        st.error("Введите пароль и переписку.")
        st.stop()
    try:
        with httpx.Client(base_url=os.getenv("API_URL", "http://127.0.0.1:8000"),
                          timeout=600, trust_env=False) as client:
            client.post("/api/login", json={"name": "Демонстрация", "password": password}).raise_for_status()
            try:
                response = client.post("/api/summary", json={"text": text, "example_count": count})
                result = response.raise_for_status().json()
            finally:
                client.post("/api/logout")
        from summarizer import FIELDS
        for key, label in FIELDS.items():
            st.subheader(label)
            st.text(result["summary"][key])
        if result["source_codes"]:
            st.text("Коды в переписке: " + ", ".join(result["source_codes"]))
        if result["unconfirmed_codes"]:
            st.warning("Сверьте коды из ответа: " + ", ".join(result["unconfirmed_codes"]))
        if result["missing_codes"]:
            st.warning("В сводке пропущены коды: " + ", ".join(result["missing_codes"]))
        with st.expander("Последние строки исходной переписки"):
            st.text("\n".join(result["last_messages"]))
        if result.get("evidence"):
            with st.expander("Реплики с совпадающими словами"):
                st.caption("Проверьте смысл вручную. Совпадение слов не гарантирует точность.")
                for line in result["evidence"]:
                    st.text(line)
        st.caption(result["limitations"])
    except httpx.HTTPStatusError as error:
        st.error(error.response.json().get("detail", "Ошибка запроса"))
    except httpx.RequestError:
        st.error("Нет ответа от API. Проверьте запуск сервера.")
