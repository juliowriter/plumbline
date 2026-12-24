"""Hand scoring in the terminal. Shows neutral facts and never a result of the tool."""

import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from plumbline.config import Settings
from plumbline.domain.models import Category
from plumbline.domain.report import NAMES
from plumbline.domain.rubric import CATEGORY_LEVELS
from plumbline.evaluation import cases, metrics
from plumbline.evaluation.cases import Case
from plumbline.github.reader import GitHubReader

HELP = "0-4 to score, Enter to keep the current score, b to go back, n for the next repo, q to stop"

RULES = "names of AI rules files"
ONLY = (
    "Score only what the linked commit shows, as if you had never seen the project or its server."
)
LOOK_FOR = {
    Category.PROJECT_RULES: "A CLAUDE.md, AGENTS.md or similar file. Without one, the score is 0.",
    Category.DOCUMENTATION: "The README, docs folders, and explanations in code comments.",
    Category.TESTS: (
        "Test files, and what runs them. Tests that someone has to remember to run stop nothing. "
        "For a 3, the deploy script or CI must stop when they fail; for a 4, CI must run them "
        "on every push."
    ),
    Category.DEPLOY_SAFETY: "A deploy script or CI deploy in the repo, and what it checks.",
    Category.CHANGE_HISTORY: "The commits, plus any decision, bug or change log.",
}


def facts(reader: GitHubReader, case: Case) -> dict:
    """Counts and places only, straight from the file list. No check runs here."""
    head = reader.head(case.repo, allow_private=case.private, ref=case.sha)
    paths = reader.paths(head)
    lower = [(p, p.lower()) for p in paths]

    def where(*words: str) -> list[str]:
        return [p for p, low in lower if any(w in low for w in words)][:8]

    kinds = Counter(p.rpartition(".")[2] for p in paths if "." in p.rpartition("/")[2])
    return {
        "files": len(paths),
        "kinds": kinds.most_common(6),
        "commits": reader.count_commits(head),
        "last_change": head.date[:10],
        "top": sorted({p.split("/")[0] + ("/" if "/" in p else "") for p in paths})[:40],
        "markdown": sum(low.endswith((".md", ".mdx", ".rst")) for _, low in lower),
        RULES: where("claude.md", "agents.md", "gemini.md", ".cursor", "copilot-instructions"),
        "names with test": where("test", "spec."),
        "names with deploy or workflow": where("deploy", ".github/workflows/"),
    }


def prepare(todo: list[Case]) -> dict:
    known = cases.read_json(cases.FACTS)
    missing = [
        c for c in todo
        if known.get(c.alias, {}).get("sha") != c.sha or RULES not in known[c.alias]
    ]  # fmt: skip
    if missing:
        print(f"Reading the file lists of {len(missing)} repositories...")
        with (
            GitHubReader(Settings().github_token.get_secret_value()) as reader,
            ThreadPoolExecutor(4) as pool,
        ):
            for case, found in zip(
                missing, pool.map(lambda c: facts(reader, c), missing), strict=True
            ):
                known[case.alias] = {"sha": case.sha, **found}
        cases.write_json(cases.FACTS, known)
    return known


def show(case: Case, place: str, f: dict) -> None:
    base = f"https://github.com/{case.repo}"
    print("\n" + "=" * 78)
    print(f"{place}  {case.repo}\n  {ONLY}")
    print(f"  Browse:  {base}/tree/{case.sha}")
    print(f"  History: {base}/commits/{case.sha}")
    kinds = ", ".join(f"{n} {k}" for k, n in f["kinds"])
    print(f"  {f['files']} files ({kinds}); {f['markdown']} are documents")
    print(f"  {f['commits']} commits, the last on {f['last_change']}")
    print(f"  Top level: {' '.join(f['top'])}")
    for label in (RULES, "names with test", "names with deploy or workflow"):
        print(f"  {label.capitalize()}: {', '.join(f[label]) or 'none'}")


def ask(category: Category, current: int | None) -> str:
    print(f"\n{NAMES[category]}\n  Look for: {LOOK_FOR[category]}")
    for level, text in enumerate(CATEGORY_LEVELS[category]):
        print(f"  {level}  {text}")
    while True:
        answer = input(f"Score [{'-' if current is None else current}]: ").strip().lower()
        if answer in ("0", "1", "2", "3", "4", "b", "n", "q") or (
            not answer and current is not None
        ):
            return answer
        print(HELP)


def main() -> None:
    todo = cases.load()
    scores = cases.read_json(cases.SCORES)
    if "--status" in sys.argv:
        done = sum(metrics.complete(scores.get(c.alias)) for c in todo)
        print(f"{done} of {len(todo)} repositories are scored")
        return
    known = prepare(todo)
    if "--facts" in sys.argv:
        print(f"Facts are ready for {len(known)} repositories")
        return
    print(HELP)
    position = next((i for i, c in enumerate(todo) if not metrics.complete(scores.get(c.alias))), 0)
    while position < len(todo):
        case = todo[position]
        mine = scores.setdefault(case.alias, {})
        show(case, f"[{position + 1} of {len(todo)}]", known[case.alias])
        step = 0
        categories = list(Category)
        while step < len(categories):
            category = categories[step]
            answer = ask(category, mine.get(category.value))
            if answer == "q":
                print("Saved. Run it again to go on.")
                return
            if answer == "n":
                break
            if answer == "b":
                if step == 0:
                    position = max(position - 1, 0) - 1
                    break
                step -= 1
                continue
            if answer:
                mine[category.value] = int(answer)
                cases.write_json(cases.SCORES, scores)
            step += 1
        position += 1
    left = [c.repo for c in todo if not metrics.complete(scores.get(c.alias))]
    print(
        "\nAll repositories are scored. Thank you!"
        if not left
        else f"\nStill open: {json.dumps(left)}"
    )


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print("\nSaved. Run it again to go on.")
