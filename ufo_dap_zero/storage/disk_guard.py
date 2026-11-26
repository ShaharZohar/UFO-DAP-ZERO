"""Rolling disk-space guard that prunes oldest non-anomaly event folders."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import List


def get_free_mb(path: Path) -> float:
    """Return available disk space in MiB for the filesystem containing path."""
    target = path if path.exists() else path.parent
    usage = shutil.disk_usage(str(target))
    return usage.free / (1024.0 * 1024.0)


def _is_anomaly_event(event_dir: Path) -> bool:
    meta_path = event_dir / "metadata.json"
    if not meta_path.exists():
        return False
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
        ai = data.get("ai_verdict") or {}
        return bool(ai.get("is_anomaly", False))
    except Exception:
        return False


def enforce_disk_guard(
    base_dir: Path,
    min_free_mb: int,
    simulated_free_mb: float | None = None,
) -> List[Path]:
    """Delete oldest non-anomaly event folders until free space >= min_free_mb.

    Returns the list of deleted event directory paths.
    """
    if min_free_mb <= 0 or not base_dir.exists():
        return []

    free_mb = simulated_free_mb if simulated_free_mb is not None else get_free_mb(base_dir)
    if free_mb >= min_free_mb:
        return []

    # Event directories live at base_dir/YYYY-MM-DD/event_HHMMSS_id
    candidates = sorted(
        (p for p in base_dir.glob("*/event_*") if p.is_dir()),
        key=lambda p: (p.parent.name, p.name),
    )

    deleted: List[Path] = []
    for event_dir in candidates:
        if free_mb >= min_free_mb:
            break
        if _is_anomaly_event(event_dir):
            continue

        dir_bytes = sum(f.stat().st_size for f in event_dir.rglob("*") if f.is_file())
        shutil.rmtree(event_dir, ignore_errors=True)
        deleted.append(event_dir)
        free_mb += dir_bytes / (1024.0 * 1024.0)

        # Clean up empty date directory
        date_dir = event_dir.parent
        try:
            if date_dir.exists() and not any(date_dir.iterdir()):
                date_dir.rmdir()
        except OSError:
            pass

        if simulated_free_mb is None:
            free_mb = get_free_mb(base_dir)

    return deleted
