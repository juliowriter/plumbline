"""Claude through the Anthropic API, with structured output."""

import anthropic
from pydantic import ValidationError

from plumbline.providers.base import ModelError, T, Usage

# USD per million tokens: input, output
PRICES = {
    "claude-sonnet-5-6": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}
MAX_TOKENS = 8000  # includes thinking, which can't be turned off
CHARS_PER_TOKEN = 2.5  # low on purpose, so estimates come out high


class ClaudeModel:
    def __init__(self, api_key: str, model: str, effort: str = "medium") -> None:
        if model not in PRICES:
            raise ValueError(f"no price is set for {model}")
        self.name = model
        self._effort = effort
        self._client = anthropic.Anthropic(api_key=api_key, timeout=180)

    def _cost(self, input_tokens: float, output_tokens: float) -> float:
        price_in, price_out = PRICES[self.name]
        return (input_tokens * price_in + output_tokens * price_out) / 1_000_000

    def worst_case_usd(self, system: str, prompt: str) -> float:
        return self._cost((len(system) + len(prompt)) / CHARS_PER_TOKEN + 1500, MAX_TOKENS)

    def ask(self, step: str, system: str, prompt: str, schema: type[T]) -> tuple[T | None, Usage]:
        try:
            with self._client.beta.messages.stream(
                model=self.name,
                max_tokens=MAX_TOKENS,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_config={
                    "effort": self._effort,
                    "format": {
                        "type": "json_schema",
                        "schema": anthropic.transform_schema(schema),
                    },
                },
                **self._fallback(),
            ) as stream:
                message = stream.get_final_message()
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as error:
            raise ModelError("The model provider refused the credentials") from error
        except anthropic.APIStatusError as error:
            raise ModelError(f"The model provider answered {error.status_code}") from error
        except anthropic.APIConnectionError as error:
            raise ModelError("The model provider could not be reached") from error

        u = message.usage
        read = u.input_tokens + (u.cache_creation_input_tokens or 0)
        read += u.cache_read_input_tokens or 0
        usage = Usage(step, message.model, read, u.output_tokens, self._cost(read, u.output_tokens))
        if message.stop_reason != "end_turn":
            return None, usage
        text = next((b.text for b in reversed(message.content) if b.type == "text"), "")
        try:
            return schema.model_validate_json(text), usage
        except ValidationError:
            return None, usage

    def _fallback(self) -> dict:
        """Reviewed code can touch security topics. A declined Sonnet request is retried."""
        if not self.name.startswith("claude-sonnet"):
            return {}
        return {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
