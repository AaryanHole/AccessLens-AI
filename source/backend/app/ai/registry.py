"""Resolve the configured provider. The only place provider names are mapped."""

from __future__ import annotations

from app.ai.base import AIProvider
from app.ai.errors import AIUnavailableError
from app.ai.providers.gemini import GeminiProvider
from app.ai.providers.null_provider import NullProvider
from app.core.config import Settings

PROVIDER_NAMES = ("null", "gemini")


def available_providers(settings: Settings) -> list[str]:
    """Providers this build can actually construct right now."""
    names = ["null"]
    if settings.gemini_key:
        names.append("gemini")
    return names


def resolve_provider(settings: Settings, requested: str | None = None) -> AIProvider:
    """Build a provider or raise ``AIUnavailableError`` with a usable message.

    An explicit ``gemini`` request without a key fails instead of silently
    degrading, so a misconfiguration is visible; the client may then ask for the
    offline provider, which always works.
    """
    name = (requested or settings.ai_provider or "null").strip().lower()

    if name == "null":
        return NullProvider()

    if name == "gemini":
        if not settings.gemini_key:
            raise AIUnavailableError(
                "Gemini is selected but no API key is configured. "
                "The offline provider can explain this issue instead.",
                details={"setting": "ACCESSLENS_GEMINI_API_KEY"},
            )
        return GeminiProvider(
            api_key=settings.gemini_key,
            model=settings.gemini_model,
            timeout_s=settings.ai_timeout_s,
        )

    raise AIUnavailableError(
        f"{name!r} is not an available AI provider.",
        details={"providers": available_providers(settings)},
    )


__all__ = ["PROVIDER_NAMES", "available_providers", "resolve_provider"]
