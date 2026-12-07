"""The error a tool raises when it can't do what was asked."""

from __future__ import annotations


class ToolError(Exception):
    """A tool request that can't be served. The message is safe to show or
    speak: the registry hands it back as ``{"ok": false, "error": ...}``."""
