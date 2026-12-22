"""Сводка по зафиксированным экспериментам без повторного запуска модели."""
import json
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parent / "evaluation"
TARGET = 0.30


def report():
    validation = json.loads((ROOT / "validation.json").read_bytes())
    test = json.loads((ROOT / "test.json").read_bytes())["results"]
    for rows in [validation, test]:
        expected = {(i, n) for i in range(1, 21) for n in (0, 2, 5)}
        if len(rows) != len(expected) or {(r["case"], r["example_count"]) for r in rows} != expected:
            raise ValueError("Проверьте полноту прогонов")
    def metric(rows, n):
        return mean(r["rouge_l"] for r in rows if r["example_count"] == n)

    selected = max((2, 5), key=lambda n: metric(validation, n))
    semantic = json.loads((ROOT / "bert.json").read_bytes())["means"]
    for count in (0, 2, 5):
        print(f"{count} примеров: валидация {metric(validation, count):.4f}, тест {metric(test, count):.4f}, BERTScore {semantic[str(count)]:.4f}")
    score = metric(test, selected)
    print(f"Выбрано {selected} примеров. ROUGE-L F1 ≥ {TARGET}: {score >= TARGET}")
    print(f"Разница с zero-shot: {score - metric(test, 0):+.4f}")


if __name__ == "__main__":
    report()
