from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from plumbline.config import Settings
from plumbline.github.reader import RepoError, parse_repo
from plumbline.store import db
from plumbline.store.reports import DiskReports


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    with db.connect(Settings().database_url.get_secret_value()) as conn:
        db.migrate(conn)
    yield


app = FastAPI(title="Plumbline", lifespan=lifespan)


def connection() -> Iterator[psycopg.Connection]:
    with db.connect(Settings().database_url.get_secret_value()) as conn:
        yield conn


Conn = Annotated[psycopg.Connection, Depends(connection)]


class RunRequest(BaseModel):
    repo: str = Field(max_length=200)


@app.get("/healthz")
def healthz(conn: Conn) -> dict[str, str]:
    conn.execute("SELECT 1 FROM runs LIMIT 1")
    return {"status": "ok"}


@app.post("/api/runs", status_code=202)
def create_run(body: RunRequest, conn: Conn) -> dict[str, UUID]:
    try:
        repo = parse_repo(body.repo)
    except RepoError as error:
        raise HTTPException(422, str(error)) from error
    return {"id": db.enqueue(conn, repo)}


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
    return DiskReports(Settings().reports_dir).load(run["report"])
