"""Проверка синтетических выборок и распределений длин."""
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
SPLITS = {"development": "development.json", "train": "demo_examples.json", "validation": "evaluation.json", "test": "holdout.json"}


def profile():
    seen = set()
    result = {}
    for split, filename in SPLITS.items():
        raw = (DATA / filename).read_bytes()
        rows = json.loads(raw)
        lengths, targets = [], []
        missing = duplicates = 0
        for row in rows:
            text = row.get("text", row.get("transcript", ""))
            target = row.get("reference") or " ".join(row.get("summary", {}).values())
            missing += int(not text.strip() or not target.strip())
            key = " ".join(text.casefold().split())
            duplicates += int(key in seen)
            seen.add(key)
            lengths.append(len(text))
            targets.append(len(target))
        result[split] = dict(source="synthetic", language="ru", count=len(rows),
                             sha256=sha256(raw).hexdigest(), missing=missing, duplicates=duplicates,
                             chars=[min(lengths), max(lengths)], summary_chars=sorted(targets),
                             categories=Counter(row.get("category", "без разметки") for row in rows),
                             turns=Counter(len(row.get("text", "").splitlines()) for row in rows)
                             if split != "train" else None)
        if missing or duplicates:
            raise ValueError(result[split])
    if sum(group["count"] for group in result.values()) < 100 or result["test"]["count"] < 20:
        raise ValueError("Недостаточно диалогов")
    return result


if __name__ == "__main__":
    print(json.dumps(profile(), ensure_ascii=False, indent=2))
