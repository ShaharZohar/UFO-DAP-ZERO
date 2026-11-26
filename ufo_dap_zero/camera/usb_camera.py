"""USB (UVC / V4L2) camera backend via OpenCV."""

from __future__ import annotations

import glob
from typing import Optional, Tuple, Union

import cv2
import numpy as np

from .base import CameraSource


class USBCamera(CameraSource):
    """Captures frames from a USB webcam (/dev/video* or integer index)."""

    def __init__(
        self,
        device: Union[str, int] = "auto",
        width: int = 640,
        height: int = 480,
        fps: int = 8,
    ) -> None:
        super().__init__(width=width, height=height, fps=fps)
        self._requested_device = device
        self._resolved_device: Union[str, int, None] = None
        self._cap: Optional[cv2.VideoCapture] = None

    @property
    def name(self) -> str:
        dev = self._resolved_device if self._resolved_device is not None else self._requested_device
        return f"USB:{dev} ({self.width}x{self.height})"

    def _candidate_devices(self) -> list[Union[str, int]]:
        if self._requested_device != "auto":
            if isinstance(self._requested_device, str) and self._requested_device.isdigit():
                return [int(self._requested_device)]
            return [self._requested_device]

        devices: list[Union[str, int]] = sorted(glob.glob("/dev/video*"))
        if not devices:
            devices = [0, 1, 2]
        return devices

    def open(self) -> bool:
        for dev in self._candidate_devices():
            cap = cv2.VideoCapture(dev, cv2.CAP_V4L2) if isinstance(dev, str) else cv2.VideoCapture(dev)
            if not cap.isOpened():
                cap.release()
                # Retry without explicit V4L2 backend on non-Linux hosts (e.g. macOS)
                cap = cv2.VideoCapture(dev)
            if not cap.isOpened():
                cap.release()
                continue

            cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
            cap.set(cv2.CAP_PROP_FPS, self.fps)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

            ok, _ = cap.read()
            if ok:
                self._cap = cap
                self._resolved_device = dev
                return True
            cap.release()
        return False

    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
        if self._cap is None:
            return False, None
        ok, frame = self._cap.read()
        if not ok or frame is None:
            return False, None
        if frame.shape[1] != self.width or frame.shape[0] != self.height:
            frame = cv2.resize(frame, (self.width, self.height), interpolation=cv2.INTER_AREA)
        return True, frame

    def release(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None
