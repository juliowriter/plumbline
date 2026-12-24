"""Runs evaluation cases next to the database. Reads a job from stdin, prints JSON lines.

The job carries the GitHub token and the Azure key, so neither is stored on the server.
Results name a case only by its alias.
"""

import json
import logging
import sys
from concurrent.futures import ThreadPoolExecutor

from plumbline.config import Settings
from plumbline.domain.chunking import chunk_file
from plumbline.domain.evidence import is_valid
from plumbline.domain.models import Category, Evidence, EvidenceKind
from plumbline.domain.secrets import redact
from plumbline.github.reader import GitHubReader
from plumbline.retrieval.base import Query
from plumbline.service import make_reviewer
from plumbline.store import db

AT_ONCE = 3


def _evidence(item: dict) -> Evidence:
    return Evidence(
        EvidenceKind(item["kind"]), item["path"], item["line"], item["quote"],
        tuple(item["searched"]),
    )  # fmt: skip


def review(settings: Settings, reader: GitHubReader, case: dict) -> dict:
    result = {"alias": case["alias"], "group": case["group"]}
    with db.connect(settings.database_url.get_secret_value()) as conn:
        reviewer = make_reviewer(settings, conn, reader)
        run_id = db.start(conn, case["repo"])
        ok = reviewer.run(run_id, case["repo"], allow_private=case["private"], ref=case["sha"])
        run = conn.execute("SELECT * FROM runs WHERE id = %s", (run_id,)).fetchone()
        if not ok:
            return {**result, "error": run["error"]}
        # A saved review costs nothing the second time, so report what the first one took
        first = conn.execute(
            "SELECT cost_usd::float8 AS cost, extract(epoch FROM finished_at - started_at)::float8"
            " AS seconds FROM runs WHERE status = 'done' AND repo = %s AND commit_sha = %s"
            " AND version = %s AND cost_usd > 0 ORDER BY finished_at DESC LIMIT 1",
            (run["repo"], run["commit_sha"], run["version"]),
        ).fetchone() or {"cost": 0.0, "seconds": 0.0}
        rows = conn.execute("SELECT evidence FROM findings WHERE run_id = %s", (run_id,))
        cited = [_evidence(r["evidence"]) for r in rows]
    cited += [_evidence(e) for check in run["checks"] for e in check["evidence"]]
    # Read the repository again, so this doesn't rely on what the review itself kept
    head = reader.head(case["repo"], allow_private=case["private"], ref=case["sha"])
    fresh = redact(reader.read_at(head))
    return {
        **result,
        "scores": {c.value: run["scores"][c.value] for c in Category},
        "total": run["score"],
        "evidence": len(cited),
        "valid": sum(is_valid(e, fresh) for e in cited),
        "cost_usd": first["cost"],
        "seconds": first["seconds"],
        "version": run["version"],
    }


def retrieval(settings: Settings, reader: GitHubReader, job: dict, azure: dict) -> list[dict]:
    """Where the right file lands for each question, searching the whole repository."""
    from plumbline.providers.titan import TitanEmbedder
    from plumbline.retrieval.azure import AzureRetriever
    from plumbline.retrieval.postgres import PostgresRetriever

    # `head` refuses private repositories, so none can reach Azure
    snapshot = redact(reader.read_at(reader.head(job["repo"], ref=job["sha"])))
    results = []
    with db.connect(settings.database_url.get_secret_value()) as conn:
        embedder = TitanEmbedder(settings.aws_region)
        if azure:
            retriever = AzureRetriever(azure["endpoint"], azure["key"], embedder)
        else:
            retriever = PostgresRetriever(conn, embedder)
        run_id = db.start(conn, job["repo"])
        try:
            retriever.index(
                run_id, [c for p, text in snapshot.files.items() for c in chunk_file(p, text)]
            )
            for q in job["questions"]:
                missing = [f for f in q["files"] if f not in snapshot.files]
                if missing:
                    raise ValueError(f"not in the files read: {missing}")
                files = retriever.ranked_files(run_id, Query(q["question"], limit=5))
                rank = next((i for i, f in enumerate(files, 1) if f in q["files"]), None)
                results.append({"question": q["question"], "rank": rank, "found": files})
        finally:
            if azure:
                retriever.remove(run_id)
            conn.execute("DELETE FROM runs WHERE id = %s", (run_id,))
    return results


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    job = json.load(sys.stdin)
    settings = Settings()
    token = job.get("token") or settings.github_token.get_secret_value()
    with db.connect(settings.database_url.get_secret_value()) as conn:
        db.migrate(conn)
    failed = False
    with GitHubReader(token) as reader, ThreadPoolExecutor(AT_ONCE) as pool:
        if job["kind"] == "retrieval":
            azure = job.get("azure") or {}
            # Azure's free service holds three indexes, so its cases run one at a time
            run_all = map if azure else pool.map
            for found in run_all(lambda j: retrieval(settings, reader, j, azure), job["cases"]):
                for line in found:
                    print(json.dumps(line), flush=True)
            return

        def one(case: dict) -> dict:
            try:
                return review(settings, reader, case)
            except Exception as error:  # the message could name a private repository
                return {"alias": case["alias"], "group": case["group"],
                        "error": type(error).__name__}  # fmt: skip

        for result in pool.map(one, job["cases"]):
            failed |= "error" in result
            print(json.dumps(result), flush=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
