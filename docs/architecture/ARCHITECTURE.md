# Architecture

What each module does and how a review moves through the system. Read before adding a module, route or table.

---

## Modules (`src/plumbline/`)

| Module | Role |
|---|---|
| `domain/models.py` | Shared types: `RepoSnapshot`, `CheckResult`, `Evidence`, `Category` |
| `domain/selection.py` | Which files are read, in what order, within `Limits` |
| `domain/commands.py` | Finds test commands in CI, deploy scripts, npm scripts and Makefiles |
| `domain/checks.py` | The 20 fact checks |
| `domain/secrets.py` | Finds committed credentials without repeating them |
| `domain/evidence.py` | Builds evidence and confirms that it exists |
| `domain/scoring.py` | Caps, category scores and the total |
| `github/reader.py` | Validates the address and reads a repository through the API |
| `store/db.py` | Migrations and the run queue |
| `web/app.py` | FastAPI routes |
| `worker.py` | Takes runs from the queue |
| `cli.py` | `plumbline check` |

## Review flow

1. `POST /api/runs` checks the address and adds a row to `runs`.
2. The worker claims the oldest waiting row.
3. `GitHubReader.read` refuses private repositories, then reads the file tree, 50 commits and the selected files, all at one commit.
4. `run_checks` produces the results, which are stored as JSON.

## API

| Route | Result |
|---|---|
| `GET /healthz` | 200 when the database and its tables answer |
| `POST /api/runs` `{"repo": "..."}` | 202 with `id`; 422 for a bad address |
| `GET /api/runs/{id}` | Status, error and checks; 404 when unknown |

The API has no rate limit yet, so it must not be exposed to the internet before milestone 4.

## Queue

- The `runs` table is the queue. `FOR UPDATE SKIP LOCKED` stops two workers from taking the same row.
- A run still `running` after 15 minutes is taken again, up to 3 attempts, then marked `failed`.
- `RepoError` messages are written for users and stored as they are. Any other error is logged, and the user sees a general message.

## Database

Migrations are SQL files in `store/migrations/`, applied in name order under a lock. Never edit one that has been applied; add a new file.

`runs`: `id`, `repo`, `commit_sha`, `status` (`queued`, `running`, `done`, `failed`), `attempts`, `error`, `checks` (JSON), `created_at`, `started_at`, `finished_at`.
