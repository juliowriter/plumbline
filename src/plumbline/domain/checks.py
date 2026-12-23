"""Deterministic checks for the five categories. Pure: snapshot in, results out."""

import posixpath
import re
from collections.abc import Callable
from urllib.parse import unquote

from plumbline.domain import commands, docs, selection
from plumbline.domain.evidence import absence, first_line, line_evidence
from plumbline.domain.models import Category, CheckResult, Evidence, EvidenceKind, RepoSnapshot
from plumbline.domain.secrets import find_secrets, redact

FENCE = re.compile(r"^\s*(```|~~~)", re.M)
HEADING = re.compile(r"^#{1,4}\s+\S", re.M)
MD_LINK = re.compile(r"\]\(([^)\s#]+)(?:#[^)]*)?\)")
DOC_PATH = re.compile(
    r"`((?:docs?|documentation|wiki|\.github|\.claude/(?:skills|rules)|\.cursor/rules)/[\w./-]*)`"
)
INDEX_STEPS = ((1, 4), (0.75, 3), (0.5, 2), (0.01, 1))
EXTERNAL_MAX = 2  # documents outside the repository can't be read, so credit stays partial
COMMAND_KINDS = {
    "test": re.compile(r"\b(test|pytest|vitest|phpunit)\b", re.I),
    "build or run": re.compile(r"\b(build|run|start|serve|up|install|sync)\b", re.I),
    "deploy": re.compile(r"\bdeploy", re.I),
}
LOCKFILES = {
    "package-lock.json",
    "npm-shrinkwrap.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "bun.lock",
    "bun.lockb",
    "uv.lock",
    "poetry.lock",
    "Pipfile.lock",
    "pdm.lock",
    "composer.lock",
    "go.sum",
    "Cargo.lock",
    "Gemfile.lock",
}
DEPENDENCY_FILES = {
    "package.json",
    "pyproject.toml",
    "requirements.txt",
    "composer.json",
    "go.mod",
    "Cargo.toml",
    "Gemfile",
}
READS_ENV = re.compile(r"process\.env|os\.environ|os\.getenv|\bgetenv\(|\benv\(['\"]|BaseSettings")
SMOKE = re.compile(r"smoke|health", re.I)
ROLLBACK = re.compile(r"roll(ing|s|ed)?[-_ ]?back", re.I)
DECISIONS = re.compile(r"(^|/)decisions?\.md$|(^|/)adrs?/.+\.md$", re.I)
CHANGES = re.compile(r"(^|/)(bugs?|changelog|history|releases)\.md$", re.I)
VAGUE_COMMIT = re.compile(
    r"^(wip|fix(es|ed)?|updates?|changes?|test|misc|stuff|commit|save|\.+|-+)[\s.!]*$", re.I
)


def _basename(path: str) -> str:
    return path.rpartition("/")[2]


def _own_paths(repo: RepoSnapshot) -> list[str]:
    return [p for p in repo.paths if not selection.VENDORED.search(p)]


def _ladder(value: float, steps: tuple[tuple[float, int], ...]) -> int:
    """Score of the first step whose threshold is reached; 0 when none is."""
    return next((score for threshold, score in steps if value >= threshold), 0)


def _exists(repo: RepoSnapshot, path: str) -> Evidence:
    """Evidence that a path exists: a quote if it was read, otherwise just the path."""
    if path in repo.files:
        return first_line(path, repo.files[path])
    return Evidence(EvidenceKind.PATH, path)


# --- Project rules -----------------------------------------------------------


def _rules_files(repo: RepoSnapshot) -> list[str]:
    found = [p for p in repo.paths if selection.RULES_FILE.search(p)]
    return sorted(found, key=lambda p: (p.upper() != "CLAUDE.MD", p.upper() != "AGENTS.MD", p))


def _rules_text(repo: RepoSnapshot) -> tuple[str, str]:
    """The main rules file that was read, as (path, text)."""
    for path in _rules_files(repo):
        if repo.files.get(path, "").strip():
            return path, repo.files[path]
    return "", ""


def rules_file(repo: RepoSnapshot) -> CheckResult:
    path, text = _rules_text(repo)
    if path:
        return CheckResult(
            "rules_file",
            Category.PROJECT_RULES,
            4,
            f"Rules file for AI agents: {path}",
            (first_line(path, text),),
        )
    return CheckResult(
        "rules_file",
        Category.PROJECT_RULES,
        0,
        "No rules file for AI agents",
        (absence("CLAUDE.md", "AGENTS.md", ".cursor/rules/", ".github/copilot-instructions.md"),),
    )


