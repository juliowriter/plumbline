# Plumbline

Plumbline scores how ready a GitHub repository is for AI-assisted development. It looks at five areas: project rules, documentation, tests, deploy safety and change history. Every finding points to a file and line, a commit, or the places that were searched.

**Status:** early. The fact checks, a small API and a worker are done. The AI review, evaluation and public site come next.

## Try it

You need [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run plumbline check owner/name
```

Public repositories need no token. GitHub allows about 20 checks an hour without one.

## Run everything

With Docker:

```bash
cp .env.example .env          # then set POSTGRES_PASSWORD
docker compose up -d --build --wait
curl -X POST localhost:8000/api/runs -H 'content-type: application/json' -d '{"repo": "owner/name"}'
curl localhost:8000/api/runs/<id>
```

## Tests

```bash
make check                                              # lint and unit tests
docker compose --profile test run --rm --build test     # all tests, with PostgreSQL
```

## How it stays safe

- It reads repositories through the GitHub API. It never clones them or runs their code.
- The API reviews public repositories only.
- When it finds a committed secret, it reports the file and line, never the value.

More in [docs/](docs/architecture/INDEX.md).
