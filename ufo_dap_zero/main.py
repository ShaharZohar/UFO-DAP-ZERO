"""Main application entrypoint and capture/detection/AI orchestration."""

from __future__ import annotations

import argparse
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

from .ai import AIWorker, AIVerdict
from .ai.worker import AIJob
from .camera import create_camera
from .config import AppConfig, load_config
from .storage import EventLogger
from .ui import AppState, DashboardUI, TerminalUI, start_web_viewer
from .ui.dashboard import get_local_ip
from .vision import MotionTracker, SkyMotionDetector


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="ufo-dap-zero",
        description="Portable Sky Anomaly & AI Logging App for M5Stack Cardputer Zero",
    )
    parser.add_argument("-c", "--config", default="config.yaml", help="Path to config.yaml")
    parser.add_argument("--source", choices=["auto", "csi", "usb", "rtsp", "video"], help="Override camera.source")
    parser.add_argument("--video", help="Path to .mp4/.avi sample video (sets source=video)")
    parser.add_argument("--rtsp", help="RTSP/MJPEG stream URL (sets source=rtsp)")
    parser.add_argument("--web", action="store_true", help="Enable local Flask web viewer on port 8080")
    parser.add_argument("--no-tui", action="store_true", help="Disable terminal UI (headless mode)")
    parser.add_argument("--max-frames", type=int, default=0, help="Stop after N frames (0 = unlimited)")
    return parser.parse_args(argv)


def run_app(cfg: AppConfig, max_frames: int = 0) -> int:
    """Start camera, detector, AI worker, optional web viewer, and TUI."""
    stop_event = threading.Event()
    state = AppState()
    logger = EventLogger(cfg.logging)

    def handle_verdict(
        event_dir: Path,
        verdict: AIVerdict,
        nearby_flights: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        logger.update_ai_verdict(event_dir, verdict, nearby_flights=nearby_flights)
        tag = "ANOMALY" if verdict.is_anomaly else verdict.classification
        summary = f"{tag} ({verdict.confidence:.2f}) [{verdict.status}]"
        if verdict.is_anomaly:
            state.update(anomaly_events=state.snapshot()["anomaly_events"] + 1)
        state.update(last_verdict=summary)

    ai_worker = AIWorker(
        cfg.ai,
        on_verdict=handle_verdict,
        location_cfg=cfg.location,
        adsb_enabled=cfg.logging.sensor_hooks.adsb_enabled,
    )
    ai_worker.start()

    camera = create_camera(cfg.camera)
    state.update(camera_name=camera.name)

    if cfg.ui.web_enabled:
        start_web_viewer(
            Path(cfg.logging.base_dir),
            host=cfg.ui.web_host,
            port=cfg.ui.web_port,
            location_cfg=cfg.location,
        )
        state.update(web_url=f"http://{get_local_ip()}:{cfg.ui.web_port}")

    detector = SkyMotionDetector(cfg.detector)
    tracker = MotionTracker(cfg.detector)

    latest_frame_lock = threading.Lock()
    latest_frame: Optional[np.ndarray] = None

    def request_stop() -> None:
        stop_event.set()

    def toggle_pause() -> None:
        paused = not state.snapshot()["paused"]
        if not paused:
            detector.reset()
        state.update(paused=paused)

    def manual_snapshot() -> None:
        with latest_frame_lock:
            frame_copy = None if latest_frame is None else latest_frame.copy()
        if frame_copy is not None:
            logger.save_manual_snapshot(frame_copy, camera.name)
            state.update(
                total_events=state.snapshot()["total_events"] + 1,
                last_verdict="manual snapshot saved",
            )

    def _sig_handler(_signum, _frame) -> None:
        stop_event.set()

    signal.signal(signal.SIGINT, _sig_handler)
    signal.signal(signal.SIGTERM, _sig_handler)

    def capture_loop() -> None:
        nonlocal latest_frame
        frames = 0
        fps_frames = 0
        fps_t0 = time.monotonic()
        total_events = 0

        try:
            while not stop_event.is_set():
                if max_frames > 0 and frames >= max_frames:
                    stop_event.set()
                    break

                ok, frame = camera.read()
                if not ok or frame is None:
                    time.sleep(0.05)
                    continue

                frames += 1
                fps_frames += 1
                with latest_frame_lock:
                    latest_frame = frame

                now_mono = time.monotonic()
                if now_mono - fps_t0 >= 1.0:
                    state.update(fps=fps_frames / (now_mono - fps_t0))
                    fps_frames = 0
                    fps_t0 = now_mono

                if state.snapshot()["paused"]:
                    time.sleep(0.05)
                    continue

                detections = detector.detect(frame)
                finished = tracker.update(detections, frame)
                for ev in finished:
                    total_events += 1
                    ev_dir, crop_jpg, full_jpg, stats = logger.save_event(ev, camera.name)
                    ai_worker.submit(
                        AIJob(
                            event_id=ev.event_id,
                            event_dir=ev_dir,
                            crop_jpeg=crop_jpg,
                            full_jpeg=full_jpg,
                            motion_context=stats,
                        )
                    )

                state.update(
                    total_events=total_events,
                    active_tracks=tracker.active_track_count,
                    ai_queue_depth=ai_worker.queue_depth,
                )
        finally:
            for ev in tracker.flush():
                total_events += 1
                ev_dir, crop_jpg, full_jpg, stats = logger.save_event(ev, camera.name)
                ai_worker.submit(
                    AIJob(
                        event_id=ev.event_id,
                        event_dir=ev_dir,
                        crop_jpeg=crop_jpg,
                        full_jpeg=full_jpg,
                        motion_context=stats,
                    )
                )
            camera.release()
            ai_worker.stop(timeout_sec=3.0)

    cap_thread = threading.Thread(target=capture_loop, name="capture-loop", daemon=True)
    cap_thread.start()

    if cfg.ui.tui_enabled:
        tui = TerminalUI(
            state=state,
            refresh_hz=cfg.ui.tui_refresh_hz,
            on_quit=request_stop,
            on_toggle_pause=toggle_pause,
            on_snapshot=manual_snapshot,
        )
        tui.run(stop_event)
    else:
        while not stop_event.is_set():
            time.sleep(0.25)

    cap_thread.join(timeout=3.0)
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    cfg = load_config(args.config)

    if args.source:
        cfg.camera.source = args.source
    if args.video:
        cfg.camera.source = "video"
        cfg.camera.video_path = args.video
    if args.rtsp:
        cfg.camera.source = "rtsp"
        cfg.camera.rtsp_url = args.rtsp
    if args.web:
        cfg.ui.web_enabled = True
    if args.no_tui:
        cfg.ui.tui_enabled = False

    if cfg.ui.tui_enabled and not (args.source or args.video or args.rtsp or args.max_frames):
        return DashboardUI(cfg, args.config, run_capture_fn=run_app).run()

    return run_app(cfg, max_frames=args.max_frames)


if __name__ == "__main__":
    sys.exit(main())
