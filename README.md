# Family Budget Agent (Graduation Project 2)

The `gp2-agent` branch holds the work of Graduation Project 2: a ReAct tool-calling agent for household budgets.

`baseline/` is Graduation Project 1 ("ميزان"), unchanged. Run it from inside that folder with the root environment:

```
cd baseline
..\venv\Scripts\python -m streamlit run app.py
```

The architecture is specified in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Quick start

On Windows, with `backend/.venv`, `backend/.env` and `web/node_modules` in place, and Ollama running with `bge-m3`:

```
.\start.ps1
```

It checks Ollama and `backend/.env`, opens ChromaDB (port 8001), the server (port 8000) and the web interface (port 5173)
in three windows, waits until `/health` answers, and opens http://localhost:5173 in the browser. To close the three
windows:

```
.\stop.ps1
```

If PowerShell refuses to run the scripts, use `powershell -ExecutionPolicy Bypass -File .\start.ps1`.

## Demo family for presentations

`backend/scripts/seed_demo.py` creates «عائلة أبو سامر» in the development database: the manager `demo_abu_samer` and the
member `demo_um_samer`, with three months of expenses that end today, budget limits, one alert and a savings goal. Choose
the two passwords yourself (at least 8 characters). In PowerShell:

```
cd backend
$env:DEMO_MANAGER_PASSWORD = "..."
$env:DEMO_MEMBER_PASSWORD = "..."
.venv\Scripts\python -m scripts.seed_demo --reset
```

`--reset` deletes the demo family, and only it, then creates it again. Run it on the day of the presentation, so that the
data ends on that day. To index the expenses for search by meaning, start Ollama and ChromaDB first.

## Running with Docker

`docker-compose.yml` runs three services: `api` (FastAPI, port 8000), `chroma` (ChromaDB 1.5.7, port 8001) and `web`
(the React build behind nginx, port 5173). Ollama is not a container: it stays on the host, and the `api` reaches it
at `host.docker.internal:11434`, so start `ollama serve` with `bge-m3` pulled first. Without Ollama the API still
works, and search by meaning answers "not available".

```
copy backend\.env.example backend\.env      (then fill in GROQ_API_KEY and JWT_SECRET)
docker compose up --build
```

Then open http://localhost:5173. `http://localhost:8000/health` reports the database, ChromaDB and Ollama.

- `backend/.env` is optional and is read at run time only. It is never copied into an image. Compose sets the
  database path, the ChromaDB host and the Ollama address itself.
- The database is `backend/data/fba.db` on the host, mounted into the container. ChromaDB keeps its vectors in the
  named volume `chroma-data`. That volume starts empty, so to embed the existing expenses run:
  `docker compose exec api python -m app.rag.reindex`
- To create the demo family, set `SEED_MANAGER_PASSWORD` and `SEED_MEMBER_PASSWORD` in `backend/.env` and run:
  `docker compose exec api python -m app.db.seed`
- The web image is built with `VITE_API_URL=http://localhost:8000`. To use another address, change the build argument
  in `docker-compose.yml` and also add the page's address to `CORS_ORIGINS`.
- The memory limits (api 768 MB, chroma 1 GB, web 64 MB) leave room for Ollama on a 7.7 GB laptop.

These files were checked on GitHub Actions (`.github/workflows/ci.yml`), not on the student's laptop, where Docker is
not installed. On every push to `gp2-agent` or `comments-app`, the workflow:

- runs the tests: backend and eval pytest, then web npm test and build;
- builds both images;
- starts `api` and `chroma`;
- requires `/health` to answer 200 with the database and ChromaDB ok.
