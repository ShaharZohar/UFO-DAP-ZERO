"""Lightweight sky motion detection and object tracking."""

from .detector import Detection, SkyMotionDetector
from .tracker import MotionEvent, MotionTracker

__all__ = ["Detection", "SkyMotionDetector", "MotionEvent", "MotionTracker"]
