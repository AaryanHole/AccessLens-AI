"""Declarative base, typed column mapping and id/time helpers."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Text
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Single metadata root. ``str`` columns map to SQLite ``TEXT`` as in the DDL."""

    type_annotation_map = {str: Text}


def new_id() -> str:
    """URL-safe, collision-resistant primary key (32 hex chars)."""
    return uuid.uuid4().hex


def utc_now() -> str:
    """ISO-8601 UTC timestamp with a ``Z`` suffix, second precision."""
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


__all__ = ["Base", "new_id", "utc_now"]
