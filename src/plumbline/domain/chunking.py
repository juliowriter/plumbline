"""Splits files into pieces for search, keeping line numbers."""

import re
from dataclasses import dataclass

MAX_CHARS = 2400
OVERLAP_LINES = 3


@dataclass(frozen=True)
class Chunk:
    path: str
    start_line: int
    text: str


def chunk_file(path: str, content: str) -> list[Chunk]:
    """Pieces of up to MAX_CHARS. Markdown is split at headings when possible."""
    lines = [line[:MAX_CHARS] for line in content.splitlines()]
    markdown = path.lower().endswith((".md", ".mdx"))
    chunks: list[Chunk] = []
    start = 0
    size = 0
    for i, line in enumerate(lines):
        heading = markdown and re.match(r"#{1,3}\s", line) and size > MAX_CHARS // 3
        if i > start and (heading or size + len(line) + 1 > MAX_CHARS):
            _add(chunks, path, lines, start, i)
            keep = 0 if heading else OVERLAP_LINES
            start = max(start + 1, i - keep)
            size = sum(len(x) + 1 for x in lines[start:i])
            if size + len(line) + 1 > MAX_CHARS:
                start, size = i, 0
        size += len(line) + 1
    _add(chunks, path, lines, start, len(lines))
    return chunks


def _add(chunks: list[Chunk], path: str, lines: list[str], start: int, end: int) -> None:
    text = "\n".join(lines[start:end])
    if text.strip():
        chunks.append(Chunk(path, start + 1, text))
