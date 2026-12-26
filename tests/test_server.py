import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from server import app


class ChatTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        config = patch.dict("os.environ", OPERATOR_PASSWORD="тест", CHAT_DB=str(Path(folder.name) / "chat.sqlite"))
        config.start()
        self.addCleanup(config.stop)
        self.client = TestClient(app)
        self.data = {"name": "Тест", "category": "Переводы", "text": "Первый вопрос"}

    def test_history_is_private(self):
        self.assertEqual(self.client.post("/api/chat", json=self.data).status_code, 201)
        response = self.client.post("/api/messages", json={"text": "Уточнение"})
        self.assertEqual(response.status_code, 201)
        history = self.client.get("/api/chat").json()
        self.assertEqual(history["category"], "Переводы")
        self.assertEqual([m["body"] for m in history["messages"]], ["Первый вопрос", "Уточнение"])
        other = TestClient(app)
        self.assertIsNone(other.get("/api/chat").json())
        self.assertEqual(other.post("/api/messages", json={"text": "Тест"}).status_code, 404)

    def test_ticket_lifecycle(self):
        operator = TestClient(app)
        operator.post("/api/login", json={"name": "Анна", "password": "тест"})
        for by_client in (True, False):
            self.client.post("/api/chat", json=self.data)
            ticket = operator.get("/api/tickets").json()[0]
            self.assertFalse(ticket["closed"])
            url = "/api/tickets/" + ticket["id"]
            self.assertEqual(self.client.delete(url).status_code, 401)
            self.assertEqual(self.client.post(url + "/close").status_code, 401)
            response = self.client.post("/api/chat/close") if by_client else operator.post(url + "/close")
            self.assertEqual(response.status_code, 200)
            self.assertTrue(operator.get("/api/tickets").json()[0]["closed"])
            message = {"text": "Ещё вопрос"}
            self.assertEqual(self.client.post("/api/messages", json=message).status_code, 409)
            self.assertEqual(operator.post(url + "/reply", json=message).status_code, 409)
            history = self.client.get("/api/chat").json()
            self.assertTrue(history["closed"])
            self.assertEqual(len(history["messages"]), 1)
            self.assertEqual(operator.delete(url).status_code, 200)
            self.assertIsNone(self.client.get("/api/chat").json())
            self.assertEqual(operator.get("/api/tickets").json(), [])

    def test_validation(self):
        for invalid in ({"category": "?"}, {"name": " "}, {"text": ""}, {"text": "x" * 1501}):
            response = self.client.post("/api/chat", json={**self.data, **invalid})
            self.assertEqual(response.status_code, 400)
        self.assertIsNone(self.client.get("/api/chat").json())

    @patch("server.summarize")
    def test_summary(self, model):
        self.assertEqual(self.client.get("/support").url.path, "/login")
        login = self.client.post("/api/login", json={"name": "Анна", "password": "ошибка"})
        self.assertEqual(login.status_code, 401)
        data = {"text": "Сбой"}
        self.assertEqual(self.client.post("/api/summary", json=data).status_code, 401)
        self.client.post("/api/login", json={"name": "Анна", "password": "тест"})
        self.assertEqual(self.client.get("/support").url.path, "/support")
        model.return_value = {"summary": {"problem": "Сбой"}}
        self.assertEqual(self.client.post("/api/summary", json={"text": " "}).status_code, 400)
        model.assert_not_called()
        result = self.client.post("/api/summary", json={"text": "Сбой", "example_count": 5})
        self.assertEqual(result.json()["summary"], model.return_value["summary"])
        self.assertGreaterEqual(result.json()["elapsed_seconds"], 0)
        model.assert_called_once_with("Сбой", example_count=5)

        self.client.post("/api/logout")
        self.assertEqual(self.client.post("/api/summary", json=data).status_code, 401)
        model.assert_called_once()

    @patch("server.performance", {"state": "idle", "done": 0, "total": 9})
    @patch("server.Thread")
    def test_performance(self, thread):
        url = "/api/performance"
        self.assertEqual(self.client.get(url).status_code, 401)
        self.assertEqual(self.client.post(url).status_code, 401)
        self.client.post("/api/login", json={"name": "Анна", "password": "тест"})
        self.assertEqual(self.client.post(url).status_code, 202)
        self.assertEqual(self.client.get(url).json()["state"], "warming")
        self.assertEqual(self.client.post(url).status_code, 409)
        thread.return_value.start.assert_called_once()

    @patch("server.summarize")
    def test_opt_in_logs(self, model):
        model.return_value = {"summary": {"problem": "Тестовая проблема"}}
        self.client.post("/api/login", json={"name": "Тест", "password": "тест"})
        for flag in ("0", "1"):
            with patch.dict("os.environ", LOG_SYNTHETIC_DATA=flag), self.assertLogs("uvicorn.error", "INFO") as logs:
                response = self.client.post("/api/summary", json={"text": "Тестовая проблема клиента"})
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.json()["evidence"])
            output = " ".join(logs.output)
            self.assertIn("elapsed_ms", output)
            for part in ("Тестовая проблема клиента", '"summary"', '"elapsed_seconds"'):
                self.assertEqual(part in output, flag == "1")
            self.assertNotIn("password", output)

    def test_analytics(self):
        self.assertEqual(self.client.get("/api/analytics").status_code, 401)
        self.client.post("/api/login", json={"name": "Анна", "password": "тест"})
        data = self.client.get("/api/analytics").json()
        self.assertEqual(len(data["groups"]["holdout"]), 20)
        self.assertNotIn("answers", data["groups"]["holdout"][0])
        self.assertNotIn("control_metrics", data)
        self.assertEqual(len(data["issues"]), 10)
        self.assertEqual(len(data["stress"]), 16)
        for index, row in enumerate(data["finalMetrics"]):
            cases = data["groups"]["final20"]
            self.assertEqual(len(cases), 20)
            self.assertAlmostEqual(row[1], sum(c["answers"][index]["rouge_l"] for c in cases)/20)
        cases = data["groups"]["control20"]
        self.assertEqual(len(cases), 20)
        for case in cases:
            self.assertEqual([a["shots"] for a in case["answers"]], [0, 2, 5])
            self.assertTrue(case["text"] and case["reference"])
        for answer in cases[0]["answers"]:
            self.assertIn("K721", answer["summary"]["problem"])
            self.assertIn("300 рублей", answer["summary"]["problem"])
        for index, row in enumerate(data["metrics"]):
            self.assertAlmostEqual(row[1], sum(c["answers"][index]["rouge_l"] for c in cases) / len(cases))
        self.assertEqual([row[0] for row in data["metrics"]], [0, 2, 5])
        self.assertAlmostEqual(data["ratings"][-1][-1], 4.65833, places=4)

    def test_operator_names(self):
        self.client.post("/api/chat", json=self.data)
        operator = TestClient(app)
        for name in ("", "   ", "а"*51):
            result = operator.post("/api/login", json={"password": "тест", "name": name})
            self.assertEqual(result.status_code, 400)
        for name in (" Анна ", "Стас"):
            operator.post("/api/login", json={"password": "тест", "name": name})
            key = operator.get("/api/tickets").json()[0]["id"]
            operator.post(f"/api/tickets/{key}/reply", json={"text": "Ответ", "name": "Чужое имя"})
            operator.post("/api/logout")
        history = self.client.get("/api/chat").json()["messages"]
        self.assertEqual([m["operator_name"] for m in history], [None, "Анна", "Стас"])

    def test_reply(self):
        self.client.post("/api/chat", json=self.data)
        self.assertEqual(self.client.get("/api/tickets").status_code, 401)
        with TestClient(app) as operator:
            operator.post("/api/login", json={"name": "Анна", "password": "тест"})
            key = operator.get("/api/tickets").json()[0]["id"]
            url = f"/api/tickets/{key}/reply"
            self.assertEqual(self.client.post(url, json={"text": "x"}).status_code, 401)
            self.assertEqual(operator.post(url, json={"text": "Ответ"}).status_code, 201)
        answer = self.client.get("/api/chat").json()["messages"][-1]
        self.assertEqual(answer["sender"], "operator")
        self.assertEqual(answer["body"], "Ответ")

    @patch("server.summarize")
    def test_changed_code(self, model):
        model.return_value = {"summary": {"problem": "Ошибка B3:69"}}
        self.client.post("/api/login", json={"name": "Анна", "password": "тест"})
        result = self.client.post("/api/summary", json={"text": "Ошибка B369"}).json()
        self.assertEqual(result["last_messages"], ["Ошибка B369"])
        self.assertEqual(result["missing_codes"], ["B369"])
        self.assertEqual(result["source_codes"], ["B369"])
        self.assertEqual(result["unconfirmed_codes"], ["B3:69"])
