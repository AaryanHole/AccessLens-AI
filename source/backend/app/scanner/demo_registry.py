"""Bundled scan targets and the teaching demo catalogue.

Demo scans never touch the network: the HTML is read from disk and rendered with
``page.set_content`` while every request is aborted. That is what makes them
usable on a public instance where arbitrary URL scanning is switched off.

Each teaching fixture has an accessible variant registered under
``<slug>-accessible``. The variant is a real second document, not a runtime
rewrite, so scanning it produces its own persisted findings and score.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

from app.core.errors import AppError, ErrorCode

FIXTURE_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "demos"
MANIFEST_PATH = FIXTURE_DIR / "manifest.json"

#: Synthetic origin for captured demo pages. ``.invalid`` can never resolve.
DEMO_ORIGIN = "https://demo.accesslens.invalid"

DemoVariant = Literal["broken", "accessible"]
ACCESSIBLE_SUFFIX = "-accessible"


@dataclass(frozen=True, slots=True)
class DemoFixture:
    slug: str
    title: str
    summary: str
    lesson: str
    rule: str
    difficulty: str
    order: int
    file: str
    accessible_file: str | None
    expected_rules: tuple[str, ...]
    accessible_expected_rules: tuple[str, ...]
    include_best_practices: bool
    keyboard_expects_trap: bool
    keyboard_hint: str
    catalogue: bool

    @property
    def accessible_slug(self) -> str | None:
        return f"{self.slug}{ACCESSIBLE_SUFFIX}" if self.accessible_file else None

    @property
    def manual_only(self) -> bool:
        """A fixture axe cannot fail: the lesson is a keyboard or cognitive one."""
        return not self.expected_rules

    def catalog_entry(self) -> dict:
        return {
            "slug": self.slug,
            "title": self.title,
            "summary": self.summary,
            "lesson": self.lesson,
            "rule": self.rule,
            "difficulty": self.difficulty,
            "order": self.order,
            "expected_rules": list(self.expected_rules),
            "accessible_slug": self.accessible_slug,
            "accessible_expected_rules": list(self.accessible_expected_rules),
            "manual_only": self.manual_only,
            "keyboard": {
                "expects_trap": self.keyboard_expects_trap,
                "hint": self.keyboard_hint,
            },
            "scan_options": {"include_best_practices": self.include_best_practices},
        }


@dataclass(frozen=True, slots=True)
class DemoTarget:
    slug: str
    title: str
    html: str
    url: str
    variant: DemoVariant
    fixture: DemoFixture


def _entry_to_fixture(entry: dict) -> DemoFixture:
    keyboard = entry.get("keyboard") or {}
    options = entry.get("scan_options") or {}
    return DemoFixture(
        slug=str(entry["slug"]),
        title=str(entry.get("title") or entry["slug"]),
        summary=str(entry.get("summary") or ""),
        lesson=str(entry.get("lesson") or ""),
        rule=str(entry.get("rule") or ""),
        difficulty=str(entry.get("difficulty") or "starter"),
        order=int(entry.get("order") or 0),
        file=str(entry["file"]),
        accessible_file=(
            str(entry["accessible_file"]) if entry.get("accessible_file") else None
        ),
        expected_rules=tuple(str(item) for item in entry.get("expected_rules") or []),
        accessible_expected_rules=tuple(
            str(item) for item in entry.get("accessible_expected_rules") or []
        ),
        include_best_practices=bool(options.get("include_best_practices", False)),
        keyboard_expects_trap=bool(keyboard.get("expects_trap", False)),
        keyboard_hint=str(keyboard.get("hint") or ""),
        catalogue=bool(entry.get("catalogue", True)),
    )


@lru_cache(maxsize=1)
def _fixtures() -> tuple[DemoFixture, ...]:
    if not MANIFEST_PATH.exists():
        return ()
    payload = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    return tuple(
        _entry_to_fixture(entry)
        for entry in payload.get("fixtures", [])
        if isinstance(entry, dict) and entry.get("slug") and entry.get("file")
    )


def list_demos() -> list[dict]:
    """Catalogue entries, ordered for display, without file paths."""
    fixtures = sorted(
        (fixture for fixture in _fixtures() if fixture.catalogue),
        key=lambda fixture: (fixture.order, fixture.slug),
    )
    return [fixture.catalog_entry() for fixture in fixtures]


def get_fixture(slug: str) -> tuple[DemoFixture, DemoVariant] | None:
    """Resolve a base slug or ``<base>-accessible`` to its fixture and variant."""
    for fixture in _fixtures():
        if fixture.slug == slug:
            return fixture, "broken"
        if fixture.accessible_slug and fixture.accessible_slug == slug:
            return fixture, "accessible"
    return None


def scan_slug_for(fixture: DemoFixture, variant: DemoVariant) -> str:
    if variant == "accessible":
        if not fixture.accessible_slug:
            raise AppError(
                ErrorCode.NOT_FOUND,
                f"The demo {fixture.slug!r} has no accessible variant.",
                status_code=404,
                details={"slug": fixture.slug, "variant": variant},
            )
        return fixture.accessible_slug
    return fixture.slug


def _not_found(slug: str) -> AppError:
    return AppError(
        ErrorCode.NOT_FOUND,
        f"No demo fixture is registered under {slug!r}.",
        status_code=404,
        details={"slug": slug},
    )


def load_demo(slug: str) -> DemoTarget:
    resolved = get_fixture(slug)
    if resolved is None:
        raise _not_found(slug)

    fixture, variant = resolved
    filename = fixture.file if variant == "broken" else fixture.accessible_file
    if not filename:
        raise AppError(
            ErrorCode.NOT_FOUND,
            f"The demo {slug!r} has no accessible variant.",
            status_code=404,
            details={"slug": slug},
        )

    path = FIXTURE_DIR / filename
    if not path.is_file():
        raise AppError(
            ErrorCode.INTERNAL,
            f"The demo fixture {slug!r} is registered but its file is missing.",
            status_code=500,
            details={"slug": slug},
        )

    title = fixture.title if variant == "broken" else f"{fixture.title} (accessible variant)"
    return DemoTarget(
        slug=slug,
        title=title,
        html=path.read_text(encoding="utf-8"),
        url=f"{DEMO_ORIGIN}/{slug}",
        variant=variant,
        fixture=fixture,
    )


__all__ = [
    "ACCESSIBLE_SUFFIX",
    "DEMO_ORIGIN",
    "DemoFixture",
    "DemoTarget",
    "DemoVariant",
    "get_fixture",
    "list_demos",
    "load_demo",
    "scan_slug_for",
]
