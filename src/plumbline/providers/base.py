from dataclasses import dataclass
from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class ModelError(Exception):
    """The model gave no usable answer."""


@dataclass(frozen=True)
class Usage:
    step: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float


class ChatModel(Protocol):
    name: str

    def worst_case_usd(self, system: str, prompt: str) -> float: ...

    def ask(self, step: str, system: str, prompt: str, schema: type[T]) -> tuple[T | None, Usage]:
        """Answer in the shape of `schema`, or None when the answer can't be used."""
        ...


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...
