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
        messages = build_messages(target, 2)
        self.assertEqual([m["role"] for m in messages], ["system", "user"])
        without_examples = json.loads(build_messages(target, 0)[-1]["content"])
        self.assertEqual(without_examples, {"target_transcript": target})

        with_two = json.loads(messages[-1]["content"])
        with_five = json.loads(build_messages(target, 5)[-1]["content"])
        for prompt, count in ((with_two, 2), (with_five, 5)):
            self.assertEqual(prompt["target_transcript"], target)
            self.assertEqual(len(prompt["examples"]), count)
            self.assertTrue(all(item["transcript"] != target for item in prompt["examples"]))
        self.assertEqual(with_two["examples"], with_five["examples"][:2])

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
