"""Проверяет согласованность результатов и показывает пропуски кодов."""
import hashlib
import json
from pathlib import Path

from evaluate import scores
from summarizer import FIELDS

ROOT = Path(__file__).resolve().parent


def audit(verbose=True):
    raw = (ROOT / "evaluation/test.json").read_bytes().replace(b"\r\n", b"\n")
    data = json.loads(raw)
    cases = json.loads((ROOT / "data/holdout.json").read_bytes())
    semantic = json.loads((ROOT / "evaluation/bert.json").read_bytes())
    digests = [hashlib.sha256(blob).hexdigest() for blob in
               (raw, raw.replace(b"\n", b"\r\n"))]
    if semantic["run"] not in digests:
        raise ValueError("Версия BERTScore отличается от версии ответов")
    expected = {(case, shots) for case in range(1, len(cases) + 1) for shots in (0, 2, 5)}
    for rows, key in [(data["results"], "example_count"), (semantic["scores"], "shots")]:
        if len(rows) != len(expected) or {(r["case"], r[key]) for r in rows} != expected:
            raise ValueError("Обнаружены пропуски или дубликаты ответов")
    for row in data["results"]:
        case = cases[row["case"] - 1]
        summary = row["summary"]
        if set(summary) != set(FIELDS):
            raise ValueError("Неполная сводка")
        for metric, value in scores(case, summary).items():
            if abs(row[metric] - value) > 1e-8:
                raise ValueError(f"Расхождение {metric}, пример {row['case']}")
        code = case["facts"][0]
        if verbose and code not in " ".join(summary.values()):
            print(row["case"], row["example_count"], code)


if __name__ == "__main__":
    audit()
