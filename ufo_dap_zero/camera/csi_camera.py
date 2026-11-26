"""Built-in CSI camera backend (Sony IMX219) via picamera2 / libcamera."""

from __future__ import annotations

from typing import Optional, Tuple

import numpy as np

from .base import CameraSource


class CSICamera(CameraSource):
    """Raspberry Pi / Cardputer Zero onboard CSI camera using picamera2."""

    def __init__(self, width: int = 640, height: int = 480, fps: int = 8) -> None:
        super().__init__(width=width, height=height, fps=fps)
        self._picam2 = None

    @property
    def name(self) -> str:
        return f"CSI:IMX219 ({self.width}x{self.height})"

    @staticmethod
    def is_available() -> bool:
        """Return True if picamera2 is importable and at least one CSI camera exists."""
        try:
            from picamera2 import Picamera2  # type: ignore

            return len(Picamera2.global_camera_info()) > 0
        except Exception:
            return False

    def open(self) -> bool:
        try:
            from picamera2 import Picamera2  # type: ignore

            cam = Picamera2()
            frame_duration_us = int(1_000_000 / self.fps)
            config = cam.create_video_configuration(
                main={"size": (self.width, self.height), "format": "BGR888"},
                controls={"FrameDurationLimits": (frame_duration_us, frame_duration_us)},
                buffer_count=2,
            )
            cam.configure(config)
            cam.start()
            self._picam2 = cam
            return True
        except Exception:
            self._picam2 = None
            return False

    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
        if self._picam2 is None:
            return False, None
        try:
            frame = self._picam2.capture_array("main")
            return True, frame
        except Exception:
            return False, None

    def release(self) -> None:
        if self._picam2 is not None:
            try:
                self._picam2.stop()
                self._picam2.close()
            except Exception:
                pass
            self._picam2 = None
