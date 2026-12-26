"""Проверка сохранённых экспериментов без запуска Ollama."""
import hashlib
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from statistics import mean

from audit_results import audit
from evaluate import scores
from validate_data import profile

ROOT = Path(__file__).resolve().parent
TARGET = 0.30


def reviews(version, selected, size, path):
    grouped = {"Даниил": {}, "Станислав": {}}
    if path.exists():
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            for name, ticket, *values in db.execute(
                "SELECT reviewer,ticket,accuracy,coverage,clarity FROM ratings WHERE version=? AND shots=?",
                (version, selected)
            ):
                if name in grouped and 1 <= ticket <= size:
                    if not all(isinstance(v, int) and 1 <= v <= 5 for v in values):
                        raise ValueError("Оценка вне шкалы")
                    grouped[name][ticket] = values
    for name, rows in grouped.items():
        print(f"{name}: {len(rows)}/{size}")
    if any(len(rows) != size for rows in grouped.values()):
        print("Экспертная оценка не завершена")
        return None
    values = [v for rows in grouped.values() for v in rows.values()]
    result = dict(zip(("Точность", "Полнота", "Ясность"), map(mean, zip(*values))))
    for label, value in result.items():
        print(f"{label}: {value:.2f} из 5")
    return result


def archived_reviews(path, version, selected, size):
    data = json.loads(path.read_bytes())
    if data["version"] != version or data["shots"] != selected:
        raise ValueError("Оценки относятся к другой версии эксперимента")
    rows = data["ratings"]
    expected = {(r, i) for r in ("A", "B") for i in range(1, size + 1)}
    if len(rows) != len(expected) or {(x["reviewer"], x["ticket"]) for x in rows} != expected:
        raise ValueError("Пропуски или повторы в архиве оценок")
    print(f"Архив оценок: {len(rows)}, обращений: {size}, примеров в запросе: {selected}")
    for key, label in (("accuracy", "Точность"), ("coverage", "Полнота"), ("clarity", "Ясность")):
        values = [x[key] for x in rows]
        if not all(type(v) is int and 1 <= v <= 5 for v in values):
            raise ValueError("Оценка вне шкалы")
        print(f"{label}: {mean(values):.2f} из 5")


def report():
    groups = profile()
    print("Диалогов:", sum(g["count"] for g in groups.values()))
    folder = ROOT / "evaluation"
    dataset = (ROOT / "data/holdout.json").read_bytes().replace(b"\r\n", b"\n")
    run = (folder / "test.json").read_bytes().replace(b"\r\n", b"\n")
    experiment = json.loads(run)
    if experiment["profile"]["test"]["sha256"] not in {
        hashlib.sha256(blob).hexdigest() for blob in (dataset, dataset.replace(b"\n", b"\r\n"))
    }:
        raise ValueError("Изменён тестовый набор")
    audit(verbose=False)
    test = experiment["results"]
    validation = json.loads((folder / "validation.json").read_bytes())
    cases = json.loads((ROOT / "data/evaluation.json").read_bytes())
    expected = {(i, n) for i in range(1, len(cases) + 1) for n in (0, 2, 5)}
    if len(validation) != len(expected) or {(r["case"], r["example_count"]) for r in validation} != expected:
        raise ValueError("Проверьте полноту валидации")
    for row in validation:
        for key, value in scores(cases[row["case"] - 1], row["summary"]).items():
            if abs(value - row[key]) > 1e-8:
                raise ValueError("Расхождение метрик валидации")
    bert = json.loads((folder / "bert.json").read_bytes())["scores"]

    def metric(rows, n, key="rouge_l"):
        return mean(r[key] for r in rows if r["example_count"] == n)

    selected = max((2, 5), key=lambda n: metric(validation, n))
    print("Примеров | Валидация | ROUGE-L | BERTScore | F1 слов | Точные фразы")
    for n in (0, 2, 5):
        semantic = mean(r["f1"] for r in bert if r["shots"] == n)
        print(f"{n:8} | {metric(validation,n):9.4f} | {metric(test,n):7.4f} | {semantic:9.4f} | "
              f"{metric(test,n,'token_f1'):7.4f} | {metric(test,n,'exact_facts'):.4f}")
    score = metric(test, selected)
    print(f"Выбрано {selected} примеров. Порог {TARGET:.2f} " + ("достигнут" if score >= TARGET else "не достигнут"))
    print(f"Разница с zero-shot: {score - metric(test, 0):+.4f}")
    version = hashlib.sha256(dataset + run).hexdigest()
    size = len(json.loads(dataset))
    archived_reviews(folder / "expert.json", version, selected, size)
    local = ROOT / "instance/reviews.sqlite"
    if local.exists():
        print("Локальная оценка")
        reviews(version, selected, size, local)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    report()
