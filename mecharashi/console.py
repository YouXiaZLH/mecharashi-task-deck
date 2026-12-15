"""Console encoding helpers for Windows pipes."""

from __future__ import annotations

import sys


def configure_console_encoding() -> None:
    """Make piped output UTF-8 without disturbing interactive consoles.

    On Windows a redirected stdout/stderr may use the ANSI code page while the
    reader (IDE, CI, agent harness) expects UTF-8.  Interactive consoles use
    the Unicode console API, so leave them alone.
    """

    for stream in (sys.stdout, sys.stderr):
        try:
            if not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass
