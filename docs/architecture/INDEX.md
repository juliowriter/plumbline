# Architecture

How the code is organized and how a review runs.

## Documents

| Document | Description |
|----------|-------------|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Module map, the review graph node by node, saved reports, cost limit, untrusted content, API routes, tables, queue rules and error handling |

## Quick Reference
- `domain/` is pure; everything that touches the outside world is in `github/`, `providers/`, `retrieval/`, `agent/`, `store/`, `web/`, `evaluation/`, `tracing.py`, `service.py`, `worker.py` and `cli.py`
- The API applies database migrations when it starts
