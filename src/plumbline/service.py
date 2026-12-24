"""Runs one review from start to finish. Used by the worker and the command line."""

import logging
from dataclasses import asdict
from typing import Any
from uuid import UUID

import psycopg

from plumbline.agent.graph import Tools, build_graph
from plumbline.config import Settings
from plumbline.domain.budget import Budget, BudgetExceeded
from plumbline.domain.models import RepoSnapshot
from plumbline.domain.report import Review
from plumbline.github.reader import GitHubReader, RepoError
from plumbline.providers.base import ChatModel, ModelError, Usage
from plumbline.retrieval.base import Retriever
from plumbline.store import db
from plumbline.store.reports import ReportStore, make_reports
from plumbline.tracing import LangfuseTrace, NoTrace, Trace, make_client

log = logging.getLogger("plumbline.review")

# Raise this when checks, prompts, guides or scoring change, so saved reports are not reused.
REVIEW_VERSION = "6"


class Reviewer:
    def __init__(
        self,
        conn: psycopg.Connection,
        reader: GitHubReader,
        retriever: Retriever,
        model: ChatModel,
        reports: ReportStore,
        limit_usd: float,
        langfuse: Any = None,
    ) -> None:
        self._conn = conn
        self._reader = reader
        self._retriever = retriever
        self._model = model
        self._reports = reports
        self._limit = limit_usd
        self._langfuse = langfuse
        self.version = f"{REVIEW_VERSION}:{model.name}"

    def run(self, run_id: UUID, repo: str, *, allow_private: bool = False, ref: str = "") -> bool:
        """Review a repository and store the result. False when it failed."""
        budget = Budget(self._limit)
        trace: Trace = NoTrace()
        try:
            head = self._reader.head(repo, allow_private=allow_private, ref=ref)
            if db.reuse(self._conn, run_id, head.name, head.sha, self.version):
                log.info("run %s answered with a saved review", run_id)
                return True

            def save(
                snapshot: RepoSnapshot, review: Review, markdown: str, usage: list[Usage]
            ) -> None:
                self._store(run_id, snapshot, review, markdown, usage, budget)

            if self._langfuse is not None and not head.private:
                about = {"repo": head.name, "commit": head.sha, "version": self.version}
                trace = LangfuseTrace(self._langfuse, "review", {**about, "run": str(run_id)})
            build_graph(
                Tools(
                    fetch=lambda: self._reader.read_at(head),
                    retriever=self._retriever,
                    model=self._model,
                    save=save,
                    budget=budget,
                    run_id=run_id,
                    trace=trace,
                    progress=lambda step: db.advance(self._conn, run_id, step),
                )
            ).invoke({})
        except psycopg.Error:
            raise
        except (RepoError, ModelError, BudgetExceeded) as error:
            log.info("run %s stopped: %s", run_id, error)
            db.fail(self._conn, run_id, str(error), budget.spent)
            return False
        except Exception as error:
            # The message or traceback could hold repository text, so only the type is logged.
            log.error("run %s failed: %s", run_id, type(error).__name__)
            db.fail(self._conn, run_id, "Something went wrong during the review", budget.spent)
            return False
        finally:
            trace.end({"cost_usd": budget.spent})
        log.info("run %s done, $%.4f", run_id, budget.spent)
        return True

    def _store(
        self,
        run_id: UUID,
        repo: RepoSnapshot,
        review: Review,
        markdown: str,
        usage: list[Usage],
        budget: Budget,
    ) -> None:
        db.finish(
            self._conn,
            run_id,
            {
                "repo": repo.full_name,
                "commit_sha": repo.commit_sha,
                "version": self.version,
                "private": repo.private,
                "checks": [asdict(c) for c in review.checks],
                "score": review.total,
                "scores": dict(review.scores),
                "ratings": review.ratings,
                "summary": review.summary,
                "fixes": [asdict(f) for f in review.fixes],
                "usage": [asdict(u) for u in usage],
                "cost_usd": budget.spent,
                "report": self._reports.save(run_id, markdown),
            },
            [asdict(f) for f in review.findings],
        )


def make_reviewer(settings: Settings, conn: psycopg.Connection, reader: GitHubReader) -> Reviewer:
    # Imported here so `plumbline check` starts fast and needs no cloud packages.
    from plumbline.providers.claude import ClaudeModel
    from plumbline.providers.titan import TitanEmbedder
    from plumbline.retrieval.postgres import PostgresRetriever

    key = settings.anthropic_api_key.get_secret_value()
    if not key:
        raise ModelError("ANTHROPIC_API_KEY is not set")
    retriever = PostgresRetriever(conn, TitanEmbedder(settings.aws_region))
    retriever.index_guides()
    return Reviewer(
        conn,
        reader,
        retriever,
        ClaudeModel(key, settings.model),
        make_reports(settings),
        settings.review_limit_usd,
        make_client(settings),
    )
