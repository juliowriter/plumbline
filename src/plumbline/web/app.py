"""The public page and a small JSON API."""

import logging
import re
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Annotated
from urllib.parse import parse_qs
from uuid import UUID

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, PackageLoader, StrictUndefined
from markupsafe import Markup
from pydantic import BaseModel, Field

from plumbline.config import Settings
from plumbline.domain import progress
from plumbline.domain.report import NAMES
from plumbline.github.reader import RepoError, parse_repo
from plumbline.store import db, intake
from plumbline.store.queue import Queue, make_queue
from plumbline.store.reports import make_reports

log = logging.getLogger("plumbline.web")
MAX_FORM = 2000
HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'self'; form-action 'self'; base-uri 'none'; "
        "frame-ancestors 'none'"
    ),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    with db.connect(Settings().database_url.get_secret_value()) as conn:
        db.migrate(conn)
    yield


app = FastAPI(title="Plumbline", lifespan=lifespan, docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"))


def code_names(text: str) -> Markup:
    """Shows `names` as code. Every piece is escaped, so the text can't add HTML."""
    pieces = re.split(r"`([^`\n]+)`", text)  # every second piece was between backticks
    code = Markup("<code>{}</code>")
    return Markup("").join(code.format(p) if i % 2 else p for i, p in enumerate(pieces))


pages = Environment(
    loader=PackageLoader("plumbline.web"), autoescape=True, undefined=StrictUndefined
)
pages.filters["code_names"] = code_names


@app.middleware("http")
async def security_headers(request: Request, call_next) -> Response:
    response = await call_next(request)
    response.headers.update(HEADERS)
    return response


def connection() -> Iterator[psycopg.Connection]:
    with db.connect(Settings().database_url.get_secret_value()) as conn:
        yield conn


@lru_cache
def _queue(url: str, region: str) -> Queue:
    return make_queue(url, region)


def queue() -> Queue:
    settings = Settings()
    return _queue(settings.queue_url, settings.aws_region)


Conn = Annotated[psycopg.Connection, Depends(connection)]
Runs = Annotated[Queue, Depends(queue)]


class RunRequest(BaseModel):
    repo: str = Field(max_length=200)


def page(name: str, status: int = 200, **values) -> HTMLResponse:
    return HTMLResponse(pages.get_template(name).render(**values), status)


def index(status: int = 200, error: str = "", repo: str = "", saved: UUID | None = None):
    limit = Settings().visitor_daily_reviews
    return page("index.html", status, error=error, repo=repo, saved=saved, limit=limit)


def submit(request: Request, conn: psycopg.Connection, runs: Queue, repo: str) -> UUID:
    settings = Settings()
    visitor = intake.visitor_id(
        request.client.host if request.client else "",
        settings.visitor_secret.get_secret_value(),
        datetime.now(UTC).date(),
    )
    limits = intake.DailyLimits(
        reviews_per_visitor=settings.visitor_daily_reviews,
        usd=settings.daily_limit_usd,
        usd_per_review=settings.review_limit_usd,
    )
    run_id, new = intake.request_review(conn, repo, visitor, limits)
    if new:
        try:
            runs.send(run_id)
        except Exception as error:
            log.error("a run could not be queued: %s", type(error).__name__)
            db.fail(conn, run_id, "The review could not be started")
            raise HTTPException(503, "The review could not be started. Try again later.") from error
    return run_id


@app.get("/healthz")
def healthz(conn: Conn) -> dict[str, str]:
    conn.execute("SELECT 1 FROM runs LIMIT 1")
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def home() -> HTMLResponse:
    return index()


async def form_repo(request: Request) -> str:
    """The one form field, without a package for forms."""
    body = b""
    async for part in request.stream():
        body += part
        if len(body) > MAX_FORM:
            raise HTTPException(413, "The form is too long")
    return parse_qs(body.decode("utf-8", "replace")).get("repo", [""])[0][:200]


@app.post("/", response_class=HTMLResponse)
def review(
    request: Request, conn: Conn, runs: Runs, address: Annotated[str, Depends(form_repo)]
) -> Response:
    try:
        repo = parse_repo(address)
    except RepoError as error:
        return index(422, str(error), address)
    try:
        run_id = submit(request, conn, runs, repo)
    except intake.Refused as error:
        return index(429, str(error), address, intake.latest_report(conn, repo))
    except HTTPException as error:
        return index(error.status_code, error.detail, address)
    return RedirectResponse(f"/runs/{run_id}", 303)


@app.get("/runs/{run_id}", response_class=HTMLResponse)
def show_run(run_id: str, conn: Conn) -> HTMLResponse:
    try:
        run = db.get_run(conn, UUID(run_id))
    except ValueError:
        run = None
    if run is None:
        return index(404, "That report doesn't exist.")
    names = {c.value: name for c, name in NAMES.items()}
    return page(
        "run.html",
        run=run,
        names=names,
        base=f"https://github.com/{run['repo']}",
        steps=progress.steps(run["progress"]),
        finished=progress.finished(run["progress"]),
        total=progress.TOTAL,
        seconds=int((datetime.now(UTC) - run["created_at"]).total_seconds()),
    )


@app.post("/api/runs", status_code=202)
def create_run(body: RunRequest, request: Request, conn: Conn, runs: Runs) -> dict[str, UUID]:
    try:
        repo = parse_repo(body.repo)
    except RepoError as error:
        raise HTTPException(422, str(error)) from error
    try:
        return {"id": submit(request, conn, runs, repo)}
    except intake.Refused as error:
        raise HTTPException(429, str(error)) from error


@app.get("/api/runs/{run_id}")
def read_run(run_id: UUID, conn: Conn) -> dict:
    run = db.get_run(conn, run_id)
    if run is None:
        raise HTTPException(404, "Run not found")
    return run


@app.get("/api/runs/{run_id}/report.md", response_class=PlainTextResponse)
def read_report(run_id: UUID, conn: Conn) -> str:
    run = db.get_run(conn, run_id)
    if run is None or not run["report"]:
        raise HTTPException(404, "Report not found")
    return make_reports(Settings()).load(run["report"])
