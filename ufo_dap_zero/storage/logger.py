"""Structured anomaly event logger."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from ..ai.base import AIVerdict, pending_verdict
from ..config import LoggingConfig
from ..vision.tracker import MotionEvent
from .disk_guard import enforce_disk_guard


class EventLogger:
    """Writes event_HHMMSS_id folders with full_frame.jpg, crop.jpg, and metadata.json."""

    def __init__(self, cfg: LoggingConfig) -> None:
        self.cfg = cfg
        self.base_dir = Path(cfg.base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def save_event(
        self,
        event: MotionEvent,
        camera_source: str,
    ) -> Tuple[Path, bytes, bytes, Dict[str, Any]]:
        """Persist event images and initial metadata. Returns (event_dir, crop_jpg, full_jpg, motion_stats)."""
        enforce_disk_guard(self.base_dir, self.cfg.min_free_mb)

        dt = datetime.fromtimestamp(event.ended_at, tz=timezone.utc).astimezone()
        date_str = dt.strftime("%Y-%m-%d")
        time_str = dt.strftime("%H%M%S")
        event_dir = self.base_dir / date_str / f"event_{time_str}_{event.event_id}"
        event_dir.mkdir(parents=True, exist_ok=True)

        frame = event.peak_frame
        h, w = frame.shape[:2]
        x, y, bw, bh = event.peak_bbox

        # Annotated full frame
        annotated = frame.copy()
        cv2.rectangle(annotated, (x, y), (x + bw, y + bh), (0, 255, 128), 2)
        cv2.putText(
            annotated,
            f"ID:{event.event_id} v:{event.velocity_px_per_sec:.1f}px/s",
            (max(4, x), max(16, y - 6)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (0, 255, 128),
            1,
            cv2.LINE_AA,
        )

        # Padded crop around target
        pad = self.cfg.crop_padding_px
        x1 = max(0, x - pad)
        y1 = max(0, y - pad)
        x2 = min(w, x + bw + pad)
        y2 = min(h, y + bh + pad)
        crop = frame[y1:y2, x1:x2]

        encode_params = [int(cv2.IMWRITE_JPEG_QUALITY), self.cfg.jpeg_quality]
        _, full_buf = cv2.imencode(".jpg", annotated, encode_params)
        _, crop_buf = cv2.imencode(".jpg", crop, encode_params)
        full_bytes = full_buf.tobytes()
        crop_bytes = crop_buf.tobytes()

        (event_dir / "full_frame.jpg").write_bytes(full_bytes)
        (event_dir / "crop.jpg").write_bytes(crop_bytes)

        motion_stats: Dict[str, Any] = {
            "bbox": [x, y, bw, bh],
            "centroid_path": event.centroid_path,
            "duration_sec": event.duration_sec,
            "velocity_px_per_sec": event.velocity_px_per_sec,
            "peak_area_px2": event.peak_area,
            "max_brightness_delta": event.max_brightness_delta,
            "frame_count": event.frame_count,
        }

        metadata: Dict[str, Any] = {
            "event_id": event.event_id,
            "timestamp": dt.isoformat(),
            "camera_source": camera_source,
            "motion": motion_stats,
            "ai_verdict": pending_verdict(error="queued").to_dict(),
            "sensors": self._sensor_placeholders(),
        }
        self._write_metadata(event_dir, metadata)
        return event_dir, crop_bytes, full_bytes, motion_stats

    def save_manual_snapshot(self, frame_bgr: np.ndarray, camera_source: str) -> Path:
        """Save a manual snapshot triggered by the user ('s' key)."""
        now = datetime.now().astimezone()
        h, w = frame_bgr.shape[:2]
        dummy = MotionEvent(
            event_id="snap",
            started_at=now.timestamp(),
            ended_at=now.timestamp(),
            duration_sec=0.0,
            velocity_px_per_sec=0.0,
            centroid_path=[(w / 2.0, h / 2.0)],
            peak_bbox=(w // 4, h // 4, w // 2, h // 2),
            peak_frame=frame_bgr,
            peak_area=float((w // 2) * (h // 2)),
            max_brightness_delta=0.0,
            frame_count=1,
        )
        event_dir, _, _, _ = self.save_event(dummy, camera_source=camera_source)
        return event_dir

    def update_ai_verdict(
        self,
        event_dir: Path,
        verdict: AIVerdict,
        nearby_flights: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        """Thread-safe update of ai_verdict (and optional ADS-B flights) in metadata.json."""
        meta_path = event_dir / "metadata.json"
        if not meta_path.exists():
            return
        with self._lock:
            try:
                data = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:
                data = {}
            data["ai_verdict"] = verdict.to_dict()
            if nearby_flights is not None:
                sensors = data.setdefault("sensors", {})
                adsb = sensors.setdefault("adsb", {})
                adsb["enabled"] = True
                adsb["nearest_aircraft"] = nearby_flights[0] if nearby_flights else None
                adsb["nearby_flights"] = nearby_flights
            self._write_metadata(event_dir, data)

    def _write_metadata(self, event_dir: Path, data: Dict[str, Any]) -> None:
        meta_path = event_dir / "metadata.json"
        meta_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def _sensor_placeholders(self) -> Dict[str, Any]:
        hooks = self.cfg.sensor_hooks
        return {
            "adsb": {"enabled": hooks.adsb_enabled, "nearest_aircraft": None},
            "imu": {"enabled": hooks.imu_enabled, "pitch": None, "roll": None, "yaw": None},
            "magnetometer": {"enabled": hooks.magnetometer_enabled, "heading_deg": None, "ut": None},
        }
