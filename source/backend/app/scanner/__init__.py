"""Scanning: browser lifecycle, SSRF guards, capture, axe execution and evidence.

Scanning itself starts in Phase 2. Nothing here talks to the database.
"""

from app.scanner.browser import BrowserManager

__all__ = ["BrowserManager"]
