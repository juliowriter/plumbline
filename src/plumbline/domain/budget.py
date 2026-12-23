"""Keeps one review under its cost ceiling. Money is reserved before a call is made."""

import threading


class BudgetExceeded(Exception):
    pass


class Budget:
    def __init__(self, limit_usd: float) -> None:
        self.limit = limit_usd
        self.spent = 0.0
        self._reserved = 0.0
        self._changed = threading.Condition()

    def reserve(self, usd: float) -> None:
        """Wait for calls in progress to settle if needed; refuse when it can't fit."""
        with self._changed:
            while self.spent + self._reserved + usd > self.limit:
                if self._reserved <= 1e-12:
                    raise BudgetExceeded(f"The review would cost more than ${self.limit:.2f}")
                self._changed.wait()
            self._reserved += usd

    def settle(self, reserved: float, actual: float) -> None:
        with self._changed:
            self._reserved = max(0.0, self._reserved - reserved)
            self.spent += actual
            self._changed.notify_all()
