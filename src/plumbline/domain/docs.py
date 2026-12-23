"""Where a project keeps its documentation, and how an AI finds the right page.

The format doesn't matter: indexes, a site menu, AI skills or a search tool can all do the job.
"""

import posixpath
import re
from dataclasses import dataclass

from plumbline.domain import selection
from plumbline.domain.evidence import first_line, line_evidence
from plumbline.domain.models import Evidence, EvidenceKind, RepoSnapshot

DOC_WORD = re.compile(
    r"\b(docs?|documentation|wiki|knowledge|guides?|specs?|runbooks?|handbook)\b", re.I
)
URL = re.compile(r"https?://[^\s)>\]\"'`]+")
HOSTED = re.compile(
    r"https?://([\w-]+\.)*(notion\.(so|site)|atlassian\.net/wiki|docs\.google\.com/document"
    r"|sharepoint\.com|coda\.io|slab\.com|nuclino\.com|getguru\.com)",
    re.I,
)
HOSTED_TOOL = re.compile(r"notion|confluence|atlassian|sharepoint|google-?docs|coda", re.I)

NAMED_PATH = re.compile(r"`([\w.@/()\[\]-]+)`|\]\(([^)\s#]+)")
NOT_DOCUMENT = re.compile(
    r"(^|/)(licen[cs]e|copying|notice|third[-_]party[-_]notices|security|code_of_conduct"
    r"|(pull_request|issue)_template)[^/]*$|(^|/)\.github/",
    re.I,
)
SAMPLE = re.compile(r"(^|/)(tests?|__tests__|specs?|fixtures|examples?|templates?|stubs)/", re.I)
THIRD_PARTY = re.compile(
    r"(^|/)(plugins|themes|libs?|third[-_]?party|packages/vendor)/|^(public|static|assets)/", re.I
)

# Text that a framework writes into rules files, and lines that only import another file
GENERATED = re.compile(
    r"<!-- BEGIN:([\w-]+) -->.*?(<!-- END:\1 -->|\Z)"
    r"|<laravel-boost-guidelines>.*?(</laravel-boost-guidelines>|\Z)|^@\S+\s*$",
    re.S | re.M,
)

# Search tools. General ones that search the web or a vendor's manual are not project docs.
SERVER = re.compile(r'"([\w.@/ -]+)"\s*:\s*\{')
NOT_A_SERVER = {"mcpServers", "servers", "env", "headers", "inputs", "hooks", "permissions"}
DOC_SERVER = re.compile(r"(^|[-_ ])(rag|docs?|documentation|knowledge|kb|wiki)($|[-_ ])", re.I)
GENERAL_SERVER = re.compile(
    r"context7|deepwiki|aws|microsoft|google|cloudflare|stripe|openai|anthropic|claude|web", re.I
)
_THING = r"(docs?|documentation|knowledge(-?base)?|kb|wiki)"
SEARCH_COMMAND = re.compile(
    rf"\b(search|query|ask|find)[-_:]{_THING}\b|\b{_THING}[-_:](search|query|ask|find)\b", re.I
)
INDEX_COMMAND = re.compile(
    rf"\b(re-?)?(index|ingest|embed|sync)[-_:]{_THING}\b"
    rf"|\b{_THING}[-_:](re-?)?(index|ingest|embed|sync)\b",
    re.I,
)
REINDEX = re.compile(r"\bre-?(index|embed|ingest)", re.I)
SCRIPT = re.compile(r"\.(py|sh|bash|js|mjs|ts|php|rb|go)$")
LOOK_UP = re.compile(r"\b(search|query|look(ing)? up|ask|find|consult|retrieve)\b", re.I)
FOR_CUSTOMERS = re.compile(r"\b(chat ?bot|customers?|visitors?|end[- ]users?|our users)\b", re.I)


@dataclass(frozen=True)
class SearchTool:
    """A search over documents that the rules tell the AI to use."""

    setup: Evidence
    instruction: Evidence
    upkeep: Evidence | None  # how the index stays current
    external: bool


