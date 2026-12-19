import unittest
from unittest.mock import patch

from summarizer import FIELDS, summarize_thread


class LongThreadTest(unittest.TestCase):
    @patch("summarizer.summarize")
    def test_last_message_reaches_final_pass(self, model):
        model.return_value = {"summary": dict.fromkeys(FIELDS, "Проверено")}
        result = summarize_thread("Клиент: вопрос\n" * 900 + "Поддержка: ошибка B42", 2)
        self.assertEqual(result["parts"], 2)
        self.assertEqual(model.call_count, 3)
        self.assertIn("B42", model.call_args_list[1].args[0])
        self.assertIn("Поддержка: ошибка B42", model.call_args.args[0])
        self.assertIn("Часть 2", model.call_args.args[0])

    def test_limit(self):
        with self.assertRaises(ValueError):
            summarize_thread("а" * 60001)
