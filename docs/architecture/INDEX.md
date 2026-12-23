# Architecture

How the code is organized and how a review runs.

## Documents

| Document | Description |
|----------|-------------|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Module map, review flow, API routes, the `runs` table, queue rules and error handling |

## Quick Reference
- `domain/` is pure; everything that touches the outside world is in `github/`, `store/`, `web/`, `worker.py` and `cli.py`
- The API applies database migrations when it starts
