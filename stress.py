"""Проверка длинных цепочек и парных примеров с опечатками."""
import json
from time import perf_counter

from summarizer import ROOT, summarize_thread


def variants(case):
    text = case["text"]
    yield "original", text
    yield "typos", text.replace("Поддержка:", "Поддержка:  ").replace("Сейчас", "Сейчса").replace("пробовали", "пробывали").replace("Нужно", "Нужнно").replace(
        "ошибка", "ошипка").replace("Вчера", "Вчра").replace("Клиент: ", "Клиент: эм.. ", 1)
    lines = text.splitlines()
    trace = []
    for attempt in range(1, 51):
        trace.extend([
            f"Поддержка: Проверка соединения №{attempt}. Есть ли ответ сервера?",
            f"Клиент: В журнале попытки №{attempt} указан ответ через {100 + attempt * 7} мс. "
            "Связь есть, но выполнить операцию пока не удалось.",
        ])
    yield "long", "\n".join(lines[:-2] + trace + lines[-2:])


def main():
    cases = json.loads((ROOT / "data/holdout.json").read_text(encoding="utf8"))
    rows = []
    for index in (10, 11, 12, 13, 14, 15, 16, 17):
        case = cases[index]
        code, status = case["facts"]
        for variant, text in variants(case):
            start = perf_counter()
            result = summarize_thread(text)
            summary = result["summary"]
            joined = " ".join(summary.values()).casefold()
            rows.append(dict(case=index + 1, variant=variant, chars=len(text),
                             parts=result.get("parts", 1), seconds=round(perf_counter() - start, 3),
                             has_code=code.casefold() in joined, has_status=status.casefold() in joined,
                             summary=summary))
    output = ROOT / "results" / "stress.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf8")
    for row in rows:
        print(row["case"], row["variant"], row["chars"], row["parts"],
              row["seconds"], row["has_code"], row["has_status"])


if __name__ == "__main__":
    main()
