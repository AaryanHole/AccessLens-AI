"""Demo catalogue payloads (Phase 5: EXPERIENCE)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

DemoVariant = Literal["broken", "accessible"]


class DemoKeyboardRead(BaseModel):
    expects_trap: bool = False
    hint: str = ""


class DemoScanOptionsRead(BaseModel):
    include_best_practices: bool = False


class DemoRead(BaseModel):
    slug: str
    title: str
    summary: str
    lesson: str
    rule: str
    difficulty: str
    order: int
    expected_rules: list[str] = Field(default_factory=list)
    accessible_slug: str | None = None
    accessible_expected_rules: list[str] = Field(default_factory=list)
    manual_only: bool = False
    keyboard: DemoKeyboardRead = Field(default_factory=DemoKeyboardRead)
    scan_options: DemoScanOptionsRead = Field(default_factory=DemoScanOptionsRead)


class DemoCatalogRead(BaseModel):
    items: list[DemoRead]
    total: int
    axe_version: str
    note: str


class DemoScanRequest(BaseModel):
    """Body of ``POST /demos/{slug}/scan``.

    ``variant`` defaults to whatever the slug names, so both the base slug and the
    ``-accessible`` slug can be scanned directly.
    """

    variant: DemoVariant | None = None
    wcag_level: Literal["A", "AA", "AAA"] = "AA"


__all__ = [
    "DemoCatalogRead",
    "DemoKeyboardRead",
    "DemoRead",
    "DemoScanOptionsRead",
    "DemoScanRequest",
    "DemoVariant",
]
