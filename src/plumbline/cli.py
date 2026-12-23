import json
from dataclasses import asdict
from typing import Annotated

import typer

from plumbline.config import Settings
from plumbline.domain.checks import run_checks
from plumbline.domain.models import Category, CheckResult, Evidence, EvidenceKind, RepoSnapshot
from plumbline.domain.scoring import cap
from plumbline.github.reader import GitHubReader, RepoError
from plumbline.providers.base import ModelError

app = typer.Typer(no_args_is_help=True, add_completion=False)


@app.callback()
def main() -> None:
    """Scores how ready a repository is for AI-assisted development."""


def _describe(e: Evidence) -> str:
    if e.kind is EvidenceKind.ABSENCE:
        return f"looked in: {', '.join(e.searched)}"
    if e.kind is EvidenceKind.PATH:
        return f"{e.path} (exists; not read)"
    if e.kind is EvidenceKind.REDACTED:
        return f"{e.path}:{e.line} (value hidden)"
    where = e.path[:10] if e.kind is EvidenceKind.COMMIT else f"{e.path}:{e.line}"
    return f"{where}  {e.quote[:100]}"


def _print(repo: RepoSnapshot, results: list[CheckResult]) -> None:
    typer.echo(f"{repo.full_name} at {repo.commit_sha[:10]}")
    typer.echo(f"Read {len(repo.files)} of {len(repo.paths)} files; {len(repo.unread)} skipped")
    if repo.tree_truncated:
        typer.echo("Warning: GitHub cut the file list short, so some results may be wrong")
    for category in Category:
        typer.echo(
            f"\n{category.replace('_', ' ').capitalize()} (can reach {cap(category, results)})"
        )
        for r in results:
            if r.category is category:
                typer.echo(f"  [{'-' if r.score is None else r.score}] {r.summary}")
                for e in r.evidence:
                    typer.echo(f"        {_describe(e)}")
    typer.echo("\nThese are the fact checks only. A full score also needs the quality review.")


@app.command()
def check(
    repo: Annotated[str, typer.Argument(help="owner/name or a GitHub URL")],
    allow_private: Annotated[bool, typer.Option(help="Allow a private repository")] = False,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON")] = False,
) -> None:
    """Run the deterministic checks on a repository."""
    token = Settings().github_token.get_secret_value()
    try:
        with GitHubReader(token) as reader:
            snapshot = reader.read(repo, allow_private=allow_private)
    except RepoError as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(2) from error
    results = run_checks(snapshot)
    if as_json:
        typer.echo(json.dumps([asdict(r) for r in results], indent=2))
    else:
        _print(snapshot, results)


@app.command()
def review(
    repo: Annotated[str, typer.Argument(help="owner/name or a GitHub URL")],
    allow_private: Annotated[bool, typer.Option(help="Allow a private repository")] = False,
) -> None:
    """Run a full review and print the report. Needs the database, Claude and Bedrock."""
    from plumbline.service import make_reviewer
    from plumbline.store import db
    from plumbline.store.reports import DiskReports

    settings = Settings()
    with (
        db.connect(settings.database_url.get_secret_value()) as conn,
        GitHubReader(settings.github_token.get_secret_value()) as reader,
    ):
        db.migrate(conn)
        try:
            reviewer = make_reviewer(settings, conn, reader)
        except ModelError as error:
            typer.echo(f"Error: {error}", err=True)
            raise typer.Exit(2) from error
        run_id = db.start(conn, repo)
        reviewer.run(run_id, repo, allow_private=allow_private)
        run = conn.execute(
            "SELECT status, error, report, cost_usd, finished_at - started_at AS took "
            "FROM runs WHERE id = %s",
            (run_id,),
        ).fetchone()
    if run["status"] != "done":
        typer.echo(f"Error: {run['error']} (${run['cost_usd']:.4f})", err=True)
        raise typer.Exit(1)
    typer.echo(DiskReports(settings.reports_dir).load(run["report"]))
    typer.echo(
        f"Run {run_id}: ${run['cost_usd']:.4f}, {run['took'].total_seconds():.0f}s", err=True
    )
