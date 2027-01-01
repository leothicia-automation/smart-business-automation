import json
import unittest
import urllib.request
from app.crm_data_service import format_pipeline_summary_md, get_pipeline_summary_sqlite


class CopilotApiTests(unittest.TestCase):
    def test_pipeline_summary_sqlite(self):
        summary = get_pipeline_summary_sqlite("requests.db")
        self.assertEqual(summary["count"], 5)
        self.assertEqual(summary["total_value"], 20300.0)
        self.assertEqual(len(summary["top_5"]), 5)
        self.assertIn("20,300", format_pipeline_summary_md("requests.db"))

    def test_live_endpoints(self):
        try:
            with urllib.request.urlopen("http://127.0.0.1:8000/copilot/history/4?limit=5", timeout=3) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(data["request_id"], 4)
                self.assertGreaterEqual(len(data["messages"]), 2)
        except OSError:
            self.skipTest("FastAPI server not listening on 127.0.0.1:8000")

        req = urllib.request.Request(
            "http://127.0.0.1:8000/copilot/chat",
            data=json.dumps({"question": "Donne-moi la valeur totale du pipeline", "kind": "chat"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=3) as resp:
            self.assertEqual(resp.status, 200)
            body = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(body.get("provider"), "sqlite")
            self.assertIn("20,300", body.get("answer", ""))


if __name__ == "__main__":
    unittest.main()
