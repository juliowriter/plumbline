"""Finds commands that run tests, following npm scripts and Makefile targets."""

import json
import re
from dataclasses import dataclass

import yaml

from plumbline.domain.models import RepoSnapshot
from plumbline.domain.selection import DEPLOY_SCRIPT

TEST_COMMAND = re.compile(
    r"\b(pytest|vitest|jest|phpunit|rspec|unittest|tox|nox)\b"
    r"|\b(artisan|composer|go|cargo|dotnet|bun|deno|turbo|turbo run) test\b"
    r"|\b(mvnw?|gradlew?)\b.*\b(test|verify|check)\b|\bnode --test\b|\bplaywright test\b"
)
NO_TEST = re.compile(r"no test specified", re.I)
NPM_RUN = re.compile(r"\b(?:npm|pnpm|yarn|bun)(?: run)?(?: (?:--?[\w=-]+))* ([\w:.-]+)")
MAKE_RUN = re.compile(r"\bmake ([\w.-]+)")
NOT_A_RUN = re.compile(r"^\s*(echo|printf|#)|\b(install|add|sync)\b")
SEPARATOR = re.compile(r"&&|;|\|\|")
IGNORED_FAILURE = re.compile(r"\|\|\s*(true|:|echo)\b|\|\|\s*:")
STOPS_ON_ERROR = re.compile(r"^\s*set\s+-\w*e|^#!.*\bbash\s+-\w*e", re.M)
PUSH_TRIGGERS = {"push", "pull_request", "pull_request_target", "merge_group"}


@dataclass(frozen=True)
class Gate:
    path: str
    line_text: str
    on_push: bool


def load_json(text: str) -> dict:
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def npm_scripts(repo: RepoSnapshot) -> dict[str, str]:
    """Scripts from every package.json read; the root one wins on a name clash."""
    merged: dict[str, str] = {}
    paths = [p for p in repo.files if p.rpartition("/")[2] == "package.json"]
    for path in sorted(paths, key=lambda p: (-p.count("/"), p)):
        scripts = load_json(repo.files[path]).get("scripts")
        if isinstance(scripts, dict):
            merged.update({k: v for k, v in scripts.items() if isinstance(v, str)})
    return merged


def make_targets(repo: RepoSnapshot) -> dict[str, str]:
    targets: dict[str, str] = {}
    current: list[str] = []
    for line in repo.files.get("Makefile", "").splitlines():
        header = re.match(r"^([\w. -]+):(?!=)(.*)$", line)
        if header:
            current = header.group(1).split()
            needs = " ".join(f"make {n}" for n in header.group(2).split("#")[0].split())
            targets.update({name: needs for name in current})
        elif line.startswith("\t"):
            for name in current:
                targets[name] += "\n" + line.strip()
    return targets


class CommandResolver:
    def __init__(self, repo: RepoSnapshot) -> None:
        self._npm = npm_scripts(repo)
        self._make = make_targets(repo)

    def runs_tests(self, command: str, _seen: frozenset[str] = frozenset()) -> bool:
        """True when a command runs tests and lets a failure through."""
        if IGNORED_FAILURE.search(command) or NO_TEST.search(command):
            return False
        return any(self._segment_runs_tests(part, _seen) for part in SEPARATOR.split(command))

    def _segment_runs_tests(self, command: str, _seen: frozenset[str]) -> bool:
        if NOT_A_RUN.search(command):
            return False
        if TEST_COMMAND.search(command):
            return True
        for kind, pattern, table in (
            ("npm", NPM_RUN, self._npm),
            ("make", MAKE_RUN, self._make),
        ):
            for name in pattern.findall(command):
                key = f"{kind}:{name}"
                if key in _seen or name not in table:
                    continue
                body = table[name]
                if any(self.runs_tests(part, _seen | {key}) for part in body.splitlines()):
                    return True
        return False


def _triggers(workflow: dict) -> set[str]:
    on = workflow.get("on", workflow.get(True))  # YAML 1.1 reads a bare `on` as True
    if isinstance(on, str):
        return {on}
    if isinstance(on, (list, dict)):
        return {str(item) for item in on}
    return set()


def _workflow_steps(workflow: dict) -> list[str]:
    commands: list[str] = []
    jobs = workflow.get("jobs")
    for job in jobs.values() if isinstance(jobs, dict) else ():
        if not isinstance(job, dict) or job.get("continue-on-error") is True:
            continue
        for step in job.get("steps") or ():
            if isinstance(step, dict) and step.get("continue-on-error") is not True:
                commands += str(step.get("run") or "").splitlines()
    return commands


def ci_gates(repo: RepoSnapshot) -> list[Gate]:
    resolver = CommandResolver(repo)
    gates: list[Gate] = []
    for path, text in repo.files.items():
        if not path.startswith(".github/workflows/"):
            continue
        try:
            workflow = yaml.safe_load(text)
        except yaml.YAMLError:
            continue
        if not isinstance(workflow, dict):
            continue
        on_push = bool(_triggers(workflow) & PUSH_TRIGGERS)
        for command in _workflow_steps(workflow):
            if resolver.runs_tests(command):
                gates.append(Gate(path, command.strip(), on_push))
                break
    return gates


def deploy_gates(repo: RepoSnapshot) -> list[Gate]:
    """Deploy commands that stop when the tests fail."""
    resolver = CommandResolver(repo)
    gates: list[Gate] = []
    for path, text in repo.files.items():
        if not DEPLOY_SCRIPT.search(path) or not path.endswith((".sh", ".bash", "deploy")):
            continue
        strict = bool(STOPS_ON_ERROR.search(text))
        for line in text.splitlines():
            code = line.strip()
            if code.startswith("#") or not resolver.runs_tests(code):
                continue
            if strict or "&&" in code or re.search(r"\|\|\s*(exit|\{|die|fail)", code):
                gates.append(Gate(path, code, on_push=False))
                break
    for name, body in npm_scripts(repo).items():
        if "deploy" in name and "&&" in body and resolver.runs_tests(body.rpartition("&&")[0]):
            gates.append(Gate("package.json", body, on_push=False))
    return gates
