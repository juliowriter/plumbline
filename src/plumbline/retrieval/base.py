from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from plumbline.domain.chunking import Chunk


@dataclass(frozen=True)
class Query:
    text: str
    paths: str = ""  # regular expression; empty searches everything
    limit: int = 5


class Retriever(Protocol):
    """One review's searchable content plus the shared guides."""

    def index(self, run_id: UUID, chunks: list[Chunk]) -> None: ...

    def search(self, run_id: UUID, queries: list[Query]) -> list[Chunk]: ...

    def guides(self, text: str, limit: int = 2) -> list[Chunk]: ...
