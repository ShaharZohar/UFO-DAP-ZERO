"""RTSP / MJPEG network stream camera backend."""

from __future__ import annotations

import time
from typing import Optional, Tuple

import cv2
import numpy as np

from .base import CameraSource


class RTSPCamera(CameraSource):
    """Captures frames from an RTSP or HTTP MJPEG stream with reconnect backoff."""

    def __init__(
        self,
        url: str,
        width: int = 640,
        height: int = 480,
        fps: int = 8,
        reconnect_delay_sec: float = 2.0,
    ) -> None:
        super().__init__(width=width, height=height, fps=fps)
        self.url = url
        self.reconnect_delay_sec = reconnect_delay_sec
        self._cap: Optional[cv2.VideoCapture] = None

    @property
    def name(self) -> str:
        short = self.url.split("@")[-1] if "@" in self.url else self.url
        return f"NET:{short[:24]}"

    def open(self) -> bool:
        if not self.url:
            return False
        cap = cv2.VideoCapture(self.url)
        if not cap.isOpened():
            cap.release()
            return False
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self._cap = cap
        return True

    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
        if self._cap is None:
            time.sleep(self.reconnect_delay_sec)
            if not self.open():
                return False, None

        assert self._cap is not None
        ok, frame = self._cap.read()
        if not ok or frame is None:
            self.release()
            return False, None

        if frame.shape[1] != self.width or frame.shape[0] != self.height:
            frame = cv2.resize(frame, (self.width, self.height), interpolation=cv2.INTER_AREA)
        return True, frame

    def release(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None