def _command_lines(text: str) -> list[tuple[int, str, str]]:
    """Code in a Markdown file, as (line number, whole line, code on it)."""
    found: list[tuple[int, str, str]] = []
    for number, line, fenced in _markdown_lines(text):
        code = line if fenced else " ".join(re.findall(r"`([^`]+)`", line))
        code = re.sub(r"(^|\s)#.*", "", code)  # shell comments are not commands
        if code.strip():
            found.append((number, line, code))
    return found


def _markdown_lines(text: str) -> list[tuple[int, str, bool]]:
    """Lines as (number, text, inside a code block). Fence lines are left out."""
    lines: list[tuple[int, str, bool]] = []
    fenced = False
    for number, line in enumerate(text.splitlines(), 1):
        if FENCE.match(line):
            fenced = not fenced
        else:
            lines.append((number, line, fenced))
    return lines


def rules_commands(repo: RepoSnapshot) -> CheckResult:
    path, text = _rules_text(repo)
    lines = _command_lines(text)
    cited: dict[str, Evidence] = {}
    for kind, pattern in COMMAND_KINDS.items():
        for number, line, code in lines:
            if pattern.search(code):
                cited[kind] = Evidence(EvidenceKind.FILE, path, number, line.strip()[:240])
                break
    return CheckResult(
        "rules_commands",
        Category.PROJECT_RULES,
        {0: 0, 1: 2, 2: 3, 3: 4}[len(cited)],
        f"Commands given in the rules: {', '.join(cited) or 'none'}",
        tuple(cited.values()) or (absence(path or "rules file"),),
    )


def rules_length(repo: RepoSnapshot) -> CheckResult:
    path, text = _rules_text(repo)
    if not path:
        return CheckResult("rules_length", Category.PROJECT_RULES, None, "No rules file to measure")
    lines = len(text.splitlines())
    score = 4 if lines <= 100 else 3 if lines <= 200 else 2 if lines <= 400 else 1
    return CheckResult(
        "rules_length",
        Category.PROJECT_RULES,
        score,
        f"{path} has {lines} lines; it is read on every task, so about 100 is the goal",
        (first_line(path, text),),
    )


def rules_navigation(repo: RepoSnapshot) -> CheckResult:
    path, text = _rules_text(repo)
    base = posixpath.dirname(path)
    targets = {t for t in DOC_PATH.findall(text) if "*" not in t}
    targets |= {
        posixpath.normpath(posixpath.join(base, unquote(t)))
        for t in MD_LINK.findall(text)
        if "://" not in t and not t.startswith(("mailto:", "/"))
    }
    known = _with_folders(repo)
    good = [t for t in targets if t.rstrip("/") in known]
    if not targets and (other := _other_navigation(repo, path)):
        score, summary, evidence = other
        return CheckResult("rules_navigation", Category.PROJECT_RULES, score, summary, (evidence,))
    if not targets:
        return CheckResult(
            "rules_navigation",
            Category.PROJECT_RULES,
            0,
            "The rules don't point to any project documentation",
            (absence(path or "rules file"),),
        )
    evidence = line_evidence(path, text, re.compile(DOC_PATH.pattern + r"|\]\("))
    return CheckResult(
        "rules_navigation",
        Category.PROJECT_RULES,
        _ladder(len(good) / len(targets), ((1, 4), (0.8, 3), (0.5, 2), (0.01, 1))),
        f"{len(good)} of {len(targets)} documentation paths in the rules exist",
        (evidence,) if evidence else (absence(path),),
    )


def _other_navigation(repo: RepoSnapshot, rules_path: str) -> tuple[int, str, Evidence] | None:
    """Ways to lead an AI to the documentation without listing paths."""
    if not rules_path:
        return None
    tool = docs.search_tool(repo, rules_path)
    if tool and not tool.external:
        return 4, "The rules tell the AI to search the documentation", tool.instruction
    if found := docs.ai_documents(repo, rules_path):
        summary = f"{len(found)} skills or folder rules, which AI tools load when they apply"
        return 4, summary, _exists(repo, found[0])
    link = tool.instruction if tool else docs.external_link(repo, rules_path)
    if link:
        summary = "The rules point to documentation outside the repository (not verified)"
        return EXTERNAL_MAX, summary, link
    return None


