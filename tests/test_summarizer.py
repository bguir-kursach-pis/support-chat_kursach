import json
import unittest
from unittest.mock import patch

from summarizer import FIELDS, build_messages, normalize, summarize, validate_summary


class SummarizerTests(unittest.TestCase):
    def test_empty_and_oversized_input_rejected_without_truncation(self):
        for text in (" \n ", "а" * 12001):
            with self.assertRaises(ValueError):
                normalize(text)

    def test_few_shot_examples_are_separate_from_target(self):
        target = "Клиент: Тестовая переписка"
        for count in (0, 2, 5):
            messages = build_messages(target, count)
            self.assertEqual([m["role"] for m in messages],
                             ["system"] + ["user", "assistant"] * count + ["user"])
            self.assertEqual(json.loads(messages[-1]["content"]), {"target_transcript": target})
            for example in messages[1:-1:2]:
                self.assertNotIn(target, example["content"])

    def test_unknown_example_count_rejected(self):
        for count in (-1, 6):
            with self.assertRaises(ValueError):
                build_messages("Переписка", count)

    def test_extra_missing_and_invalid_summary_fields_rejected(self):
        good = {field: "Не указано" for field in FIELDS}
        self.assertEqual(validate_summary(good), good)
        for bad in ({}, {**good, "extra": "текст"}, {**good, "problem": []}, {**good, "problem": ""}):
            with self.assertRaises(ValueError):
                validate_summary(bad)

    @patch("summarizer.post_json")
    def test_incomplete_generation_not_reported_as_success(self, mock):
        mock.return_value = {"done": True, "done_reason": "length"}
        with self.assertRaises(ValueError):
            summarize("Переписка")


if __name__ == "__main__":
    unittest.main()
