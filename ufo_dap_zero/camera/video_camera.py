"""Local video file (.mp4/.avi) camera backend for offline testing."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Optional, Tuple

import cv2
import numpy as np

from .base import CameraSource


class VideoFileCamera(CameraSource):
    """Plays back a local video file at the configured target FPS."""

    def __init__(
        self,
        video_path: str,
        width: int = 640,
        height: int = 480,
        fps: int = 8,
        loop: bool = True,
    ) -> None:
        super().__init__(width=width, height=height, fps=fps)
        self.video_path = str(video_path)
        self.loop = loop
        self._cap: Optional[cv2.VideoCapture] = None
        self._last_frame_ts = 0.0

    @property
    def name(self) -> str:
        return f"FILE:{Path(self.video_path).name}"

    def open(self) -> bool:
        if not self.video_path or not Path(self.video_path).exists():
            return False
        cap = cv2.VideoCapture(self.video_path)
        if not cap.isOpened():
            cap.release()
            return False
        self._cap = cap
        self._last_frame_ts = 0.0
        return True

    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
        if self._cap is None:
            return False, None

        # Pace playback to target FPS so offline tests mirror real hardware timing
        interval = 1.0 / self.fps
        elapsed = time.monotonic() - self._last_frame_ts
        if self._last_frame_ts > 0 and elapsed < interval:
            time.sleep(interval - elapsed)

        ok, frame = self._cap.read()
        if not ok or frame is None:
            if self.loop:
                self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, frame = self._cap.read()
            if not ok or frame is None:
                return False, None

        self._last_frame_ts = time.monotonic()
        if frame.shape[1] != self.width or frame.shape[0] != self.height:
            frame = cv2.resize(frame, (self.width, self.height), interpolation=cv2.INTER_AREA)
        return True, frame

    def release(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None
