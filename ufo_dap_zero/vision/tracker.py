"""Lightweight multi-object centroid tracker with peak-frame retention."""

from __future__ import annotations

import math
import time
import uuid
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np

from ..config import DetectorConfig
from .detector import Detection


@dataclass
class MotionEvent:
    """Completed motion event ready for logging and AI classification."""

    event_id: str
    started_at: float
    ended_at: float
    duration_sec: float
    velocity_px_per_sec: float
    centroid_path: List[Tuple[float, float]]
    peak_bbox: Tuple[int, int, int, int]
    peak_frame: np.ndarray
    peak_area: float
    max_brightness_delta: float
    frame_count: int


@dataclass
class _Track:
    track_id: int
    started_at: float
    last_seen: float
    centroids: List[Tuple[float, float, float]] = field(default_factory=list)
    lost_frames: int = 0
    peak_score: float = -1.0
    peak_bbox: Tuple[int, int, int, int] = (0, 0, 0, 0)
    peak_frame: Optional[np.ndarray] = None
    peak_area: float = 0.0
    max_brightness_delta: float = 0.0


class MotionTracker:
    """Associates detections across frames and emits confirmed MotionEvents."""

    def __init__(self, cfg: DetectorConfig, max_match_dist_px: float = 80.0) -> None:
        self.cfg = cfg
        self.max_match_dist_px = max_match_dist_px
        self._next_id = 1
        self._tracks: Dict[int, _Track] = {}
        self._last_emitted_at = 0.0

    @property
    def active_track_count(self) -> int:
        return len(self._tracks)

    def update(
        self,
        detections: List[Detection],
        frame_bgr: np.ndarray,
        timestamp: Optional[float] = None,
    ) -> List[MotionEvent]:
        """Update active tracks with current frame detections and return finished events."""
        now = timestamp if timestamp is not None else time.time()
        unmatched_dets = list(range(len(detections)))
        matched_tracks: set[int] = set()

        # Greedy nearest-centroid matching (fast for small sky object counts)
        for tid, track in list(self._tracks.items()):
            if not unmatched_dets:
                break
            last_x, last_y, _ = track.centroids[-1]
            best_idx = -1
            best_dist = self.max_match_dist_px
            for idx in unmatched_dets:
                cx, cy = detections[idx].centroid
                dist = math.hypot(cx - last_x, cy - last_y)
                if dist < best_dist:
                    best_dist = dist
                    best_idx = idx

            if best_idx >= 0:
                det = detections[best_idx]
                unmatched_dets.remove(best_idx)
                matched_tracks.add(tid)
                self._update_track(track, det, frame_bgr, now)

        # Increment lost counter for unmatched tracks
        for tid, track in self._tracks.items():
            if tid not in matched_tracks:
                track.lost_frames += 1

        # Spawn new tracks for unmatched detections
        for idx in unmatched_dets:
            det = detections[idx]
            tid = self._next_id
            self._next_id += 1
            track = _Track(track_id=tid, started_at=now, last_seen=now)
            self._update_track(track, det, frame_bgr, now)
            self._tracks[tid] = track

        # Retire lost tracks and emit confirmed events
        emitted: List[MotionEvent] = []
        for tid in list(self._tracks.keys()):
            track = self._tracks[tid]
            if track.lost_frames > self.cfg.max_lost_frames:
                del self._tracks[tid]
                if len(track.centroids) >= self.cfg.persistence_frames and track.peak_frame is not None:
                    if (now - self._last_emitted_at) >= self.cfg.cooldown_sec:
                        self._last_emitted_at = now
                        emitted.append(self._build_event(track))

        return emitted

    def flush(self) -> List[MotionEvent]:
        """Force-close all active tracks that meet persistence criteria (e.g., on shutdown)."""
        emitted: List[MotionEvent] = []
        for track in self._tracks.values():
            if len(track.centroids) >= self.cfg.persistence_frames and track.peak_frame is not None:
                emitted.append(self._build_event(track))
        self._tracks.clear()
        return emitted

    def _update_track(
        self,
        track: _Track,
        det: Detection,
        frame_bgr: np.ndarray,
        now: float,
    ) -> None:
        track.last_seen = now
        track.lost_frames = 0
        track.centroids.append((det.centroid[0], det.centroid[1], now))
        track.max_brightness_delta = max(track.max_brightness_delta, det.brightness_delta)

        # Peak score favors larger, brighter detections; only store 1 frame per track
        score = det.area * max(1.0, det.brightness_delta)
        if score > track.peak_score:
            track.peak_score = score
            track.peak_bbox = det.bbox
            track.peak_area = det.area
            track.peak_frame = frame_bgr.copy()

    @staticmethod
    def _build_event(track: _Track) -> MotionEvent:
        assert track.peak_frame is not None
        duration = max(0.001, track.last_seen - track.started_at)
        total_dist = 0.0
        for i in range(1, len(track.centroids)):
            x0, y0, _ = track.centroids[i - 1]
            x1, y1, _ = track.centroids[i]
            total_dist += math.hypot(x1 - x0, y1 - y0)

        velocity = total_dist / duration
        path = [(round(x, 1), round(y, 1)) for x, y, _ in track.centroids]
        return MotionEvent(
            event_id=uuid.uuid4().hex[:8],
            started_at=track.started_at,
            ended_at=track.last_seen,
            duration_sec=round(duration, 3),
            velocity_px_per_sec=round(velocity, 2),
            centroid_path=path,
            peak_bbox=track.peak_bbox,
            peak_frame=track.peak_frame,
            peak_area=round(track.peak_area, 1),
            max_brightness_delta=round(track.max_brightness_delta, 1),
            frame_count=len(track.centroids),
        )
