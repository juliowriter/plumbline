# Setup

How to set up, run and reach Plumbline. Read before changing containers, settings or CI.

---

## Development server

1. Install uv, then run `uv sync`.
2. Create `local.mk` (not in git) with `REMOTE = user@container-server`.
3. Copy `.env.example` to `.env`. For the CLI, only `PLUMBLINE_GITHUB_TOKEN` matters.

## Container server

`make remote-up` copies the code to `/opt/plumbline` and starts the containers. The server has its own `.env` there with `POSTGRES_PASSWORD`; `make sync` never touches it.

It is shared with another service and has no swap, so every container has a memory limit: database 768 MB, worker 768 MB, API 384 MB, and tests 512 MB while they run.

To open the API from your computer, run `ssh -L 8000:127.0.0.1:8000 user@container-server` and visit `http://localhost:8000/docs`.

## Settings

| Variable | Used by | Meaning |
|---|---|---|
| `POSTGRES_PASSWORD` | Compose | Database password (required) |
| `PLUMBLINE_GITHUB_TOKEN` | API, worker, CLI | Read-only GitHub token; optional for public repositories |
| `PLUMBLINE_DATABASE_URL` | API, worker | Set by Compose |
| `PLUMBLINE_TEST_DATABASE_URL` | Tests | Server where tests create and drop the `plumbline_test` database |

The worker's token must only have public access, because the worker reviews addresses that anyone can enter.

## CI

`.github/workflows/ci.yml` runs on pushes to `main` and on pull requests: lint, format, all tests with PostgreSQL, and an image build.