def _with_folders(repo: RepoSnapshot) -> set[str]:
    known = set(repo.paths)
    for path in repo.paths:
        while path := posixpath.dirname(path):
            known.add(path)
    return known


# --- Documentation -----------------------------------------------------------


def readme(repo: RepoSnapshot) -> CheckResult:
    path = next((p for p in sorted(repo.paths, key=len) if selection.README.search(p)), "")
    text = repo.files.get(path, "")
    if not text.strip():
        return CheckResult(
            "readme",
            Category.DOCUMENTATION,
            0,
            "No README, or it is empty",
            (absence("README.md", "docs/README.md", ".github/README.md"),),
        )
    parts = {
        "content": True,
        "20 or more lines": sum(bool(x.strip()) for x in text.splitlines()) >= 20,
        "sections": len(HEADING.findall(text)) >= 2,
        "a command example": bool(FENCE.search(text)),
    }
    have = [name for name, ok in parts.items() if ok]
    return CheckResult(
        "readme",
        Category.DOCUMENTATION,
        len(have),
        f"{path} has {', '.join(have)}",
        (first_line(path, text),),
    )


def _external(repo: RepoSnapshot) -> tuple[int, Evidence] | None:
    """Documentation outside the repository: less credit when only the README mentions it."""
    rules_path, _ = _rules_text(repo)
    tool = docs.search_tool(repo, rules_path)
    if tool and tool.external:
        return EXTERNAL_MAX, tool.instruction
    if link := docs.external_link(repo, rules_path):
        return EXTERNAL_MAX, link
    for path in repo.files:
        if selection.README.search(path) and (link := docs.external_link(repo, path)):
            return 1, link
    return None


def docs_folder(repo: RepoSnapshot) -> CheckResult:
    found = [p for p in docs.documents(repo) if not docs.is_index(p)]
    found += docs.ai_documents(repo, _rules_text(repo)[0])
    score = _ladder(len(found), ((10, 4), (5, 3), (2, 2), (1, 1)))
    summary = f"{len(found)} documents in the repository"
    evidence = tuple(_exists(repo, p) for p in found[:2])
    external = _external(repo)
    if external and score < EXTERNAL_MAX:
        score = EXTERNAL_MAX
        summary += ", and others outside it (not verified)"
        evidence = (external[1], *evidence)
    return CheckResult(
        "docs_folder",
        Category.DOCUMENTATION,
        score,
        summary,
        evidence or (absence("docs/", "documentation/", "wiki/", ".claude/skills/"),),
    )


def docs_index(repo: RepoSnapshot) -> CheckResult:
    """Can an AI find the right page without reading everything? The best way counts."""
    rules_path, _ = _rules_text(repo)
    options: list[tuple[int, str, tuple[Evidence, ...]]] = []
    if pages := docs.documents(repo):
        folders = {posixpath.dirname(p) for p in pages}
        folders = {f for f in folders if "/" in f and not f.endswith("project_notes")} or folders
        indexes = [p for p in pages if selection.INDEX.search(p)]
        indexed = {posixpath.dirname(p) for p in indexes} & folders
        options.append(
            (
                _ladder(len(indexed) / len(folders), INDEX_STEPS),
                f"{len(indexed)} of {len(folders)} docs folders have an index",
                tuple(_exists(repo, p) for p in indexes[:2]),
            )
        )
        menu, share = docs.best_menu(repo, rules_path)
        if menu:
            options.append(
                (
                    _ladder(share, INDEX_STEPS),
                    f"{menu} lists {share:.0%} of the documents",
                    (_exists(repo, menu),),
                )
            )
    elif found := docs.ai_documents(repo, rules_path):
        summary = f"{len(found)} skills or folder rules, which AI tools load when they apply"
        options.append((4, summary, tuple(_exists(repo, p) for p in found[:2])))
    tool = docs.search_tool(repo, rules_path)
    if tool and not tool.external:
        summary = "The rules tell the AI to use a documentation search"
        if tool.upkeep:
            evidence = (tool.setup, tool.instruction, tool.upkeep)
            options.append((4, f"{summary}, and its index is kept current", evidence))
        else:
            evidence = (tool.setup, tool.instruction)
            options.append((2, f"{summary}, but nothing says how it stays current", evidence))
    if external := _external(repo):
        summary = "Documentation is kept outside the repository (not verified)"
        options.append((external[0], summary, (external[1],)))
    score, summary, evidence = max(
        options, key=lambda o: o[0], default=(0, "No documentation to find", ())
    )
    return CheckResult(
        "docs_index",
        Category.DOCUMENTATION,
        score,
        summary,
        evidence or (absence("INDEX.md", "README.md", "site menus", "llms.txt", ".mcp.json"),),
    )