def documents(repo: RepoSnapshot) -> list[str]:
    """Pages that explain this project, wherever they are, with their indexes and menus.

    A docs folder is taken at its word. Any other page has to show that it is about this
    repository: the README or rules link to it, or it names files that exist here. That keeps
    blog posts, help pages and prompts out. Folders where most pages qualify count as a whole.
    """
    known: set[str] = set()
    others: list[str] = []
    for path in repo.paths:
        if selection.VENDORED.search(path):
            continue
        if selection.DOC.search(path):
            known.add(path)
        elif _may_be_document(path):
            others.append(path)
    if others:
        tree = _Tree(repo)
        about = {p for p in others if p in repo.files and tree.is_about_project(p)}
        homes = {posixpath.dirname(p) for p in about} - {""}
        for home in homes:
            read = [p for p in others if p in repo.files and p.startswith(home + "/")]
            if sum(p in about for p in read) * 2 > len(read):
                about |= {p for p in others if p.startswith(home + "/")}
        known |= about
    return [p for p in repo.paths if p in known]


def _may_be_document(path: str) -> bool:
    return bool(
        selection.PROSE.search(path)
        and not NOT_DOCUMENT.search(path)
        and not SAMPLE.search(path)
        and not selection.RULES_FILE.search(path)
        and not selection.AI_DOC.search(path)
        and not selection.README.search(path)
        and not ("/" not in path and selection.CHANGE_LOG.search(path))
    )


class _Tree:
    """Answers whether a page names files of this repository."""

    def __init__(self, repo: RepoSnapshot) -> None:
        self._repo = repo
        self._paths = set(repo.paths)
        for path in repo.paths:
            while path := posixpath.dirname(path):
                self._paths.add(path)
        self._linked: set[str] = set()
        for path, text in repo.files.items():
            if selection.README.search(path) or selection.RULES_FILE.search(path):
                self._linked |= self._named(path, text)

    def _named(self, page: str, text: str) -> set[str]:
        """Existing paths that the page names, from the top or from its own folder."""
        folder = posixpath.dirname(page)
        found: set[str] = set()
        for match in NAMED_PATH.finditer(text):
            name = match.group(1) or match.group(2)
            options = [posixpath.normpath(name.lstrip("/"))]
            if not THIRD_PARTY.search(page):
                options.append(posixpath.normpath(posixpath.join(folder, name)))
            found |= {o for o in options if o in self._paths}
        return found

    def is_about_project(self, page: str) -> bool:
        if page in self._linked:
            return True
        named = {
            n for n in self._named(page, self._repo.files[page])
            if n != page and "/" in n and not selection.PROSE.search(n)
        }  # fmt: skip
        return len(named) >= 2


def pages(repo: RepoSnapshot) -> list[str]:
    """Documents without menus and without indexes of other documents."""
    found = documents(repo)
    folders = [posixpath.dirname(p) for p in found]

    def lists_others(path: str) -> bool:
        folder = posixpath.dirname(path)
        near = sum(f == folder or f.startswith(folder + "/") for f in folders)
        return bool(selection.INDEX.search(path)) and near > 1

    return [p for p in found if not selection.DOC_MENU.search(p) and not lists_others(p)]


def _is_log_entry(text: str) -> bool:
    """One decision per page: the usual shape of a decision record."""
    headings = " ".join(re.findall(r"^#{1,4}\s+(.+)$", text, re.M)).lower()
    return "decision" in headings and bool(re.search(r"context|consequence|alternative", headings))


def _entries(text: str) -> int:
    """Log entries, whether they are written as sections, bullets or table rows."""
    sections = len(re.findall(r"^#{2,5}\s|^[^\s].*\n[-=~]{4,}$", text, re.M))
    bullets = len(re.findall(r"^([-*]|\d+[.)])\s", text, re.M))
    rows = len(re.findall(r"^\|(?![\s:|-]+$)", text, re.M))
    rows -= len(re.findall(r"^\|[\s:|-]+$", text, re.M))
    return max(sections, bullets, rows)


