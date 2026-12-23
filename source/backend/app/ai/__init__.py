"""Provider-agnostic explanation layer.

Nothing in ``app.ai`` imports FastAPI, repositories or the scanner: services pass a
plain request in and get a plain draft out, which is what keeps the provider
swappable and testable without a database or a browser.
"""
