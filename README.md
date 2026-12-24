# Plumbline

**Try it: [plumbline.tyo.ai](https://plumbline.tyo.ai)**

Plumbline scores how ready a GitHub repository is for AI-assisted development. It looks at five areas: project rules, documentation, tests, deploy safety and change history. Every finding points to a file and line, a commit, or the places that were searched.

**Status:** early. The fact checks, the AI review, a small API and a worker are done, and the scores are [measured against a person's](docs/evaluation/ABOUT.md): on 12 repositories kept aside for the test, 85% are within one point. The 12 belong to the same person who scored them, so this shows agreement with one judgment, not general accuracy. The public site comes next.

## Try it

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
