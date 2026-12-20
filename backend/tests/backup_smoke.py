"""One-off recovery drill for the disposable CI databases only."""
import sys
from fastapi.testclient import TestClient
from backend.app import app
from backend.db import connection, migrate
from backend.owner import provision

EMAIL = "recovery@example.test"
PASSWORD = "synthetic-recovery-password"
ORIGIN = "http://127.0.0.1:8080"


def main():
    mode = sys.argv[1]
    migrate()
    with TestClient(app,base_url=ORIGIN,headers={"Origin":ORIGIN,"X-LifeOS-Request":"1"}) as client:
        if mode=="seed":
            provision(EMAIL,PASSWORD)
            assert client.post("/api/login",json={"email":EMAIL,"password":PASSWORD}).status_code==200
            assert client.post("/api/tasks",json={"title":"Recovery drill","priority":"High"}).status_code==201
            assert client.post("/api/finance/transactions",json={"booked_on":"2026-02-06","kind":"income","category":"Salary","amount_minor":100123,"currency":"EUR","note":"backup fixture"}).status_code==201
            assert client.put("/api/finance/budgets",json={"month":"2026-02","currency":"EUR","category":"Housing","amount_minor":50000}).status_code==200
        elif mode=="verify":
            with connection() as conn:
                assert conn.execute("SELECT count(*) AS n FROM sessions").fetchone()["n"]==0
            assert client.post("/api/login",json={"email":EMAIL,"password":PASSWORD}).status_code==200
            tasks = client.get("/api/tasks").json()
            assert len(tasks)==1 and tasks[0]["title"]=="Recovery drill" and tasks[0]["priority"]=="High"
            finance=client.get("/api/finance/snapshot?month=2026-02&currency=EUR").json()
            assert finance["income_minor"]==100123 and finance["budgets"][0]["amount_minor"]==50000
        else:
            raise ValueError("Expected seed or verify")
    print("Recovery drill:",mode,"passed")


if __name__ == "__main__":
    main()