def _section(text: str, heading: re.Pattern[str]) -> tuple[int, int]:
    """(line, entries) of the fullest section whose heading matches."""
    lines = text.splitlines()
    best = (0, 0)
    for i, line in enumerate(lines):
        match = re.match(r"(#{2,4})\s+(.+)", line)  # a page title is not a section
        if not match or not heading.search(match.group(2)):
            continue
        level = len(match.group(1))
        end = next(
            (j for j in range(i + 1, len(lines)) if re.match(rf"#{{1,{level}}}\s", lines[j])),
            len(lines),
        )
        count = _entries("\n".join(lines[i + 1 : end]))
        if count > best[1]:
            best = (i + 1, count)
    return best


def log(
    repo: RepoSnapshot,
    names: re.Pattern[str],
    folders: re.Pattern[str],
    heading: re.Pattern[str],
    records: bool = False,
) -> tuple[int, list[Evidence]]:
    """Entries of a log and where they are: its own file, one page per entry, or a section."""
    known = set(documents(repo))
    total = 0
    evidence: list[Evidence] = []
    for path in repo.paths:
        if selection.VENDORED.search(path) or SAMPLE.search(path):
            continue
        text = repo.files.get(path, "")
        in_folder = folders.search(path) and (path in known or path.count("/") == 1)
        if in_folder and selection.INDEX.search(path):
            continue
        if in_folder or (records and path in known and _is_log_entry(text)):
            count = 1
        elif names.search(path):
            count = max(1, _entries(text)) if text.strip() or path not in repo.files else 0
        elif path in known or selection.README.search(path) or selection.RULES_FILE.search(path):
            line, count = _section(text, heading)
            if count < 2:  # one bullet under such a heading is a remark, not a log
                continue
            total += count
            quote = text.splitlines()[line - 1].strip()[:240]
            evidence.append(Evidence(EvidenceKind.FILE, path, line, quote))
            continue
        else:
            continue
        total += count
        if count:
            read = path in repo.files
            evidence.append(first_line(path, text) if read else Evidence(EvidenceKind.PATH, path))
    return total, evidence


def ai_documents(repo: RepoSnapshot, rules_path: str) -> list[str]:
    """Skills and rules for one folder or subject. AI tools load these when they apply."""
    return [
        p
        for p in repo.paths
        if selection.AI_DOC.search(p)
        and p != rules_path
        and not selection.VENDORED.search(p)
        and GENERATED.sub("", repo.files.get(p, "x")).strip()
        and (not p.endswith("SKILL.md") or "description:" in repo.files.get(p, ""))
    ]


def findable(repo: RepoSnapshot, rules_path: str) -> tuple[int, int, list[str]]:
    """(documents an AI can be led to, all documents, the indexes and lists that do it)."""
    known = documents(repo)
    listed = pages(repo)
    names = [p.rpartition("/")[2] for p in listed]
    skills = ai_documents(repo, rules_path)  # these load by themselves
    indexes = [p for p in known if selection.INDEX.search(p) and p not in listed]
    folders = {posixpath.dirname(p) for p in indexes}
    reached = {p for p in listed if posixpath.dirname(p) in folders}
    guides = list(indexes)

    def names_page(menu: str, page: str, name: str) -> bool:
        clear = names.count(name) == 1 and not selection.INDEX.search(name)
        wanted = name if clear else "/".join(page.split("/")[-2:])
        if not menu.lower().endswith((".md", ".mdx", ".txt")):  # menus leave out extensions
            wanted = wanted.rpartition(".")[0]
        return bool(re.search(rf"(?<![\w-]){re.escape(wanted)}(?![\w-])", repo.files[menu]))

    for menu in repo.files:
        if not (
            selection.DOC_MENU.search(menu)
            or menu == rules_path
            or menu in indexes
            or menu in skills
            or selection.README.search(menu)
        ):
            continue
        everything = selection.DOC_MENU.search(menu) and "autogenerated" in repo.files[menu]
        found = {
            page
            for page, name in zip(listed, names, strict=True)
            if page != menu and (everything or names_page(menu, page, name))
        }
        if found - reached:
            reached |= found
            guides.append(menu)
    return len(reached) + len(skills), len(listed) + len(skills), (guides or skills)


