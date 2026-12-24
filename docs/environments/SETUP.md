# Setup

How to set up, run and reach Plumbline. Read before changing containers, settings or CI.

---

## Development server

1. Install uv, then run `uv sync`.
2. Create `local.mk` (not in git) with `REMOTE = user@container-server`.
3. Copy `.env.example` to `.env`. For the CLI, only `PLUMBLINE_GITHUB_TOKEN` matters for `plumbline check`.

A full review also needs PostgreSQL, a Claude key and AWS credentials, so it runs on the container server:

```bash
make remote-review REPO=owner/name   # sends the keys, then prints the report
make test-live                       # hostile-repository test with the real model; a few cents
```

`make remote-keys` sends `ANTHROPIC_API_KEY` and the Langfuse keys from `.env` and AWS credentials that last one hour. They come from the role `plumbline-embeddings`, which can only call the Titan embedding model. When they run out, new reviews fail with "The embedding service is unavailable"; run it again.

## Container server

`make remote-up` copies the code to `/opt/plumbline` and starts the containers. The server has its own `.env` there with `POSTGRES_PASSWORD`; `make sync` never touches it.

It is shared with another service and has no swap, so every container has a memory limit: database 768 MB, worker 768 MB, API 384 MB, and tests 512 MB while they run.

To open the API from your computer, run `ssh -L 8000:127.0.0.1:8000 user@container-server` and visit `http://localhost:8000`.

## Settings

| Variable | Used by | Meaning |
|---|---|---|
| `POSTGRES_PASSWORD` | Compose | Database password (required) |
| `PLUMBLINE_GITHUB_TOKEN` | API, worker, CLI | Read-only GitHub token; optional for public repositories |
| `PLUMBLINE_DATABASE_URL` | API, worker | Set by Compose |
| `ANTHROPIC_API_KEY` | Worker, CLI | Claude, for full reviews |
| `PLUMBLINE_MODEL` | Worker, CLI | Default `claude-sonnet-5-6`; needs a price in `providers/claude.py` |
| `PLUMBLINE_AWS_REGION` | Worker, CLI | Default `us-east-2` |
| `PLUMBLINE_REVIEW_LIMIT_USD` | Worker, CLI | Default 0.50 |
| `PLUMBLINE_REPORTS_DIR` | API, worker, CLI | Where reports are saved; a shared volume in Compose |
| `PLUMBLINE_REPORTS_BUCKET`, `PLUMBLINE_QUEUE_URL` | API, worker | S3 and SQS on AWS; empty in development |
| `PLUMBLINE_DAILY_LIMIT_USD`, `PLUMBLINE_VISITOR_DAILY_REVIEWS` | API | Default 5.00 and 3 |
| `PLUMBLINE_VISITOR_SECRET` | API | Key for the visitor hash |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` | Worker, CLI | Tracing of public reviews; optional. The address depends on the account's region |
| `AZURE_SEARCH_ENDPOINT`, `AZURE_SEARCH_KEY` | `make eval-retrieval ENGINE=azure` | Azure AI Search, for the comparison only. Never on the live site |
| `PLUMBLINE_TEST_DATABASE_URL` | Tests | Server where tests create and drop the `plumbline_test` database |

The worker's token must only have public access, because the worker reviews addresses that anyone can enter.

## CI

`.github/workflows/ci.yml` runs on pushes to `main` and on pull requests: lint, format, all tests with PostgreSQL, shell and Terraform checks, and an image build.
