"""Sends evaluation jobs to where the database is and writes the results.

python -m plumbline.evaluation.report reviews tuning|held_out|all -- <command that runs a job>
python -m plumbline.evaluation.report retrieval -- <command that runs a job>
"""

import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from plumbline.config import Settings
from plumbline.evaluation import cases, metrics

RESULTS = Path("evals/results")
QUESTIONS = Path("evals/retrieval.json")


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


def retrieval(command: list[str]) -> None:
    results = _run(command, {"kind": "retrieval", "cases": json.loads(QUESTIONS.read_text())})
    rates = metrics.hit_rate([r["rank"] for r in results])
    cases.write_json(RESULTS / "retrieval-pgvector.json", {"summary": rates, "questions": results})
    print(json.dumps(rates))
    for r in results:
        if r["rank"] is None or r["rank"] > 3:
            print(f"  rank {r['rank']}: {r['question']}")


if __name__ == "__main__":
    split = sys.argv.index("--")
    options, command = sys.argv[1:split], sys.argv[split + 1 :]
    if options[0] == "retrieval":
        retrieval(command)
    else:
        reviews(options[1], command)