def docs_links(repo: RepoSnapshot) -> CheckResult:
    known = _with_folders(repo)
    total = 0
    broken: list[Evidence] = []
    for path, text in repo.files.items():
        if not path.lower().endswith((".md", ".mdx")):
            continue
        for number, line, fenced in _markdown_lines(text):
            if fenced:
                continue
            for target in MD_LINK.findall(re.sub(r"`[^`]*`", "", line)):
                if "://" in target or target.startswith(("mailto:", "/", "<", "{")):
                    continue
                total += 1
                resolved = posixpath.normpath(
                    posixpath.join(posixpath.dirname(path), unquote(target))
                )
                if resolved != "." and resolved.rstrip("/") not in known:
                    broken.append(Evidence(EvidenceKind.FILE, path, number, line.strip()[:240]))
    if not total:
        return CheckResult("docs_links", Category.DOCUMENTATION, None, "No internal links to check")
    return CheckResult(
        "docs_links",
        Category.DOCUMENTATION,
        _ladder(1 - len(broken) / total, ((1, 4), (0.95, 3), (0.8, 2), (0.5, 1))),
        f"{len(broken)} of {total} internal links are broken",
        tuple(broken[:3]),
    )


# --- Tests -------------------------------------------------------------------


def test_runner(repo: RepoSnapshot) -> CheckResult:
    for name, body in commands.npm_scripts(repo).items():
        if name.startswith("test") and not commands.NO_TEST.search(body):
            path = next(
                p
                for p, t in repo.files.items()
                if _basename(p) == "package.json"
                and commands.load_json(t).get("scripts", {})
                and commands.load_json(t)["scripts"].get(name) == body
            )
            found = line_evidence(path, repo.files[path], re.compile(re.escape(f'"{name}"')))
            return CheckResult(
                "test_runner",
                Category.TESTS,
                4,
                f"Test script `{name}`: {body}",
                (found or first_line(path, repo.files[path]),),
            )
    config = re.compile(
        r"\[tool\.pytest|\[pytest\]|\[tool:pytest\]|<phpunit|\"phpunit/phpunit\""
        r"|\"pestphp/pest\"|defineConfig|\btest:"
    )
    for path, text in repo.files.items():
        if selection.MANIFEST.search(path) and (found := line_evidence(path, text, config)):
            return CheckResult(
                "test_runner", Category.TESTS, 4, f"Tests configured in {path}", (found,)
            )
    if any(p.endswith("_test.go") for p in repo.paths) or (
        "Cargo.toml" in repo.paths and any(p.startswith("tests/") for p in repo.paths)
    ):
        manifest = "go.mod" if "go.mod" in repo.paths else "Cargo.toml"
        return CheckResult(
            "test_runner",
            Category.TESTS,
            4,
            "Tests use the language's own runner",
            (_exists(repo, manifest),),
        )
    return CheckResult(
        "test_runner",
        Category.TESTS,
        0,
        "No test runner is configured",
        (absence("package.json scripts", "pyproject.toml", "pytest.ini", "phpunit.xml"),),
    )


def test_files(repo: RepoSnapshot) -> CheckResult:
    source = [p for p in repo.paths if selection.is_source(p)]
    tests = [p for p in source if selection.is_test(p)]
    code = len(source) - len(tests)
    if not source:
        return CheckResult("test_files", Category.TESTS, None, "No source files recognized")
    ratio = len(tests) / code if code else 1
    return CheckResult(
        "test_files",
        Category.TESTS,
        _ladder(ratio, ((0.25, 4), (0.1, 3), (0.03, 2), (0.0001, 1))),
        f"{len(tests)} test files for {code} source files",
        tuple(_exists(repo, p) for p in tests[:2]) or (absence("tests/", "*.test.*", "test_*.py"),),
    )


