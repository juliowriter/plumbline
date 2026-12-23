import json
from dataclasses import asdict
from typing import Annotated

import typer

from plumbline.config import Settings
from plumbline.domain.checks import run_checks
from plumbline.domain.models import Category, CheckResult, Evidence, EvidenceKind, RepoSnapshot
from plumbline.domain.scoring import cap
from plumbline.github.reader import GitHubReader, RepoError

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
