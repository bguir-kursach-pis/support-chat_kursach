"""Сравнение режимов на одинаковых учебных обращениях."""
import hashlib
import json
import re
from collections import Counter
from time import perf_counter

from summarizer import ROOT, summarize


def tokens(text):
    return re.findall(r"\w+", text.lower())


def scores(case, summary):
    text = " ".join(summary.values())
    ref = tokens(case["reference"])
    pred = tokens(text)
    row = [0] * (len(pred) + 1)
    for word in ref:
        previous = row
        row = [0]
        for j, other in enumerate(pred):
            row.append(previous[j] + 1 if word == other else max(row[-1], previous[j + 1]))
    common = sum((Counter(ref) & Counter(pred)).values())
    size = len(ref) + len(pred)
    hits = [fact.lower() in text.lower() for fact in case["facts"]]
    return {"rouge_l": 2 * row[-1] / size, "token_f1": 2 * common / size,
            "exact_facts": sum(hits) / len(hits)}


def main():
    from validate_data import profile
    print(profile()["test"])
    dataset = (ROOT / "data/holdout.json").read_bytes()
    cases = json.loads(dataset)
    path = ROOT / "results" / "holdout.jsonl"
    path.parent.mkdir(exist_ok=True)
    version = hashlib.sha256(dataset + (ROOT / "summarizer.py").read_bytes()
                             + (ROOT / "data/demo_examples.json").read_bytes()).hexdigest()
    rows = []
    if path.exists():
        rows = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
        rows = [item for item in rows if item["version"] == version]
    for index, case in enumerate(cases, 1):
        for count in (0, 2, 5):
            if any(r["case"] == index and r["example_count"] == count for r in rows):
                continue
            start = perf_counter()
            result = summarize(case["text"], example_count=count)
            result.update(case=index, version=version, seconds=perf_counter() - start,
                          noise=case["noise"], **scores(case, result["summary"]))
            with path.open("a", encoding="utf8") as stream:
                print(json.dumps(result, ensure_ascii=False), file=stream)
            rows.append(result)
    for count in (0, 2, 5):
        for group in (None, True, False):
            subset = [r for r in rows if r["example_count"] == count
                      and (group is None or r["noise"] == group)]
            print(count, group, {key: round(sum(r[key] for r in subset) / len(subset), 4)
                                 for key in ("rouge_l", "token_f1", "exact_facts", "seconds")})


if __name__ == "__main__":
    main()
