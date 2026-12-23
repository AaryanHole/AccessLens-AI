"""Canonical repair deduplication and conflict detection."""

from __future__ import annotations

import hashlib
import re
from typing import Iterable

from app.ai.base import RepairDraft
from app.models import Repair
from app.scanner.node_context import parse_element, visible_text

_ATTR_RE = re.compile(r'([a-zA-Z_:][a-zA-Z0-9_.:-]*)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')')


def canonical_patch_signature(
    patch_kind: str,
    code_after: str,
    target_selector: str | None = None,
) -> str:
    """Return a normalized SHA-256 signature for a patch so functionally identical patches deduplicate.

    When ``target_selector`` is supplied, it is included in the signature so
    identical replacement markup targeting different DOM elements does not collide.
    """
    normalized_code = " ".join((code_after or "").split())
    normalized_selector = " ".join((target_selector or "").split())
    elem = parse_element(normalized_code) if patch_kind != "css" else None
    if elem is not None:
        attrs = sorted((k.lower(), v or "") for k, v in elem.attributes)
        text = " ".join((visible_text(normalized_code) or "").split())
        canonical = f"{patch_kind}|{normalized_selector}|{elem.tag.lower()}|{attrs}|{text}"
    else:
        canonical = f"{patch_kind}|{normalized_selector}|{normalized_code}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _modified_attributes(code_before: str | None, code_after: str) -> dict[str, str]:
    before_el = parse_element(code_before or "")
    after_el = parse_element(code_after or "")
    if before_el is None or after_el is None:
        return {}
    b_map = {k.lower(): (v or "") for k, v in before_el.attributes}
    a_map = {k.lower(): (v or "") for k, v in after_el.attributes}
    changed: dict[str, str] = {}
    for k in set(b_map) | set(a_map):
        if b_map.get(k) != a_map.get(k):
            changed[k] = a_map.get(k, "<removed>")
    return changed


def detect_conflicting_patches(
    existing_repairs: Iterable[Repair],
    new_draft: RepairDraft,
) -> list[str]:
    """Detect conflicts between a new draft and existing stored repairs for the same issue."""
    new_sig = canonical_patch_signature(new_draft.patch_kind, new_draft.code_after)
    new_attrs = _modified_attributes(new_draft.code_before, new_draft.code_after)
    conflicts: list[str] = []

    for existing in existing_repairs:
        if existing.status == "rejected":
            continue
        existing_sig = canonical_patch_signature(existing.patch_kind, existing.code_after)
        if existing_sig == new_sig:
            continue
        existing_attrs = _modified_attributes(existing.code_before, existing.code_after)
        overlapping = sorted(
            k for k in (set(new_attrs) & set(existing_attrs))
            if new_attrs[k] != existing_attrs[k]
        )
        if overlapping:
            conflicts.append(
                f"Conflicts with stored repair {existing.id[:8]} on attribute(s): {', '.join(overlapping)}."
            )
    return conflicts


__all__ = ["canonical_patch_signature", "detect_conflicting_patches"]
