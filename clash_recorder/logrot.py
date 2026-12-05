"""Keep the append-only logs in state/ from growing without bound (2026-12-05: after one night timeline.jsonl + units.jsonl were 480 MB).

`rotate_if_big(path, max_mb)` renames a file that is over the limit to `<name>.old` (replacing the previous .old), so the live file starts
empty and one earlier generation stays on disk. Call it only when nothing has the file open (process start)."""
from __future__ import annotations

from pathlib import Path


def rotate_if_big(path: Path, max_mb: float) -> bool:
    path = Path(path)
    try:
        if not path.exists() or path.stat().st_size <= max_mb * 1024 * 1024:
            return False
        old = path.with_name(path.name + ".old")
        if old.exists():
            old.unlink()
        path.rename(old)
        return True
    except OSError:
        return False
