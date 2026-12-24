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
| `domain/docs.py` | Finds the documentation and how an AI reaches it: indexes, menus, skills, search, outside links |
| `domain/comments.py` | Finds source files that open with a note on what they are for |
| `domain/secrets.py` | Finds committed credentials without repeating them |
| `domain/evidence.py` | Builds evidence and confirms that it exists |
| `domain/scoring.py` | Caps, category scores and the total |
| `domain/rubric.py` | The seven quality criteria with a definition for each score |
| `domain/findings.py` | Confirms the model's quotes and finds their lines |
| `domain/chunking.py` | Splits files into pieces for search |
| `domain/budget.py` | Reserves money before each model call |
| `domain/progress.py` | The steps shown while a review runs |
| `domain/report.py` | Builds the Markdown report and escapes repository text |
| `agent/graph.py`, `agent/prompts.py` | The review graph, prompts, search queries and answer shapes |
| `knowledge/` | Seven guides on what good looks like, given to the model |
| `providers/` | Claude and Titan embeddings behind the interfaces in `base.py` |
| `retrieval/` | `Retriever` interface, hybrid search in PostgreSQL, and in Azure AI Search for the comparison only |
| `evaluation/` | Golden set, hand scoring, runner and metrics; see `docs/evaluation/` |
| `tracing.py` | Optional Langfuse traces of public reviews |
| `service.py` | Runs one review: saved report, graph, storage, errors |
| `github/reader.py` | Validates the address and reads a repository through the API |
| `store/db.py` | Migrations, run queue and saved reviews |
| `store/intake.py` | Visitor limits and the daily budget |
| `store/queue.py` | Tells the worker about runs: the table alone, or SQS |
| `store/reports.py` | Markdown reports, on disk or in S3 |
| `web/app.py`, `web/templates/` | Public page and JSON API |
| `worker.py` | Takes runs from the queue |
| `cli.py` | `plumbline check` and `plumbline review` |

## Review flow

1. `POST /api/runs` checks the address and adds a row to `runs`.
2. The worker claims the oldest waiting row.
3. `GitHubReader.head` refuses private repositories and finds the latest commit. If a finished review exists for the same commit and version, it is copied at no cost.
4. Otherwise the graph runs:

| Node | Does |
|---|---|
| `fetch_repo` | Reads the file tree, 50 commits and the selected files, all at one commit |
| `index` | Hides secrets, splits files and stores their embeddings |
| `static_checks` | Runs the fact checks. The last node that sees the original text |
| `assess` | One model call per category, in parallel: ratings and findings |
| `verify` | Drops findings whose quote isn't in the file. Sends a category back once when fewer than half survive or a criterion has none |
| `synthesize` | Code calculates the scores; the model writes the summary and fixes, which must point to known problems |
| `save` | Stores the review and the report |

- A criterion with nothing to rate gets 0 without a model call. One without confirmed evidence is not rated and is listed in the report.
- Raise `REVIEW_VERSION` in `service.py` when checks, prompts, guides or scoring change. Otherwise old reports are reused.

## Cost

`Budget` reserves the worst case before each call and waits for running calls to settle. A review that would pass `PLUMBLINE_REVIEW_LIMIT_USD` stops and fails without a score. Prices are in `providers/claude.py`. Embedding cost is not counted; it is a small fraction of a cent.

## Untrusted content

Repository text goes to the model as JSON data under one key, the model has no tools, and quotes and fix references are checked in code. `tests/unit/test_agent.py` covers a model that obeys a hostile repository; `make test-live` asks the real model.

## API

| Route | Result |
|---|---|
| `GET /healthz` | 200 when the database and its tables answer |
| `GET /`, `POST /` | The form; sends the visitor to `/runs/{id}` |
| `GET /runs/{id}` | The report as a page, or the finished steps while the review runs; it refreshes itself every 3 seconds |
| `POST /api/runs` `{"repo": "..."}` | 202 with `id`; 422 for a bad address; 429 past a limit |
| `GET /api/runs/{id}` | Status, scores, findings, fixes and checks; 404 when unknown or private |
| `GET /api/runs/{id}/report.md` | The Markdown report |

Repository text is escaped by the templates, and the page allows no scripts.

## Limits

`store/intake.py` decides under one lock, per UTC day:

- 3 reviews per visitor. Answers from a saved report and failures that cost nothing don't count, but 20 requests of any kind do.
- $5 in total. Each waiting or running review counts as $0.50 until its real cost is known.
- A second request for a repository that is being reviewed joins the open review.

A visitor is a keyed hash of the address and the date (the /64 network for IPv6). The address itself is never stored, so the web servers write no access log.

## Queue

- The `runs` table is the source of truth. On AWS, an SQS message carries only the run's id and is removed after the run is handled; after 3 deliveries it goes to the dead-letter queue. In development the worker reads the table.
- `FOR UPDATE SKIP LOCKED` stops two workers from taking the same row.
- A run still `running` after 15 minutes is taken again, up to 3 attempts, then marked `failed`.
- `RepoError`, `ModelError` and `BudgetExceeded` messages are written for users and stored as they are. For any other error only its type is logged, because the text could hold repository content, and the user sees a general message.

## Database

Migrations are SQL files in `store/migrations/`, applied in name order under a lock. Never edit one that has been applied; add a new file.

`runs`: `id`, `repo`, `commit_sha`, `status` (`queued`, `running`, `done`, `failed`), `attempts`, `error`, `checks` (JSON), `version`, `private`, `score`, `scores`, `ratings`, `summary`, `fixes`, `usage`, `cost_usd`, `report`, `visitor`, `progress` (finished steps, emptied when a run is retried), `created_at`, `started_at`, `finished_at`.

`findings`: one row per confirmed finding, with its evidence as JSON.

`chunks`: searchable pieces with a 1024-number embedding and a full-text column. `run_id` is empty for the guides, which are reloaded only when they change. Pieces are deleted when their run ends.
