"""Вычисляет BERTScore F1 для сохранённых тестовых генераций."""
import hashlib
import json
from pathlib import Path
from statistics import mean

from bert_score import score

ROOT = Path(__file__).resolve().parent


def main():
    test = json.loads((ROOT / "evaluation/test.json").read_bytes())
    cases = json.loads((ROOT / "data/holdout.json").read_bytes())
    rows = test["results"]
    folder = ROOT / "results/rubert-tiny2"
    model = str(folder) if (folder / "model.safetensors").exists() else "cointegrated/rubert-tiny2"
    candidates = [" ".join(row["summary"].values()) for row in rows]
    references = [cases[row["case"] - 1]["reference"] for row in rows]
    _, _, values = score(candidates, references, model_type=model, num_layers=3,
                         batch_size=8, device="cpu", nthreads=2)
    scores = [{"case": r["case"], "shots": r["example_count"], "f1": v}
              for r, v in zip(rows, values.tolist(), strict=True)]
    averages = {n: mean(x["f1"] for x in scores if x["shots"] == n) for n in (0, 2, 5)}
    print(averages)
    result = {"model": "cointegrated/rubert-tiny2", "layer": 3, "means": averages,
              "run": hashlib.sha256((ROOT / "evaluation/test.json").read_bytes()).hexdigest(),
              "scores": scores}
    (ROOT / "evaluation/bert.json").write_text(json.dumps(result, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
