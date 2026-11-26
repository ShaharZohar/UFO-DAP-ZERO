"""Structured event logging and microSD disk-space guard."""

from __future__ import annotations

from .disk_guard import enforce_disk_guard
from .logger import EventLogger

__all__ = ["EventLogger", "enforce_disk_guard"]
