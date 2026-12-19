import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
from fastapi.testclient import TestClient

from backend.app import app, COOKIE
from backend.db import connection, migrate
from backend.owner import provision, revoke_sessions
from backend.security import hash_password, verify_password, token_hash

EMAIL = "owner@example.test"
PASSWORD = "synthetic-password-for-ci"
ORIGIN = "http://127.0.0.1:8080"
HEADERS = {"Origin": ORIGIN, "X-LifeOS-Request":"1"}


class PasswordTests(unittest.TestCase):
    def test_hash_and_verify(self):
        stored = hash_password(PASSWORD)
        self.assertNotIn(PASSWORD, stored)
        self.assertNotEqual(stored, hash_password(PASSWORD))
        self.assertTrue(verify_password(PASSWORD, stored))
        self.assertFalse(verify_password("wrong", stored))
        self.assertFalse(verify_password(PASSWORD, "invalid"))
        with self.assertRaises(ValueError):
            hash_password("short")


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_url = os.environ.get("LIFEOS_TEST_DATABASE_URL")
        if not test_url:
            raise RuntimeError("Set LIFEOS_TEST_DATABASE_URL to an isolated PostgreSQL test database")
        cls.schema = "test_" + uuid4().hex
        cls.test_url = test_url
        cls.old_url = os.environ.get("LIFEOS_DATABASE_URL")
        with psycopg.connect(test_url) as conn:
            conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(cls.schema)))
        os.environ["LIFEOS_DATABASE_URL"] = make_conninfo(test_url, options=f"-c search_path={cls.schema}")
        migrate()

    @classmethod
    def tearDownClass(cls):
        with psycopg.connect(cls.test_url) as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(cls.schema)))
        if cls.old_url is None:
            os.environ.pop("LIFEOS_DATABASE_URL", None)
        else:
            os.environ["LIFEOS_DATABASE_URL"] = cls.old_url

    def setUp(self):
        with connection() as conn:
            conn.execute("TRUNCATE tasks,sessions,owner_account RESTART IDENTITY CASCADE")
        provision(EMAIL,PASSWORD)
        self.client = TestClient(app,base_url=ORIGIN,headers=HEADERS)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__,None,None,None)

    def signin(self, client=None, password=PASSWORD):
        client = client or self.client
        return client.post("/api/login",json={"email":EMAIL,"password":password})

    def test_health_and_migrations(self):
        self.assertEqual(self.client.get("/api/health").json()["version"],"0.2.0")
        migrate()
        with connection() as conn:
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM schema_versions").fetchone()["n"],1)
        self.assertEqual(self.client.get("/docs").status_code,404)

    def test_missing_and_forged_session(self):
        for path in ("session","tasks","modules"):
            self.assertEqual(self.client.get("/api/"+path).status_code,401)
        self.assertEqual(self.client.post("/api/tasks",json={"title":"test"}).status_code,401)
        self.client.cookies.set(COOKIE,"x"*43)
        self.assertEqual(self.client.get("/api/tasks").status_code,401)

    def test_cookie_and_hashes(self):
        response = self.signin()
        self.assertEqual(response.status_code,200)
        cookie = response.headers["set-cookie"]
        self.assertIn("HttpOnly",cookie)
        self.assertIn("SameSite=strict",cookie)
        self.assertIn("Max-Age=28800",cookie)
        self.assertEqual(response.headers["cache-control"],"no-store")
        token = self.client.cookies.get(COOKIE)
        with connection() as conn:
            self.assertEqual(conn.execute("SELECT token_hash FROM sessions").fetchone()["token_hash"],token_hash(token))
        self.assertEqual(self.client.get("/api/session").json(),{"email":EMAIL})

    def test_csrf_and_host(self):
        self.signin()
        for origin, marker in (("https://evil.example","1"),(ORIGIN,""),("http://localhost:5173","1")):
            response = self.client.post("/api/tasks",headers={"Origin":origin,"X-LifeOS-Request":marker},json={"title":"blocked"})
            self.assertEqual(response.status_code,403)
        self.assertEqual(self.client.get("/api/session",headers={"Host":"evil.example"}).status_code,400)

    def test_persistence_and_task_lifecycle(self):
        self.signin()
        task = self.client.post("/api/tasks",json={"title":"  Durable task  ","priority":"High"}).json()
        self.assertEqual(task["title"],"Durable task")
        with TestClient(app,base_url=ORIGIN,headers=HEADERS) as other:
            self.assertEqual(self.signin(other).status_code,200)
            self.assertEqual(other.get("/api/tasks").json(),[task])
            self.assertTrue(other.patch(f"/api/tasks/{task['id']}",json={"done":True}).json()["done"])
        self.assertTrue(self.client.get("/api/tasks").json()[0]["done"])
        self.assertEqual(self.client.delete(f"/api/tasks/{task['id']}").status_code,204)
        self.assertEqual(self.client.get("/api/tasks").json(),[])

    def test_validation_and_not_found(self):
        self.signin()
        for body in ({"title":"  "},{"title":"x"*121},{"title":"a","priority":"Urgent"},{"title":"a","owner_id":2}):
            self.assertEqual(self.client.post("/api/tasks",json=body).status_code,422)
        self.assertEqual(self.client.patch("/api/tasks/99",json={"done":"true"}).status_code,422)
        self.assertEqual(self.client.patch("/api/tasks/99",json={"done":True}).status_code,404)
        self.assertEqual(self.client.delete("/api/tasks/99").status_code,404)
        bad = self.client.post("/api/login",json={"email":EMAIL,"password":"secret"*30})
        self.assertEqual(bad.status_code,422)
        self.assertNotIn("secret",bad.text)

    def test_logout_revokes_token(self):
        self.signin()
        token = self.client.cookies.get(COOKIE)
        self.assertEqual(self.client.post("/api/logout").status_code,204)
        self.client.cookies.set(COOKIE,token)
        self.assertEqual(self.client.get("/api/session").status_code,401)

    def test_expired_session(self):
        self.signin()
        with connection() as conn:
            conn.execute("UPDATE sessions SET expires_at=now()-interval '1 second'")
        self.assertEqual(self.client.get("/api/tasks").status_code,401)

    def test_reset_revokes_and_preserves_tasks(self):
        self.signin()
        self.client.post("/api/tasks",json={"title":"Keep me"})
        with self.assertRaises(ValueError):
            provision(EMAIL,PASSWORD)
        provision(EMAIL,PASSWORD+"-new",reset=True)
        self.assertEqual(self.client.get("/api/tasks").status_code,401)
        self.assertEqual(self.signin(password=PASSWORD).status_code,401)
        self.assertEqual(self.signin(password=PASSWORD+"-new").status_code,200)
        self.assertEqual(self.client.get("/api/tasks").json()[0]["title"],"Keep me")
        revoke_sessions()
        self.assertEqual(self.client.get("/api/session").status_code,401)

    def test_rate_limit(self):
        for _ in range(5):
            self.assertEqual(self.signin(password="incorrect").status_code,401)
        self.assertEqual(self.signin().status_code,429)
        with connection() as conn:
            conn.execute("UPDATE login_throttle SET window_start=now()-interval '61 seconds'")
        self.assertEqual(self.signin().status_code,200)

    def test_session_rotation(self):
        self.signin()
        first = self.client.cookies.get(COOKIE)
        self.signin()
        second = self.client.cookies.get(COOKIE)
        self.assertNotEqual(first,second)
        self.client.cookies.set(COOKIE,first,domain="127.0.0.1",path="/")
        self.assertEqual(self.client.get("/api/session").status_code,401)

    def test_concurrent_task_limit(self):
        self.signin()
        token = self.client.cookies.get(COOKIE)
        with connection() as conn:
            conn.execute("INSERT INTO tasks(owner_id,title,priority) SELECT 1,'seed','Normal' FROM generate_series(1,99)")
        def create(n):
            with TestClient(app,base_url=ORIGIN,headers=HEADERS,cookies={COOKIE:token}) as other:
                return other.post("/api/tasks",json={"title":f"Task {n}"}).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(create,range(2))),[201,409])
        self.assertEqual(len(self.client.get("/api/tasks").json()),100)

    def test_registry(self):
        self.signin()
        modules = self.client.get("/api/modules").json()
        self.assertEqual(len({m["id"] for m in modules}),8)
        self.assertEqual([m["id"] for m in modules if m["status"]=="available"],["tasks"])


if __name__ == "__main__":
    unittest.main()
