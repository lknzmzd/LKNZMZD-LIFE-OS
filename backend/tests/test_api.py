import unittest

from fastapi.testclient import TestClient
from backend.app import app

class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_health(self):
        self.assertEqual(self.client.get("/api/health").json(),
                         {"status": "ok", "version": "0.1.0", "mode": "local-preview"})

    def test_modules_have_unique_ids(self):
        response = self.client.get("/api/modules")
        self.assertEqual(response.status_code, 200)
        modules = response.json()
        self.assertEqual(len(modules), 8)
        self.assertEqual(len({m["id"] for m in modules}), 8)

    def test_only_tasks_are_available(self):
        modules = self.client.get("/api/modules").json()
        self.assertEqual([m["id"] for m in modules if m["status"] == "available"], ["tasks"])

    def test_registry_is_read_only(self):
        self.assertEqual(self.client.post("/api/modules", json={}).status_code, 405)

    def test_api_docs_disabled(self):
        self.assertEqual(self.client.get("/docs").status_code, 404)

if __name__ == "__main__":
    unittest.main()
