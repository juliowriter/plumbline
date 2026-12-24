# Plumbline

**Try it: [plumbline.tyo.ai](https://plumbline.tyo.ai)**

Plumbline scores how ready a GitHub repository is for AI-assisted development. It looks at five areas: project rules, documentation, tests, deploy safety and change history. You get a score out of 100, what to fix first, and evidence for every finding: a file and line, a commit, or the places that were searched.

It is built on one idea: **the model reads and explains, and code decides.** The model never sets the final score, and a finding is dropped when its quote isn't in the file.

## Results

One person scored 20 repositories by hand. Eight were used to tune the tool. The other 12 were held out: scored before any of their results were shown, and reviewed once.

| | 12 held-out repositories |
|---|---|
| Scores within one point of the person's (0-4) | **85%** (51 of 60) |
| The same, by always guessing one score | 68% |
| Identical scores | 43% |
| Evidence that really exists in the repository | **100%** (376 of 376) |
| Cost of one review | **$0.12** |
| Time for one review, median | 108 seconds |

What these numbers don't show:

- The repositories and the scores come from the same person, so this is agreement with one judgment, not general accuracy.
- 85% was the target, and one more miss would have put it below.
- It is weakest on tests, where 67% is worse than a constant guess (83%), and on deploy safety, where 75% only equals one.

Two search engines answered the same 24 questions, with the same text and the same vectors:

| A right file is | PostgreSQL, used by the site | Azure AI Search |
|---|---|---|
| first | 9 of 24 | **15 of 24** |
| in the top 3 | 19 of 24 | **20 of 24** |
| in the top 5 | 21 of 24 | **23 of 24** |

Azure did better, most clearly at putting the right file first, though 24 questions is a small sample. The site stays on PostgreSQL: the model reads several results rather than only the first, and one database is simpler and cheaper to run. Whether Azure's search would improve the scores wasn't measured.

[How everything is measured](docs/evaluation/ABOUT.md).

## How it works

```mermaid
flowchart LR
    V[Visitor] --> C[Caddy, HTTPS] --> A[FastAPI]
    A --> P[(PostgreSQL + pgvector)]
    A --> Q[SQS] --> W[Worker]
    W --> P
    W --> G[GitHub API]
    W --> T[Titan embeddings, Bedrock]
    W --> M[Claude]
    W --> S[(S3 reports)]
```

Each review is a LangGraph graph:

```mermaid
flowchart LR
    R[Read files] --> I[Hide secrets, index] --> F[20 fact checks] --> X[Rate 5 areas in parallel]
    X --> Y{Quotes confirmed?}
    Y -- too few, once --> X
    Y -- yes --> Z[Score in code, write summary] --> E[Save report]
```

- **Search** combines meaning (vectors) and words (full text) in PostgreSQL. Azure AI Search sits behind the same interface, for comparison.
- **Cost** is reserved before each model call. A review stops at $0.50, and the site at $5 a day.
- **AWS** is one small server, about $18 a month, described in Terraform: `make up` creates it and `make down` removes it. A deploy that fails its health check rolls back by itself.
- **Every change** is tested, and changes to the code or guides must also keep the evaluation results. Plumbline must score its own repository at 90 or more.

## Run it yourself

You need [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run plumbline check owner/name
```

Public repositories need no token. GitHub allows about 20 checks an hour without one.

## Run full reviews

With Docker. A review also needs a Claude key in `.env` and AWS credentials for Titan embeddings in `.aws-dev/credentials`:

```bash
cp .env.example .env          # then set POSTGRES_PASSWORD
docker compose up -d --build --wait
curl -X POST localhost:8000/api/runs -H 'content-type: application/json' -d '{"repo": "owner/name"}'
curl localhost:8000/api/runs/<id>
curl localhost:8000/api/runs/<id>/report.md
```

## Tests

```bash
make check                                              # lint and unit tests
docker compose --profile test run --rm --build test     # all tests, with PostgreSQL
```

## How it stays safe

- It reads repositories through the GitHub API. It never clones them or runs their code.
- The API reviews public repositories only.
- Repository text is treated as data: the model has no tools and never sets a score, and every quote is checked in code.
- When it finds a committed secret, it reports the file and line, never the value.

More in [docs/](docs/architecture/INDEX.md).

## License

[PolyForm Strict 1.0.0](LICENSE): you may read and use the code for noncommercial purposes, but not change or redistribute it. It is source-available, not open source.