def _gate_evidence(repo: RepoSnapshot, gate: commands.Gate) -> Evidence:
    text = repo.files[gate.path]
    return line_evidence(gate.path, text, re.compile(re.escape(gate.line_text[:80]))) or first_line(
        gate.path, text
    )


def test_gate(repo: RepoSnapshot) -> CheckResult:
    """4: tests run on every push. 3: they can stop a deploy. 2: only on demand. 0: nothing."""
    ci = commands.ci_gates(repo)
    pushed = [g for g in ci if g.on_push]
    deploy = commands.deploy_gates(repo)
    for gates, score, summary in (
        (pushed, 4, "CI runs the tests on every push"),
        (deploy, 3, "The deploy stops when tests fail, but nothing runs them on push"),
        (ci, 2, "CI can run the tests, but not on push"),
    ):
        if gates:
            return CheckResult(
                "test_gate", Category.TESTS, score, summary, (_gate_evidence(repo, gates[0]),)
            )
    return CheckResult(
        "test_gate",
        Category.TESTS,
        0,
        "Nothing stops a change when its tests fail",
        (absence(".github/workflows/", "deploy scripts", "package.json deploy scripts"),),
    )


# --- Deploy safety -----------------------------------------------------------


def _deploy_files(repo: RepoSnapshot) -> dict[str, str]:
    return {
        p: t
        for p, t in repo.files.items()
        if selection.DEPLOY_SCRIPT.search(p)
        or (selection.WORKFLOW.search(p) and re.search(r"deploy", t, re.I))
    }


def deploy_automation(repo: RepoSnapshot) -> CheckResult:
    files = _deploy_files(repo)
    if files:
        path, text = next(iter(files.items()))
        return CheckResult(
            "deploy_automation",
            Category.DEPLOY_SAFETY,
            4,
            f"Deploys are scripted: {path}",
            (first_line(path, text),),
        )
    return CheckResult(
        "deploy_automation",
        Category.DEPLOY_SAFETY,
        0,
        "No deploy script found",
        (absence("*deploy*.sh", ".github/workflows/"),),
    )


def _deploy_feature(
    repo: RepoSnapshot, check_id: str, pattern: re.Pattern[str], yes: str, no: str
) -> CheckResult:
    files = _deploy_files(repo)
    code_line = re.compile(r"^\s*(?!\s*(#|//)).*(" + pattern.pattern + ")", re.I)
    for path, text in files.items():
        if found := line_evidence(path, text, code_line):
            return CheckResult(check_id, Category.DEPLOY_SAFETY, 4, yes, (found,))
    return CheckResult(
        check_id, Category.DEPLOY_SAFETY, 0, no, (absence(*(files or ("deploy scripts",))),)
    )


def deploy_smoke(repo: RepoSnapshot) -> CheckResult:
    return _deploy_feature(
        repo,
        "deploy_smoke",
        SMOKE,
        "The deploy checks that the app is healthy",
        "The deploy doesn't check that the app works",
    )


def deploy_rollback(repo: RepoSnapshot) -> CheckResult:
    return _deploy_feature(
        repo, "deploy_rollback", ROLLBACK, "The deploy can roll back", "The deploy has no way back"
    )


def env_example(repo: RepoSnapshot) -> CheckResult:
    path = next((p for p in repo.paths if selection.ENV_EXAMPLE.search(p)), "")
    if path:
        return CheckResult(
            "env_example",
            Category.DEPLOY_SAFETY,
            4,
            f"Settings are documented in {path}",
            (_exists(repo, path),),
        )
    for source, text in repo.files.items():
        if selection.is_source(source) and (found := line_evidence(source, text, READS_ENV)):
            return CheckResult(
                "env_example",
                Category.DEPLOY_SAFETY,
                0,
                "The code reads environment settings; no example file lists them",
                (found, absence(".env.example")),
            )
    return CheckResult("env_example", Category.DEPLOY_SAFETY, None, "No environment settings seen")


def no_secrets(repo: RepoSnapshot) -> CheckResult:
    found = find_secrets(repo)
    if found:
        kinds = ", ".join(sorted({kind for kind, _ in found}))
        return CheckResult(
            "no_secrets",
            Category.DEPLOY_SAFETY,
            0,
            f"Possible committed secrets ({len(found)}): {kinds}",
            tuple(e for _, e in found[:5]),
        )
    return CheckResult(
        "no_secrets",
        Category.DEPLOY_SAFETY,
        4,
        f"No secrets seen in the {len(repo.files)} files read",
        (absence(f"{len(repo.files)} files read"),),
    )


