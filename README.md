# LKNZMZD LIFE OS — v0.1.0

A local-only personal operations workspace. The foundation includes a responsive dashboard, read-only module registry API, and temporary task workspace. No accounts, real personal records, external integrations, or persistence yet.

## Run locally (Windows, macOS, Linux)

With Docker installed:

```sh
docker compose up --build
```

Open http://127.0.0.1:8080. The host port is loopback-only.

Without Docker, install Python 3.12 and Node.js 22 (22.12+). From the repository root, create a virtual environment and install `backend/requirements.txt`, then run:

```sh
python -m pip install -r backend/requirements.txt
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

In a second terminal:

```sh
cd frontend
npm install
npm run dev
```

Open http://127.0.0.1:5173. Vite proxies /api to the local backend.

## Verification

```sh
python -m pip install -r backend/requirements-dev.txt
python -m unittest discover -s backend/tests -v
cd frontend
npm install
npm run check
npm run build
```

## Boundaries

This is a prototype, not a production personal-data system. Tasks are held in browser memory and disappear on reload. Module readiness is explicit, never simulated as real live data. The separate Control Center, Career Manager, Second Brain and Lab Manager remain their own systems; LIFE OS will consume summaries rather than duplicate their data.

See [roadmap](docs/ROADMAP.md) and [security](docs/SECURITY.md).
