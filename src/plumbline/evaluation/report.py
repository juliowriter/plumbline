"""Sends evaluation jobs to where the database is and writes the results.

python -m plumbline.evaluation.report reviews tuning|held_out|all -- <command that runs a job>
python -m plumbline.evaluation.report retrieval pgvector|azure -- <command that runs a job>
python -m plumbline.evaluation.report baseline
python -m plumbline.evaluation.report gate -- <command that runs a job>
"""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from plumbline.config import Settings
from plumbline.evaluation import cases, metrics

RESULTS = Path("evals/results")
QUESTIONS = Path("evals/retrieval.json")
BASELINE = Path("evals/baseline.json")
GATE_REPOS = (
    "santa.tyo.ai", "jrocha-framework", "webimages-converter", "jobapply", "app.closetcellar.com",
)  # fmt: skip
OWN_GOAL = 90  # Plumbline's score for its own repository
ALLOWED_DROP = 0.08  # two of the 25 scores; the model's ratings vary a little between runs


def _run(command: list[str], job: dict) -> list[dict]:
    job["token"] = Settings().github_token.get_secret_value()
    done = subprocess.run(  # noqa: S603 - the command comes from the Makefile
        command, input=json.dumps(job), stdout=subprocess.PIPE, text=True, check=False
    )
    lines = [json.loads(x) for x in done.stdout.splitlines() if x.startswith("{")]
    if not lines:
        sys.exit("The job returned nothing; see the messages above")
    return lines


def reviews(group: str, command: list[str]) -> None:
    hand = cases.read_json(cases.SCORES)
    todo = [c for c in cases.load() if group in ("all", c.group)]
    # Results must not be able to influence the hand scores of any repository
    open_cases = [c for c in cases.load() if not metrics.complete(hand.get(c.alias))]
    if open_cases:
        sys.exit(f"{len(open_cases)} repositories have no hand scores yet. Run: make score")
    results = _run(command, {"kind": "reviews", "cases": [vars(c) for c in todo]})
    summary = metrics.summarize(results, hand)
    record = {
        "date": datetime.now(UTC).date().isoformat(),
        "summary": summary,
        "cases": [{**r, "hand": hand[r["alias"]]} for r in results],
    }
    cases.write_json(RESULTS / f"reviews-{group}.json", record)
    for name, a in {**summary["groups"], **summary["categories"]}.items():
        print(
            f"{name:16} within one point {a['within_one']:.0%}, exact {a['exact']:.0%}, "
            f"average difference {a['average_difference']:+.2f}, constant guess "
            f"{a['best_constant']:.0%} ({a['cells']} scores)"
        )
    print(
        f"Evidence valid {summary['evidence_valid']:.1%} of {summary['evidence']}; "
        f"${summary['average_cost_usd']:.3f} and {summary['median_seconds']:.0f}s per review; "
        f"{summary['failed']} failed"
    )


def retrieval(engine: str, command: list[str]) -> None:
    job = {"kind": "retrieval", "cases": json.loads(QUESTIONS.read_text())}
    if engine == "azure":
        settings = Settings()
        key = settings.azure_search_key.get_secret_value()
        if not (settings.azure_search_endpoint and key):
            sys.exit("Set AZURE_SEARCH_ENDPOINT and AZURE_SEARCH_KEY in .env")
        job["azure"] = {"endpoint": settings.azure_search_endpoint, "key": key}
    results = _run(command, job)
    rates = metrics.hit_rate([r["rank"] for r in results])
    if rates["questions"] != sum(len(c["questions"]) for c in job["cases"]):
        sys.exit("Some questions have no result; nothing was saved")
    record = {"date": datetime.now(UTC).date().isoformat(), "summary": rates, "questions": results}
    cases.write_json(RESULTS / f"retrieval-{engine}.json", record)
    print(json.dumps(rates))
    for r in results:
        if r["rank"] is None or r["rank"] > 3:
            print(f"  rank {r['rank']}: {r['question']}")


def baseline() -> None:
    """Keep the latest tuning results of the public gate repositories as the reference."""
    saved = json.loads((RESULTS / "reviews-tuning.json").read_text())["cases"]
    chosen = [c for c in saved if c["alias"] in GATE_REPOS]
    if len(chosen) != len(GATE_REPOS) or any("error" in c for c in chosen):
        sys.exit("The tuning results don't cover every gate repository")
    hand = {c["alias"]: c["hand"] for c in chosen}
    cases.write_json(BASELINE, {"hand": hand, "summary": metrics.summarize(chosen, hand)})


def gate(command: list[str]) -> None:
    before = json.loads(BASELINE.read_text())
    public = json.loads(cases.PUBLIC.read_text())
    todo = [{**c, "private": False} for c in public if c["alias"] in GATE_REPOS]
    # GitHub sets these. The working repository is private, but its code gets published
    own = {"alias": "plumbline", "repo": os.environ.get("GITHUB_REPOSITORY", ""),
           "sha": os.environ.get("GITHUB_SHA", ""), "group": "own", "private": True}  # fmt: skip
    results = _run(command, {"kind": "reviews", "cases": [*todo, own] if own["repo"] else todo})
    itself = next((r for r in results if r["alias"] == own["alias"]), {})
    results = [r for r in results if r["alias"] != own["alias"]]
    found = {r["alias"] for r in results}
    results += [
        {"alias": c["alias"], "group": c["group"], "error": "no result"}
        for c in todo if c["alias"] not in found
    ]  # fmt: skip
    now = metrics.summarize(results, before["hand"])
    print(json.dumps({"baseline": before["summary"], "now": now}, indent=2))
    problems = metrics.gate(now, before["summary"], ALLOWED_DROP)
    if own["repo"]:
        print(f"Own repository: {itself.get('total')} of 100, {itself.get('scores')}")
        if itself.get("total", 0) < OWN_GOAL:
            problems.append(f"its own repository scores below {OWN_GOAL}")
    if problems:
        sys.exit("The evaluation got worse:\n- " + "\n- ".join(problems))


if __name__ == "__main__":
    if sys.argv[1:] == ["baseline"]:
        sys.exit(baseline())
    split = sys.argv.index("--")
    options, command = sys.argv[1:split], sys.argv[split + 1 :]
    if options[0] == "retrieval":
        retrieval(options[1], command)
    elif options[0] == "gate":
        gate(command)
    else:
        reviews(options[1], command)
