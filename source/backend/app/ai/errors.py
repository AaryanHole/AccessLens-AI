"""AI failures, kept free of HTTP so the layer stays provider-only."""

from __future__ import annotations

from typing import Any


class AIError(Exception):
    """Base class for provider failures."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class AIUnavailableError(AIError):
    """The provider cannot be reached, has no key, or is over its budget."""


class AIInvalidOutputError(AIError):
    """The provider replied with something that must never be stored."""


__all__ = ["AIError", "AIInvalidOutputError", "AIUnavailableError"]
