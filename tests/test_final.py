"""Целостность итогового эксперимента без обращения к Ollama."""
import hashlib
import json
import unittest
from pathlib import Path
from evaluate import scores
from stress import variants


class FinalTest(unittest.TestCase):
    def test_snapshot(self):
        run = json.loads(Path("evaluation/final_v5.json").read_bytes())
        for path, checksum in run["meta"].items():
            if path != "model":
                raw = Path(path).read_bytes().replace(b"\r\n", b"\n")
                self.assertEqual(hashlib.sha256(raw).hexdigest(), checksum, path)
        cases = json.loads(Path("data/final20.json").read_bytes())
        self.assertEqual(len(cases), 20)
        expected = {(i, n, "original") for i in range(1, 21) for n in (0, 2, 5)}
        expected.update((i, 5, v) for i in range(1, 21) if i % 5 in (1, 2)
                        for v in ("long", "typos"))
        for r in run["rows"]:
            expected.remove((r["case"], r["shots"], r["variant"]))
            case = cases[r["case"] - 1]
            self.assertEqual(len(dict(variants(case))[r["variant"]]), r["chars"])
            for key, value in scores(case, r["summary"]).items():
                self.assertAlmostEqual(value, r[key])
        self.assertFalse(expected)

    def test_separate_inputs(self):
        seen = set()
        for path in Path("data").glob("*.json"):
            for row in json.loads(path.read_bytes()):
                text = " ".join((row.get("text") or row["transcript"]).casefold().split())
                self.assertTrue(text and (row.get("reference") or row.get("summary")))
                self.assertNotIn(text, seen)
                seen.add(text)
