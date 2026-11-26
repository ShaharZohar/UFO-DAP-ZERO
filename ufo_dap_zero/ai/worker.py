"""Non-blocking background AI worker queue."""

from __future__ import annotations

import queue
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ..config import AIConfig, LocationConfig
from ..sensors import fetch_nearby_flights
from .base import AIVerdict, VisionProvider, pending_verdict
from .cloud_provider import CloudVisionProvider
from .ollama_provider import OllamaVisionProvider


@dataclass
class AIJob:
    """Queued classification job for a logged motion event."""

    event_id: str
    event_dir: Path
    crop_jpeg: bytes
    full_jpeg: bytes
    motion_context: Dict[str, Any]


def create_provider(cfg: AIConfig) -> Optional[VisionProvider]:
    """Instantiate the configured VisionProvider, or None if AI is disabled."""
    if not cfg.enabled:
        return None
    provider = cfg.provider.lower().strip()
    if provider == "ollama":
        return OllamaVisionProvider(cfg.ollama, timeout_sec=cfg.timeout_sec)
    if provider in {"openai_compatible", "gemini"}:
        return CloudVisionProvider(
            cfg.cloud, provider_type=provider, timeout_sec=cfg.timeout_sec
        )
    raise ValueError(f"Unsupported AI provider: {cfg.provider!r}")


class AIWorker:
    """Consumes AIJobs on a daemon thread so capture never blocks."""

    def __init__(
        self,
        cfg: AIConfig,
        on_verdict: Callable[[Path, AIVerdict, Optional[List[Dict[str, Any]]]], None],
        location_cfg: Optional[LocationConfig] = None,
        adsb_enabled: bool = False,
    ) -> None:
        self.cfg = cfg
        self.provider = create_provider(cfg)
        self.on_verdict = on_verdict
        self.location_cfg = location_cfg
        self.adsb_enabled = adsb_enabled
        self._queue: queue.Queue[Optional[AIJob]] = queue.Queue(
            maxsize=max(1, cfg.max_queue_size)
        )
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.last_verdict: Optional[AIVerdict] = None

    @property
    def queue_depth(self) -> int:
        return self._queue.qsize()

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="ai-worker", daemon=True)
        self._thread.start()

    def stop(self, timeout_sec: float = 3.0) -> None:
        self._stop_event.set()
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass
        if self._thread is not None:
            self._thread.join(timeout=timeout_sec)

    def submit(self, job: AIJob) -> bool:
        """Enqueue an AIJob without blocking. Returns False if queue is full."""
        if self.provider is None:
            verdict = AIVerdict(
                classification="unidentified",
                confidence=0.0,
                description="AI disabled",
                is_anomaly=False,
                status="disabled",
                provider="none",
            )
            self.last_verdict = verdict
            self.on_verdict(job.event_dir, verdict, None)
            return True

        try:
            self._queue.put_nowait(job)
            return True
        except queue.Full:
            verdict = pending_verdict(
                provider=self.provider.name,
                error="AI queue full",
            )
            self.last_verdict = verdict
            self.on_verdict(job.event_dir, verdict, None)
            return False

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                job = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue

            if job is None:
                self._queue.task_done()
                break

            flights_data: Optional[List[Dict[str, Any]]] = None
            if (
                self.adsb_enabled
                and self.location_cfg is not None
                and self.location_cfg.latitude is not None
                and self.location_cfg.longitude is not None
            ):
                flights = fetch_nearby_flights(
                    lat=self.location_cfg.latitude,
                    lon=self.location_cfg.longitude,
                    radius_km=self.location_cfg.radius_km,
                )
                flights_data = [f.to_dict() for f in flights]
                job.motion_context["nearby_flights"] = flights_data

            try:
                assert self.provider is not None
                verdict = self.provider.classify(
                    crop_jpeg=job.crop_jpeg,
                    full_jpeg=job.full_jpeg,
                    motion_context=job.motion_context,
                )
            except Exception as exc:
                provider_name = self.provider.name if self.provider else "unknown"
                verdict = pending_verdict(provider=provider_name, error=str(exc))

            self.last_verdict = verdict
            try:
                self.on_verdict(job.event_dir, verdict, flights_data)
            finally:
                self._queue.task_done()
