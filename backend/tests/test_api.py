import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
from fastapi.testclient import TestClient

from backend.app import app, COOKIE
from backend.db import connection, migrate, MIGRATIONS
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
        self.assertEqual(self.client.get("/api/health").json()["version"],"0.3.0")
        migrate()
        with connection() as conn:
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM schema_versions").fetchone()["n"],2)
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
        self.assertEqual([m["id"] for m in modules if m["status"]=="available"],["tasks","finance"])


    def finance(self, currency="EUR",month="2026-02"):
        response=self.client.get("/api/finance/snapshot",params={"month":month,"currency":currency})
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    def tx(self, **overrides):
        body={"booked_on":"2026-02-05","kind":"expense","category":"Groceries","amount_minor":1001,"currency":"EUR","note":"market"}
        body.update(overrides)
        return body

    def add_finance(self,**kwargs):
        response=self.client.post("/api/finance/transactions",json=self.tx(**kwargs))
        self.assertEqual(response.status_code,201,response.text)
        return response.json()["id"]

    def test_finance_requires_session_on_all_routes(self):
        requests=[("GET","/snapshot?month=2026-02&currency=EUR",None),("GET","/export?month=2026-02&currency=EUR",None),
                  ("POST","/transactions",self.tx()),("PUT","/transactions/1",self.tx()),("DELETE","/transactions/1",None),
                  ("POST","/import",{"text":"x"}),("PUT","/budgets",{"month":"2026-02","currency":"EUR","category":"Groceries","amount_minor":100}),
                  ("POST","/bills",{"name":"Internet","category":"Utilities","currency":"EUR","amount_minor":100,"due_day":31,"start_month":"2026-02"}),
                  ("POST","/goals",{"name":"Savings","currency":"EUR","target_minor":100,"saved_minor":0}),
                  ("POST","/bills/1/pay",{"month":"2026-02","booked_on":"2026-02-28"})]
        for method,path,body in requests:
            self.assertEqual(self.client.request(method,"/api/finance"+path,json=body).status_code,401,path)
        self.signin()
        self.assertEqual(self.client.post("/api/finance/transactions",json=self.tx(),headers={"Origin":"https://evil.example"}).status_code,403)
        self.assertEqual(self.client.post("/api/logout").status_code,204)
        self.assertEqual(self.client.get("/api/finance/snapshot?month=2026-02&currency=EUR").status_code,401)

    def test_finance_exact_totals_currency_period_edit_delete(self):
        self.signin()
        a=self.add_finance(amount_minor=10)
        self.add_finance(amount_minor=20)
        self.add_finance(kind="income",category="Salary",amount_minor=230000)
        self.add_finance(currency="PLN",amount_minor=9900)
        self.add_finance(booked_on="2026-03-01",amount_minor=12345)
        data=self.finance()
        self.assertEqual((data["income_minor"],data["expense_minor"],data["net_minor"]),(230000,30,229970))
        self.assertEqual(data["categories"],[{"category":"Groceries","amount_minor":30}])
        self.assertEqual(self.finance("PLN")["expense_minor"],9900)
        self.assertEqual(self.finance(month="2026-03")["expense_minor"],12345)
        self.assertEqual(self.client.put(f"/api/finance/transactions/{a}",json=self.tx(amount_minor=100)).status_code,200)
        self.assertEqual(self.finance()["expense_minor"],120)
        self.assertEqual(self.client.delete(f"/api/finance/transactions/{a}").status_code,204)
        self.assertEqual(self.finance()["expense_minor"],20)

    def test_finance_validation(self):
        self.signin()
        for overrides in ({"amount_minor":0},{"amount_minor":1.1},{"amount_minor":"10"},{"amount_minor":True},
                          {"amount_minor":100000001},{"kind":"income"},{"category":"Salary"},{"currency":"JPY"},
                          {"booked_on":"2026-02-30"},{"booked_on":"1999-12-31"},{"note":"x"*241},{"note":"\u0000"},{"owner_id":2}):
            self.assertEqual(self.client.post("/api/finance/transactions",json=self.tx(**overrides)).status_code,422,repr(overrides))
        for month in ("2026-13","2026-2","1999-12","2026-02-01"):
            self.assertEqual(self.client.get("/api/finance/snapshot",params={"month":month,"currency":"EUR"}).status_code,422)
        self.assertEqual(self.finance()["transactions"],[])

    def test_finance_budgets_are_period_currency_scoped_upserts(self):
        self.signin();self.add_finance(amount_minor=12000)
        body={"month":"2026-02","currency":"EUR","category":"Groceries","amount_minor":10000}
        first=self.client.put("/api/finance/budgets",json=body).json()["id"]
        second=self.client.put("/api/finance/budgets",json={**body,"amount_minor":15000}).json()["id"]
        self.assertEqual(first,second)
        self.assertEqual(self.finance()["budgets"],[{"id":first,"category":"Groceries","amount_minor":15000,"spent_minor":12000}])
        self.assertEqual(self.finance("PLN")["budgets"],[])
        self.assertEqual(self.finance(month="2026-03")["budgets"],[])
        self.assertEqual(self.client.delete(f"/api/finance/budgets/{first}").status_code,204)

    def test_finance_bill_due_date_idempotency_history_and_undo(self):
        self.signin()
        bill={"name":"Internet","category":"Utilities","currency":"EUR","amount_minor":3999,"due_day":31,"start_month":"2026-02"}
        bid=self.client.post("/api/finance/bills",json=bill).json()["id"]
        self.assertEqual(self.finance(month="2026-01")["bills"],[])
        self.assertEqual(self.finance()["bills"][0]["due_on"],"2026-02-28")
        self.assertEqual(self.finance(month="2028-02")["bills"][0]["due_on"],"2028-02-29")
        path=f"/api/finance/bills/{bid}/pay"
        self.assertEqual(self.client.post(path,json={"month":"2026-01","booked_on":"2026-01-31"}).status_code,404)
        self.assertEqual(self.client.post(path,json={"month":"2026-02","booked_on":"2026-03-01"}).status_code,422)
        payment={"month":"2026-02","booked_on":"2026-02-28"}
        tid=self.client.post(path,json=payment).json()["id"]
        self.assertEqual(self.client.post(path,json=payment).status_code,409)
        self.assertTrue(self.finance()["bills"][0]["paid"])
        self.assertEqual(self.finance()["expense_minor"],3999)
        self.assertEqual(self.client.put(f"/api/finance/transactions/{tid}",json=self.tx()).status_code,409)
        self.assertEqual(self.client.delete(f"/api/finance/transactions/{tid}").status_code,204)
        self.assertFalse(self.finance()["bills"][0]["paid"])
        new=self.client.post(path,json=payment)
        self.assertEqual(new.status_code,201)
        self.assertEqual(self.client.delete(f"/api/finance/bills/{bid}").status_code,204)
        self.assertEqual(self.finance()["bills"],[])
        self.assertEqual(self.finance()["expense_minor"],3999)

    def test_finance_concurrent_bill_payment(self):
        self.signin()
        bill={"name":"Phone","category":"Utilities","currency":"EUR","amount_minor":1999,"due_day":15,"start_month":"2026-02"}
        bid=self.client.post("/api/finance/bills",json=bill).json()["id"]
        token=self.client.cookies.get(COOKIE)
        def record(_):
            with TestClient(app,base_url=ORIGIN,headers=HEADERS,cookies={COOKIE:token}) as other:
                return other.post(f"/api/finance/bills/{bid}/pay",json={"month":"2026-02","booked_on":"2026-02-15"}).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(record,range(2))),[201,409])
        self.assertEqual(self.finance()["expense_minor"],1999)

    def test_finance_goals_not_ledger_and_update(self):
        self.signin()
        goal={"name":"Emergency fund","currency":"EUR","target_minor":100000,"saved_minor":500}
        gid=self.client.post("/api/finance/goals",json=goal).json()["id"]
        self.assertEqual(self.client.put(f"/api/finance/goals/{gid}",json={**goal,"saved_minor":12345}).status_code,200)
        self.assertEqual(self.finance()["goals"][0]["saved_minor"],12345)
        self.assertEqual(self.finance()["net_minor"],0)
        self.assertEqual(self.finance("PLN")["goals"],[])
        self.assertEqual(self.client.delete(f"/api/finance/goals/{gid}").status_code,204)

    def test_finance_csv_atomic_duplicate_and_formula_safety(self):
        self.signin()
        header="date,kind,category,amount,currency,note\n"
        row1="2026-02-03,expense,Groceries,10.01,EUR,=1+1\n"
        row2="2026-02-04,income,Salary,200.20,PLN,salary\n"
        path="/api/finance/import"
        bad=self.client.post(path,json={"text":header+row1+"2026-02-30,expense,Housing,5.55,EUR,bad\n"})
        self.assertEqual(bad.status_code,422)
        self.assertEqual(self.finance()["transactions"],[])
        self.assertEqual(self.client.post(path,json={"text":header+row1+row2}).json(),{"imported":2})
        self.assertEqual(self.client.post(path,json={"text":header+row2+row1}).status_code,409)
        self.assertEqual(self.finance()["expense_minor"],1001)
        self.assertEqual(self.finance("PLN")["income_minor"],20020)
        response=self.client.get("/api/finance/export?month=2026-02&currency=EUR")
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.headers["cache-control"],"no-store")
        self.assertIn("10.01,EUR,'=1+1",response.text)
        self.assertNotIn("PLN",response.text)
        self.assertEqual(self.client.post(path,json={"text":header+row1*501}).status_code,422)

    def test_v2_schema_upgrade_preserves_tasks_owner_and_session(self):
        old=os.environ["LIFEOS_DATABASE_URL"]
        schema="upgrade_"+uuid4().hex
        with psycopg.connect(self.test_url) as conn:
            conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            os.environ["LIFEOS_DATABASE_URL"]=make_conninfo(self.test_url,options=f"-c search_path={schema}")
            with connection() as conn:
                conn.execute("CREATE TABLE schema_versions(version INTEGER PRIMARY KEY)")
                conn.execute(MIGRATIONS[0])
                conn.execute("INSERT INTO schema_versions VALUES (1)")
            provision(EMAIL,PASSWORD)
            with connection() as conn:
                conn.execute("INSERT INTO tasks(owner_id,title,priority) VALUES (1,'legacy task','High')")
                conn.execute("INSERT INTO sessions VALUES (%s,1,now()+interval '1 hour')",(token_hash("x"*43),))
            migrate();migrate()
            with TestClient(app,base_url=ORIGIN,headers=HEADERS,cookies={COOKIE:"x"*43}) as other:
                self.assertEqual(other.get("/api/tasks").json()[0]["title"],"legacy task")
                self.assertEqual(other.get("/api/finance/snapshot?month=2026-02&currency=EUR").json()["transactions"],[])
                self.assertEqual(self.signin(other).status_code,200)
            with connection() as conn:
                self.assertEqual(conn.execute("SELECT count(*) AS n FROM schema_versions").fetchone()["n"],2)
        finally:
            os.environ["LIFEOS_DATABASE_URL"]=old
            with psycopg.connect(self.test_url) as conn:
                conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


if __name__ == "__main__":
    unittest.main()

