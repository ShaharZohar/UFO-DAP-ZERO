"""Fast sky-motion detector using absdiff or MOG2 with sky-masking."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

import cv2
import numpy as np

from ..config import DetectorConfig


@dataclass
class Detection:
    """Single-frame motion candidate in full-frame coordinates."""

    bbox: Tuple[int, int, int, int]  # (x, y, w, h)
    centroid: Tuple[float, float]    # (cx, cy)
    area: float
    brightness_delta: float


class SkyMotionDetector:
    """Low-overhead motion detector tuned for sky backgrounds."""

    def __init__(self, cfg: DetectorConfig) -> None:
        self.cfg = cfg
        self._scale = max(0.2, min(1.0, cfg.process_scale))
        k = cfg.blur_kernel if cfg.blur_kernel % 2 == 1 else cfg.blur_kernel + 1
        self._blur_k = (max(3, k), max(3, k))
        self._morph_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))

        self._method = cfg.method.lower().strip()
        self._bg_float: Optional[np.ndarray] = None
        self._mog2 = (
            cv2.createBackgroundSubtractorMOG2(
                history=120,
                varThreshold=max(8, cfg.threshold),
                detectShadows=False,
            )
            if self._method == "mog2"
            else None
        )

    def reset(self) -> None:
        """Reset background model (e.g., on camera reconnect or resume)."""
        self._bg_float = None
        if self._mog2 is not None:
            self._mog2 = cv2.createBackgroundSubtractorMOG2(
                history=120,
                varThreshold=max(8, self.cfg.threshold),
                detectShadows=False,
            )

    def detect(self, frame_bgr: np.ndarray) -> List[Detection]:
        """Process one BGR frame and return filtered sky motion detections."""
        h, w = frame_bgr.shape[:2]
        if self._scale < 1.0:
            small_w = max(32, int(w * self._scale))
            small_h = max(24, int(h * self._scale))
            small = cv2.resize(frame_bgr, (small_w, small_h), interpolation=cv2.INTER_AREA)
        else:
            small = frame_bgr
            small_w, small_h = w, h

        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, self._blur_k, 0)

        if self._mog2 is not None:
            fg_mask = self._mog2.apply(blurred)
            delta_map = np.zeros_like(blurred)
            if self._bg_float is None:
                self._bg_float = blurred.astype(np.float32)
            else:
                cv2.accumulateWeighted(blurred, self._bg_float, 0.05)
                delta_map = cv2.absdiff(blurred, cv2.convertScaleAbs(self._bg_float))
        else:
            if self._bg_float is None:
                self._bg_float = blurred.astype(np.float32)
                return []
            bg_u8 = cv2.convertScaleAbs(self._bg_float)
            delta_map = cv2.absdiff(blurred, bg_u8)
            cv2.accumulateWeighted(blurred, self._bg_float, 0.08)
            _, fg_mask = cv2.threshold(delta_map, self.cfg.threshold, 255, cv2.THRESH_BINARY)

        # Sky-mask: ignore bottom X% of frame (trees, rooftops, horizon clutter)
        mask_pct = max(0, min(90, self.cfg.sky_mask_bottom_pct))
        if mask_pct > 0:
            cutoff_y = int(small_h * (1.0 - mask_pct / 100.0))
            fg_mask[cutoff_y:, :] = 0

        fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_OPEN, self._morph_kernel, iterations=1)
        fg_mask = cv2.dilate(fg_mask, self._morph_kernel, iterations=2)

        contours, _ = cv2.findContours(fg_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        inv_scale = 1.0 / self._scale
        detections: List[Detection] = []

        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area < self.cfg.min_area or area > self.cfg.max_area:
                continue

            sx, sy, sw, sh = cv2.boundingRect(cnt)
            roi_delta = delta_map[sy : sy + sh, sx : sx + sw]
            brightness_delta = float(np.max(roi_delta)) if roi_delta.size > 0 else 0.0
            if brightness_delta < self.cfg.min_brightness_delta:
                continue

            fx = int(sx * inv_scale)
            fy = int(sy * inv_scale)
            fw = max(1, int(sw * inv_scale))
            fh = max(1, int(sh * inv_scale))
            cx = fx + fw / 2.0
            cy = fy + fh / 2.0

            detections.append(
                Detection(
                    bbox=(fx, fy, fw, fh),
                    centroid=(cx, cy),
                    area=float(area * inv_scale * inv_scale),
                    brightness_delta=brightness_delta,
                )
            )

        return detections
