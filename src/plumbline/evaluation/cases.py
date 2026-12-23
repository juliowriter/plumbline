"""The golden set. Public repositories are listed in git; private ones only on this machine."""

import json
from dataclasses import dataclass
from pathlib import Path

PUBLIC = Path("evals/golden.json")
LOCAL = Path("evals/local")  # not in git, not copied to other servers
PRIVATE = LOCAL / "golden.json"
SCORES = LOCAL / "scores.json"
FACTS = LOCAL / "facts.json"


@dataclass(frozen=True)
class Case:
    alias: str  # the only name used in results
    repo: str
    sha: str
    group: str  # tuning or held_out
    private: bool = False


def load() -> list[Case]:
    cases = [Case(**c) for c in json.loads(PUBLIC.read_text())]
    if PRIVATE.exists():
        cases += [Case(**c, private=True) for c in json.loads(PRIVATE.read_text())]
    return cases


def read_json(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    part.replace(path)
