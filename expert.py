"""Локальная слепая оценка тестовых сводок."""
import hashlib
import json
import random
import sqlite3
from contextlib import closing

import streamlit as st

from summarizer import FIELDS, ROOT

st.set_page_config(page_title="Оценка сводок", layout="wide")
st.title("Оценка сводок")
full = st.checkbox("Дополнительно сравнить все три режима")
if not full:
    st.caption("Основной режим. По одной сводке для каждого из 20 обращений. Прогресс сохраняется.")
else:
    st.caption("20 обращений, по 3 варианта сводки. Порядок индивидуальный. Прогресс сохраняется на этом компьютере.")
reviewer = st.selectbox("Кто оценивает?", ["Даниил", "Станислав"], index=None, key="expert",
                        placeholder="Выберите своё имя")
if not reviewer:
    st.stop()
dataset = (ROOT / "data/holdout.json").read_bytes()
run = (ROOT / "evaluation/test.json").read_bytes()
cases = json.loads(dataset)
experiment = json.loads(run)
rows = experiment["results"]
expected = {(i, n) for i in range(1, len(cases) + 1) for n in (0, 2, 5)}
normalized = dataset.replace(b"\r\n", b"\n")
hashes = {hashlib.sha256(raw).hexdigest() for raw in (normalized, normalized.replace(b"\n", b"\r\n"))}
if experiment["profile"]["test"]["sha256"] not in hashes:
    st.error("Переписка не совпадает с тестовым набором. Проверьте версию данных.")
    st.stop()
if len(rows) != len(expected) or {(r["case"], r["example_count"]) for r in rows} != expected:
    st.error("Тестовые сводки неполны или повторяются.")
    st.stop()
version = hashlib.sha256(normalized + run.replace(b"\r\n", b"\n")).hexdigest()
if not full:
    rows = [r for r in rows if r["example_count"] == 5]
scope = "shots IN (0,2,5)" if full else "shots = 5"
random.Random(reviewer + version).shuffle(rows)
directory = ROOT / "instance"
directory.mkdir(exist_ok=True)
with closing(sqlite3.connect(directory / "reviews.sqlite")) as db:
    db.execute("""CREATE TABLE IF NOT EXISTS ratings(
        version TEXT, reviewer TEXT, ticket INTEGER, shots INTEGER,
        accuracy INTEGER, coverage INTEGER, clarity INTEGER, note TEXT,
        PRIMARY KEY(version,reviewer,ticket,shots))""")
    saved = {(ticket, shots): values for ticket, shots, *values in db.execute(
        "SELECT ticket,shots,accuracy,coverage,clarity,note FROM ratings "
        "WHERE version=? AND " + scope + " AND reviewer=?", (version, reviewer))}
    keys = [(r["case"], r["example_count"]) for r in rows]
    pending = [i for i, key in enumerate(keys) if key not in saved]
    cursor = f"position-{version}-{reviewer}-{full}"
    drafts = st.session_state.setdefault("drafts", {})
    total = len(rows)
    pos = st.session_state.setdefault(cursor, pending[0] if pending else total)
    st.progress(len(saved) / total, text=f"Оценено {len(saved)} из {total}")
    if pos == total:
        if st.button("Назад"):
            st.session_state[cursor] = total - 1
            st.rerun()
        st.success("Все ответы оценены")
        complete = db.execute(f"""SELECT count(*) FROM ratings
            WHERE version=? AND {scope} AND reviewer IN ('Даниил','Станислав')""", (version,)).fetchone()[0]
        if complete < 2 * len(rows):
            st.info("Общие результаты появятся после завершения обеих оценок.")
            st.stop()
        results = db.execute(f"""SELECT shots, count(*), round(avg(accuracy), 2),
            round(avg(coverage), 2), round(avg(clarity), 2)
            FROM ratings WHERE version=? AND {scope} AND reviewer IN ('Даниил','Станислав')
            GROUP BY shots ORDER BY shots""", (version,))
        labels = ["Примеров в запросе", "Оценок", "Точность", "Полнота", "Ясность"]
        st.table([dict(zip(labels, item)) for item in results])
        records = db.execute(f"""SELECT reviewer,ticket,shots,accuracy,coverage,clarity,note
            FROM ratings WHERE version=? AND {scope} AND reviewer IN ('Даниил','Станислав')
            ORDER BY reviewer,ticket,shots""", (version,))
        fields = [item[0] for item in records.description]
        export = {"version": version, "ratings": [dict(zip(fields, item)) for item in records]}
        st.download_button(f"Скачать оценки ({complete})", json.dumps(export, ensure_ascii=False, indent=2),
                           file_name="expert-results.json", mime="application/json")
        st.stop()
    row = rows[pos]
    identity = (version, reviewer, *keys[pos])
    values = drafts.get(identity, saved.get(keys[pos], [None, None, None, ""]))
    st.caption(f"{reviewer} · Сводка {pos + 1} из {len(rows)}")
    left, right = st.columns(2)
    left.subheader("Переписка")
    left.text(cases[row["case"] - 1]["text"])
    with right:
        st.subheader("Сводка")
        for key, title in FIELDS.items():
            st.markdown(f"**{title}**")
            st.text(row["summary"][key])
        with st.form(f"{reviewer}-{row['case']}-{row['example_count']}"):
            st.caption("Точность: все факты верны? Полнота: есть проблема, действия и итог? Ясность: понятно ли, что произошло?")
            st.caption("1 - серьёзная ошибка, 2 - нужна большая правка, 3 - нужна небольшая правка, 4 - мелкий недочёт, 5 - замечаний нет. Каждый критерий оценивайте отдельно.")
            labels = ["Точность фактов", "Полнота", "Ясность"]
            ratings = [st.radio(label, range(1, 6), horizontal=True,
                                index=value - 1 if value else None)
                       for label, value in zip(labels, values)]
            note = st.text_input("Комментарий (необязательно)", value=values[3] or "")
            editing = keys[pos] in saved
            submit = st.form_submit_button(
                "Сохранить изменения" if editing else "Сохранить и продолжить", type="primary")
            prev, following = st.columns(2)
            with prev:
                back = st.form_submit_button("Назад", disabled=pos == 0)
            with following:
                forward = st.form_submit_button("Вперёд", disabled=pos == total - 1)
            finish = not pending and st.form_submit_button("К результатам")
            st.caption("Кнопки «Назад» и «Вперёд» оставляют черновик до обновления страницы. Для записи нажмите «Сохранить».")
            if back or forward or finish:
                drafts[identity] = [*ratings, note]
                st.session_state[cursor] = total if finish else pos + (1 if forward else -1)
                st.rerun()
            if submit:
                if None in ratings:
                    st.error("Оцените все три критерия.")
                else:
                    with db:
                        db.execute("""INSERT INTO ratings VALUES (?,?,?,?,?,?,?,?)
                            ON CONFLICT(version,reviewer,ticket,shots) DO UPDATE SET
                            accuracy=excluded.accuracy, coverage=excluded.coverage,
                            clarity=excluded.clarity, note=excluded.note""",
                                   (*identity, *ratings, note))
                    drafts.pop(identity, None)
                    remaining = [i for i in pending if i != pos]
                    if editing and pos + 1 < total:
                        target = pos + 1
                    else:
                        target = next((i for i in remaining if i > pos), min(remaining, default=total))
                    st.session_state[cursor] = target
                    st.rerun()
