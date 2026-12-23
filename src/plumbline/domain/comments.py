"""Documentation written as comments: the note at the top of a source file.

It explains a file well once the file is open. It doesn't say which file to open, so it earns
part of the credit for having documentation, and more only when something leads to the files.
"""

import posixpath
import re
from collections import Counter
from dataclasses import dataclass

from plumbline.domain import selection
from plumbline.domain.models import Evidence, EvidenceKind, RepoSnapshot

MIN_WORDS = 6
MIN_FILES = 3
LOOK_AT_LINES = 60

BLOCK_START = re.compile(r"^\s*(/\*+|\"\"\"|'''|<!--|\{/\*)")
BLOCK_END = re.compile(r"(\*/|\"\"\"|'''|-->)")
LINE_COMMENT = re.compile(r"^\s*(//|#(?!\[|!|include|define|if|pragma|region))\s?")
# Lines that may stand before the note that describes the file
PREAMBLE = re.compile(
    r"^\s*($|#!|<\?php|<(script|template)\b|declare\(|namespace\b|package\b|use\b|import\b|from\b"
    r"|require\b|['\"]use \w+['\"]|(const|let|var)\s.*\brequire\(|[}\]),]|[\w$*{},\s]+,?$"
    r"|.*\bfrom ['\"][^'\"]+['\"];?$)"
)
NOT_PROSE = re.compile(
    r"copyright|licen[cs]e|spdx|all rights reserved|permission is hereby|eslint|prettier|@ts-"
    r"|biome-|noqa|pylint|mypy|phpcs|istanbul|coding[:=]|auto-?generated|do not edit"
    r"|@(param|return|var|author|version|since|package|throws|extends|mixin|property)\b",
    re.I,
)
GENERATOR = re.compile(
    r"(^|/)(typedoc\.(json|js)|jsdoc\.json|\.jsdoc\.json|Doxyfile|phpdoc(\.dist)?\.xml)$"
)


@dataclass(frozen=True)
class Commented:
    """How many of the source files that were read say what they are for."""

    files: tuple[str, ...]
    read: int
    example: Evidence | None

    @property
    def share(self) -> float:
        return len(self.files) / self.read if self.read >= MIN_FILES else 0.0


def _opening(text: str) -> tuple[int, str, str]:
    """(line, first line that says something, whole note) of the comment above the code."""
    lines = text.splitlines()[:LOOK_AT_LINES]
    i = 0
    while i < len(lines):
        start = i
        if BLOCK_START.match(lines[i]):
            rest = BLOCK_START.sub("", lines[i], count=1)
            while i < len(lines) and not BLOCK_END.search(rest):
                i += 1
                rest = lines[i] if i < len(lines) else ""
            i += 1
        elif LINE_COMMENT.match(lines[i]):
            while i < len(lines) and LINE_COMMENT.match(lines[i]):
                i += 1
        elif PREAMBLE.match(lines[i]):
            i += 1
            continue
        else:
            break
        block = lines[start:i]
        if re.search(r"copyright|licen[cs]e|spdx", "\n".join(block), re.I):
            continue
        prose = [
            (start + n + 1, line.strip())
            for n, line in enumerate(block)
            if not NOT_PROSE.search(line) and len(re.findall(r"[^\W\d_]{2,}", line)) >= 2
        ]
        note = " ".join(line for _, line in prose)
        if len(re.findall(r"[^\W\d_]{2,}", note)) >= MIN_WORDS:
            return prose[0][0], prose[0][1], note
    return 0, "", ""


def commented(repo: RepoSnapshot) -> Commented:
    notes: dict[str, tuple[int, str, str]] = {}
    read = 0
    for path, text in repo.files.items():
        if selection.is_source(path) and not selection.is_test(path) and text.strip():
            read += 1
            notes[path] = _opening(text)
    repeated = Counter(note for _, _, note in notes.values())  # frameworks' own stubs
    good = [p for p, (_, _, note) in notes.items() if note and repeated[note] == 1]
    example = None
    if good:
        line, quote, _ = notes[good[0]]
        example = Evidence(EvidenceKind.FILE, good[0], line, quote[:240])
    return Commented(tuple(good), read, example)


def way_in(repo: RepoSnapshot, rules_path: str) -> tuple[float, Evidence] | None:
    """What leads an AI to the commented files, as (share of source files reached, evidence)."""
    for path in repo.paths:
        if GENERATOR.search(path) and not selection.VENDORED.search(path):
            return 1.0, Evidence(EvidenceKind.PATH, path)
    source = [p for p in repo.paths if selection.is_source(p) and not selection.is_test(p)]
    folders = {posixpath.dirname(p) for p in source}
    best: tuple[float, Evidence] | None = None
    for page, text in repo.files.items():
        if page != rules_path and not selection.README.search(page):
            continue
        named: dict[str, Evidence] = {}
        for number, line in enumerate(text.splitlines(), 1):
            for name in re.findall(r"`([\w.@/()\[\]-]+)`", line):
                target = name.strip("/")
                if target in source or any(
                    f == target or f.startswith(target + "/") for f in folders
                ):
                    named.setdefault(
                        target, Evidence(EvidenceKind.FILE, page, number, line.strip()[:240])
                    )
        # A folder that holds everything says nothing about where to look
        useful = {
            t: e for t, e in named.items()
            if t in source or not all(p.startswith(t + "/") for p in source)
        }  # fmt: skip
        if len(useful) < 3:
            continue
        reached = sum(any(p == t or p.startswith(t + "/") for t in useful) for p in source)
        share = reached / len(source)
        if best is None or share > best[0]:
            best = (share, next(iter(useful.values())))
    return best
