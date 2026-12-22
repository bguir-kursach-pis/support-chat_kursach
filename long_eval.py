"""Отдельная нагрузочная проверка всех 20 сценариев в основном режиме."""
import json
from time import perf_counter
from statistics import mean

from stress import variants
from summarizer import ROOT, summarize_thread


def main():
    cases = json.loads((ROOT / "data/holdout.json").read_bytes())
    rows = []
    for index, case in enumerate(cases, 1):
        text = dict(variants(case))["long"]
        start = perf_counter()
        result = summarize_thread(text, example_count=5)
        summary = result["summary"]
        combined = " ".join(summary.values()).casefold()
        code, status = case["facts"]
        rows.append(dict(case=index, chars=len(text), parts=result["parts"],
                         seconds=round(perf_counter() - start, 3), summary=summary,
                         code_found=code.casefold() in combined, status_found=status.casefold() in combined))
        print(index, len(text), rows[-1]["seconds"], flush=True)
    report = {"shots": 5, "model": result["model"], "cases": rows}
    for key in ("code_found", "status_found", "seconds"):
        report[key] = mean(row[key] for row in rows)
    (ROOT / "evaluation/long.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
