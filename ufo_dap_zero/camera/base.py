"""Abstract base class for pluggable camera inputs."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional, Tuple

import numpy as np


class CameraSource(ABC):
    """Unified interface for CSI, USB, RTSP/MJPEG, and video-file cameras."""

    def __init__(self, width: int = 640, height: int = 480, fps: int = 8) -> None:
        self.width = width
        self.height = height
        self.fps = max(1, fps)

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable identifier for TUI and metadata logging."""

    @abstractmethod
    def open(self) -> bool:
        """Initialize the camera stream. Returns True on success."""

    @abstractmethod
    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
        """Read a single BGR frame. Returns (ok, frame_bgr)."""

    @abstractmethod
    def release(self) -> None:
        """Release underlying hardware or file handles."""

    def __enter__(self) -> "CameraSource":
        if not self.open():
            raise RuntimeError(f"Failed to open camera source: {self.name}")
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.release()
