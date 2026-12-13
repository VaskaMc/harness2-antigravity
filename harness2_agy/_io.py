"""Atomic file writes and cross-process stale-aware file locking."""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

_THREAD_LOCKS_GUARD = threading.Lock()
_THREAD_LOCKS: dict[str, threading.Lock] = {}


def _get_thread_lock(path: Path) -> threading.Lock:
    key = str(path.resolve())
    with _THREAD_LOCKS_GUARD:
        lock = _THREAD_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _THREAD_LOCKS[key] = lock
        return lock


def atomic_write_text(path: Path | str, content: str) -> Path:
    """Atomically write UTF-8 *content* to *path* using a same-directory temp file."""
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".{dest.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(content, encoding="utf-8")
        os.replace(tmp, dest)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
    return dest


def atomic_write_json(
    path: Path | str,
    data: object,
    *,
    indent: int = 2,
    sort_keys: bool = True,
) -> Path:
    """Atomically serialize *data* as JSON to *path*."""
    return atomic_write_text(path, json.dumps(data, indent=indent, sort_keys=sort_keys))


@contextmanager
def file_lock(
    lock_path: Path | str,
    *,
    timeout: float = 10.0,
    stale_after: float = 60.0,
) -> Iterator[None]:
    """Acquire an exclusive lockfile at *lock_path*, breaking locks older than *stale_after*."""
    lp = Path(lock_path)
    lp.parent.mkdir(parents=True, exist_ok=True)
    tlock = _get_thread_lock(lp)
    with tlock:
        deadline = time.monotonic() + timeout
        while True:
            try:
                fd = os.open(str(lp), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, f"{os.getpid()}\n".encode())
                os.close(fd)
                break
            except FileExistsError:
                try:
                    mtime = lp.stat().st_mtime
                    if (time.time() - mtime) > stale_after:
                        lp.unlink(missing_ok=True)
                        continue
                except FileNotFoundError:
                    continue
                if time.monotonic() >= deadline:
                    raise TimeoutError(
                        f"Timed out after {timeout}s waiting for lock {lp}"
                    ) from None
                time.sleep(0.02)
        try:
            yield
        finally:
            lp.unlink(missing_ok=True)
