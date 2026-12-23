"""Where Markdown reports are kept. S3 joins in milestone 4 behind the same interface."""

from pathlib import Path
from typing import Protocol
from uuid import UUID


class ReportStore(Protocol):
    def save(self, run_id: UUID, markdown: str) -> str: ...

    def load(self, key: str) -> str: ...


class DiskReports:
    def __init__(self, folder: str) -> None:
        self._folder = Path(folder)

    def save(self, run_id: UUID, markdown: str) -> str:
        self._folder.mkdir(parents=True, exist_ok=True)
        key = f"{run_id}.md"
        (self._folder / key).write_text(markdown, encoding="utf-8")
        return key

    def load(self, key: str) -> str:
        return (self._folder / Path(key).name).read_text(encoding="utf-8")
