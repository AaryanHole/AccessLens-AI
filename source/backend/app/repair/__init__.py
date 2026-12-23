"""Repair intelligence: read-only context, deterministic strategies, and verification hooks.

This package is added in Phase 3. It is read-only with respect to the page and the
captured document: it never mutates either. It does not change the public
RepairRequest or RepairDraft contracts that existing providers already consume.
"""

from __future__ import annotations

__all__ = ["element_context", "enriched_context"]