def external_link(repo: RepoSnapshot, path: str) -> Evidence | None:
    """A line in `path` that links to project documents kept somewhere else."""
    own_wiki = f"github.com/{repo.full_name}/wiki".lower()
    for number, line in enumerate(repo.files.get(path, "").splitlines(), 1):
        if own_wiki in line.lower() or (HOSTED.search(line) and DOC_WORD.search(URL.sub("", line))):
            return Evidence(EvidenceKind.FILE, path, number, line.strip()[:240])
    return None


def _servers(text: str) -> list[tuple[str, int]]:
    """Names in an MCP settings file. Not parsed as JSON, because a hidden secret breaks it."""
    return [
        (m.group(1), text.count("\n", 0, m.start()) + 1)
        for m in SERVER.finditer(text)
        if m.group(1) not in NOT_A_SERVER
    ]


def _tools(repo: RepoSnapshot) -> list[tuple[str, Evidence, bool]]:
    """Set-up search tools as (name, evidence, reads documents outside the repository)."""
    found: list[tuple[str, Evidence, bool]] = []
    for path, text in repo.files.items():
        if selection.MCP_CONFIG.search(path):
            for name, _ in _servers(text):
                hosted = bool(HOSTED_TOOL.search(name))
                if hosted or (DOC_SERVER.search(name) and not GENERAL_SERVER.search(name)):
                    line = line_evidence(path, text, re.compile(rf'"{re.escape(name)}"\s*:'))
                    found.append((name, line or first_line(path, text), hosted))
        elif SCRIPT.search(path) and not selection.VENDORED.search(path):
            name = path.rpartition("/")[2]
            if text.strip() and (SEARCH_COMMAND.search(name) or INDEX_COMMAND.search(name)):
                found.append((name, first_line(path, text), False))
    return found


def search_tool(repo: RepoSnapshot, rules_path: str) -> SearchTool | None:
    """A search tool that is set up and that the rules tell the AI to use.

    Search built for the product's own customers doesn't help anyone work on the code, so the
    instruction is what counts, not the presence of a search engine.
    """
    rules = repo.files.get(rules_path, "")
    for name, setup, hosted in _tools(repo):
        for number, line in enumerate(rules.splitlines(), 1):
            named = name.lower() in line.lower() or SEARCH_COMMAND.search(line)
            if (
                named
                and LOOK_UP.search(re.sub(r"`[^`]*`", "", line))
                and not FOR_CUSTOMERS.search(line)
            ):
                instruction = Evidence(EvidenceKind.FILE, rules_path, number, line.strip()[:240])
                return SearchTool(setup, instruction, _upkeep(repo), hosted or not documents(repo))
    return None


def _upkeep(repo: RepoSnapshot) -> Evidence | None:
    """An automatic step or a written instruction that refreshes the index."""
    known = set(documents(repo))
    for path, text in repo.files.items():
        runs = selection.WORKFLOW.search(path) or selection.HOOK.search(path)
        written = selection.RULES_FILE.search(path) or path in known
        if runs or written:
            for number, line in enumerate(text.splitlines(), 1):
                if line.lstrip().startswith("#") and runs:
                    continue
                if FOR_CUSTOMERS.search(line):
                    continue
                if INDEX_COMMAND.search(line) or REINDEX.search(line):
                    return Evidence(EvidenceKind.FILE, path, number, line.strip()[:240])
    return None
