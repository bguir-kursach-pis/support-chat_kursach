import json
import unittest
from unittest.mock import patch

from summarizer import FIELDS, facts, summarize, verify


def response(problem):
    fields = dict.fromkeys(FIELDS, "Не указано")
    fields["problem"] = problem
    return {"done": True, "message": {"content": json.dumps(fields)}}


class FactsTest(unittest.TestCase):
    @patch("summarizer.post_json")
    def test_retry(self, model):
        model.side_effect = [response("Чужой код Z91"), response("Платёж отклонён")]
        out = summarize("Платёж отклонён, D750, сумма 175 рублей", example_count=2)
        self.assertEqual(model.call_count, 2)
        self.assertEqual(set(out["restored"]), {"D750", "175 рублей"})
        self.assertNotIn("Z91", out["summary"]["problem"])

    @patch("summarizer.post_json")
    def test_bad_amount(self, model):
        model.return_value = response("Списали 1200 рублей")
        out = summarize("Списали 200 рублей")
        self.assertTrue(out["warnings"])
        self.assertNotIn("1200", out["summary"]["problem"])
        self.assertIn("200 рублей", out["summary"]["problem"])

    @patch("summarizer.post_json")
    def test_demo_leak(self, model):
        raw = response("Карта")
        fields = json.loads(raw["message"]["content"])
        fields["actions_taken"] = "Проверка в другом браузере не помогла, ошибка сохранилась."
        fields["current_status"] = "Отчёт не формируется, обращение передаётся второй линии."
        raw["message"]["content"] = json.dumps(fields)
        model.return_value = raw
        result = summarize("Клиент: Карта не работает.\nПоддержка: Уточните детали.", example_count=5)
        self.assertEqual(result["summary"]["actions_taken"], "Не указано")
        self.assertEqual(result["summary"]["current_status"], "Не указано")

    @patch("summarizer.post_json")
    def test_single_question_keeps_selected_mode(self, model):
        model.return_value = response("Не формируется отчёт за май, ошибка R17.")
        for count in (0, 2, 5):
            result = summarize("Клиент: Как заблокировать карту?", example_count=count)
            self.assertEqual(result["summary"]["problem"], "Как заблокировать карту?")
            self.assertEqual(len(model.call_args.args[1]["messages"]), 2 + 2 * count)
            self.assertFalse(result["retried"])

    @patch("summarizer.post_json")
    def test_recover_complaint(self, model):
        model.return_value = response("Клиент не может оплатить картой.")
        data = "Клиент: Не работает карта\nПоддержка: Возможно, размагнитилась\nПоддержка: Проверю, почему размагнитилась карта."
        fields = summarize(data, example_count=5)["summary"]
        self.assertEqual(fields["problem"], "Не работает карта")
        self.assertIn("обещал", fields["current_status"])

    @patch("summarizer.post_json")
    def test_keep_supported_sentence(self, model):
        model.return_value = response("Карта не работает. Не проходит оплата.")
        fields = summarize("Клиент: Карта не работает.", example_count=5)["summary"]
        self.assertEqual(fields["problem"], "Карта не работает.")
        fields = summarize("Клиент: Карта не работает. Не проходит оплата.", example_count=5)["summary"]
        self.assertIn("оплата", fields["problem"])

    def test_private(self):
        self.assertEqual(facts("Пароль Q123"), [])

    def test_multiple(self):
        self.assertEqual(facts("E403, затем E409. 12,50 BYN и 12,50 BYN"), ["12,50 BYN", "E403", "E409"])