# --- Change history ----------------------------------------------------------


def _entries(text: str) -> int:
    """Log entries, whether they are written as sections, bullets or table rows."""
    sections = len(re.findall(r"^#{2,4}\s", text, re.M))
    bullets = len(re.findall(r"^[-*]\s", text, re.M))
    rows = len(re.findall(r"^\|(?![\s:|-]+$)", text, re.M)) - len(
        re.findall(r"^\|[\s:|-]+$", text, re.M)
    )
    return max(1, sections, bullets, rows)


def _log_check(
    repo: RepoSnapshot, check_id: str, pattern: re.Pattern[str], label: str, looked: tuple[str, ...]
) -> CheckResult:
    paths = [p for p in _own_paths(repo) if pattern.search(p)]
    if not paths:
        return CheckResult(check_id, Category.CHANGE_HISTORY, 0, f"No {label}", (absence(*looked),))
    entries = sum(_entries(repo.files.get(p, "")) for p in paths)
    return CheckResult(
        check_id,
        Category.CHANGE_HISTORY,
        _ladder(entries, ((5, 4), (3, 3), (1, 2))),
        f"{label.capitalize()} with about {entries} entries: {paths[0]}",
        (_exists(repo, paths[0]),),
    )


def decision_log(repo: RepoSnapshot) -> CheckResult:
    return _log_check(repo, "decision_log", DECISIONS, "decision log", ("decisions.md", "adr/"))


def change_log(repo: RepoSnapshot) -> CheckResult:
    return _log_check(repo, "change_log", CHANGES, "bug or change log", ("bugs.md", "CHANGELOG.md"))


def lockfile(repo: RepoSnapshot) -> CheckResult:
    own = _own_paths(repo)
    manifests = [p for p in own if _basename(p) in DEPENDENCY_FILES]
    if not manifests:
        return CheckResult("lockfile", Category.CHANGE_HISTORY, None, "No dependency file found")
    locks = [p for p in own if _basename(p) in LOCKFILES]
    if locks:
        return CheckResult(
            "lockfile",
            Category.CHANGE_HISTORY,
            4,
            f"Dependencies are locked: {locks[0]}",
            (_exists(repo, locks[0]),),
        )
    return CheckResult(
        "lockfile",
        Category.CHANGE_HISTORY,
        0,
        f"{manifests[0]} has no lockfile",
        (absence(*sorted(LOCKFILES)[:6]),),
    )


def commit_messages(repo: RepoSnapshot) -> CheckResult:
    subjects = [(c, c.message.strip().split("\n")[0]) for c in repo.commits]
    if not subjects:
        return CheckResult("commit_messages", Category.CHANGE_HISTORY, None, "No commits were read")
    vague = [
        (c, s) for c, s in subjects if len(s) < 10 or len(s.split()) < 2 or VAGUE_COMMIT.match(s)
    ]
    clear = len(subjects) - len(vague)
    sample = vague[:3] or subjects[:1]
    return CheckResult(
        "commit_messages",
        Category.CHANGE_HISTORY,
        _ladder(clear / len(subjects), ((0.95, 4), (0.8, 3), (0.6, 2), (0.3, 1))),
        f"{clear} of the last {len(subjects)} commit messages say what changed",
        tuple(Evidence(EvidenceKind.COMMIT, c.sha, None, s[:240]) for c, s in sample if s),
    )


CHECKS: tuple[Callable[[RepoSnapshot], CheckResult], ...] = (
    rules_file,
    rules_commands,
    rules_length,
    rules_navigation,
    readme,
    docs_folder,
    docs_index,
    docs_links,
    test_runner,
    test_files,
    test_gate,
    deploy_automation,
    deploy_smoke,
    deploy_rollback,
    env_example,
    no_secrets,
    decision_log,
    change_log,
    lockfile,
    commit_messages,
)


def run_checks(repo: RepoSnapshot) -> list[CheckResult]:
    """Run every check. Only `no_secrets` sees the real text, so no other can quote a secret."""
    safe = redact(repo)
    return [check(repo if check is no_secrets else safe) for check in CHECKS]
