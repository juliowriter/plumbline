"""Records each step of a public review in Langfuse. Private reviews are never traced."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Protocol

from plumbline.config import Settings
from plumbline.domain.secrets import hide_tokens
from plumbline.providers.base import Usage

log = logging.getLogger("plumbline.tracing")


class Trace(Protocol):
    @contextmanager
    def node(self, name: str) -> Iterator[None]: ...

    def generation(self, usage: Usage, system: str, prompt: str, answer: Any) -> None: ...

    def end(self, output: Any) -> None: ...


class NoTrace:
    @contextmanager
    def node(self, name: str) -> Iterator[None]:
        yield

    def generation(self, usage: Usage, system: str, prompt: str, answer: Any) -> None:
        pass

    def end(self, output: Any) -> None:
        pass


def mask(*, data: Any, **_: Any) -> Any:
    """Last line of defence: secrets are already hidden before a prompt is built."""
    if isinstance(data, str):
        return hide_tokens(data)
    if isinstance(data, dict):
        return {k: mask(data=v) for k, v in data.items()}
    if isinstance(data, (list, tuple)):
        return [mask(data=v) for v in data]
    return data


class LangfuseTrace:
    """One review. Tracing problems are logged and never stop a review."""

    def __init__(self, client: Any, name: str, metadata: dict[str, str]) -> None:
        self._client = client
        self._root = self._safely(
            lambda: client.start_observation(name=name, as_type="agent", metadata=metadata)
        )

    @staticmethod
    def _safely(action: Any) -> Any:
        try:
            return action()
        except Exception as error:
            log.warning("tracing failed: %s", type(error).__name__)
            return None

    @contextmanager
    def node(self, name: str) -> Iterator[None]:
        span = self._root and self._safely(lambda: self._root.start_observation(name=name))
        try:
            yield
        except Exception as error:
            kind = type(error).__name__  # the message could hold repository text
            if span:
                self._safely(lambda: span.update(level="ERROR", status_message=kind))
            raise
        finally:
            if span:
                self._safely(span.end)

    def generation(self, usage: Usage, system: str, prompt: str, answer: Any) -> None:
        if not self._root:
            return

        def record() -> None:
            self._root.start_observation(
                name=usage.step,
                as_type="generation",
                model=usage.model,
                input=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
                output=answer.model_dump() if answer is not None else None,
                usage_details={"input": usage.input_tokens, "output": usage.output_tokens},
                cost_details={"total": usage.cost_usd},
            ).end()

        self._safely(record)

    def end(self, output: Any) -> None:
        if self._root:
            self._safely(lambda: self._root.update(output=output))
            self._safely(self._root.end)
            self._safely(self._client.flush)


def make_client(settings: Settings) -> Any:
    """A Langfuse client, or None when no keys are set."""
    public = settings.langfuse_public_key
    secret = settings.langfuse_secret_key.get_secret_value()
    if not (public and secret):
        return None
    from langfuse import Langfuse
    from opentelemetry.sdk.trace import TracerProvider

    return Langfuse(
        public_key=public,
        secret_key=secret,
        base_url=settings.langfuse_base_url,
        mask=mask,
        # Its own provider: with the shared one, the Anthropic library's records of every call,
        # private reviews included, would be sent too
        tracer_provider=TracerProvider(),
    )
