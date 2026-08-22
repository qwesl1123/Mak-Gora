"""Shared terminal-status formatting for Mak'Gora test runners."""

from __future__ import annotations

import os
import sys


_GREEN = "\033[32m"
_RED = "\033[31m"
_RESET = "\033[0m"


def color_enabled() -> bool:
    """Return whether status tokens should use ANSI terminal colors."""
    return (
        sys.stdout.isatty()
        and "NO_COLOR" not in os.environ
        and os.environ.get("TERM") != "dumb"
    )


def pass_text() -> str:
    """Return the PASS token, colored green when terminal output supports it."""
    if not color_enabled():
        return "PASS"
    return f"{_GREEN}PASS{_RESET}"


def fail_text() -> str:
    """Return the FAIL token, colored red when terminal output supports it."""
    if not color_enabled():
        return "FAIL"
    return f"{_RED}FAIL{_RESET}"
