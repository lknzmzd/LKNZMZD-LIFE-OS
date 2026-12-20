# LKNZMZD LIFE OS — v0.3.0

A local-only personal operations workspace. v0.2 replaces temporary tasks with PostgreSQL storage, owner authentication and revocable sessions. v0.3 adds the private finance ledger, monthly budgets, recurring bill tracking, savings goals, multi-currency views and CSV exchange. See [finance guide](docs/FINANCE.md). The module registry is protected; external integrations remain planned.

## Start with Docker (Windows, macOS, Linux)

1. Copy .env.example to .env. Set LIFEOS_DB_PASSWORD to a unique random password (use a password manager; never commit .env).
2. Run:

```sh
docker compose up -d --build
docker compose exec life-os python -m backend.owner create-owner
```

3. Enter your email and a unique password when prompted. Open http://127.0.0.1:8080 and sign in. The application port is loopback-only; PostgreSQL is not published. No default account or public registration.

Task and finance data persist across app/container restarts in the named volume. Do not run `docker compose down -v` unless you intend to delete the database. Back up before upgrades.

To reset owner credentials or revoke all sessions:

```sh
docker compose exec life-os python -m backend.owner reset-owner
docker compose exec life-os python -m backend.owner revoke-sessions
```

## Verification

Use a disposable PostgreSQL test database, set LIFEOS_TEST_DATABASE_URL to its DSN, then:

```sh
python -m pip install -r backend/requirements-dev.txt
python -m unittest discover -s backend/tests -v
cd frontend
npm install
npm run check
npm run build
```

CI starts its own PostgreSQL container, tests backup recovery and runs a Chromium smoke test on the compiled UI. For development without Docker, supply a PostgreSQL connection via LIFEOS_DATABASE_URL or standard PG environment variables, run `python -m backend.owner create-owner`, start `python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000`, and run `npm run dev` in frontend. Use http://127.0.0.1:5173.

## Boundaries

Still a local development release: no TLS or public deployment, no multi-user registration, no bank or AI integrations. The dashboard caps tasks at 100. Previous v0.1 temporary tasks cannot be recovered after reload. See [backup recovery](docs/BACKUP.md), [security](docs/SECURITY.md), and [roadmap](docs/ROADMAP.md).

