"""Sources that failed during one pipeline run, for the run summary and the briefing.

pipeline.run resets the list; each fetcher adds "<source>/<what>" when a request
fails after its retries, so a quiet source is never mistaken for an empty one.
"""
from __future__ import annotations

import threading

_LOCK = threading.Lock()
_FAILED: list[str] = []


def reset() -> None:
    with _LOCK:
        _FAILED.clear()


def add(name: str) -> None:
    with _LOCK:
        if name not in _FAILED:
            _FAILED.append(name)


def items() -> list[str]:
    with _LOCK:
        return list(_FAILED)
