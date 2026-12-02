# UFO-DAP-ZERO Documentation

**UFO-DAP-ZERO** is a lightweight, modular sky anomaly & AI logging application designed for the **M5Stack Cardputer Zero** (Raspberry Pi CM0, 512 MB RAM, 320×170 LCD) as well as standard Linux/macOS development machines.

**DAP** stands for **Data Acquisition Platform**: it continuously acquires camera frames, detects moving aerial objects, tracks them across frames, correlates nearby ADS-B aircraft, classifies events with Vision AI (local Ollama or Cloud APIs), and logs structured telemetry with automatic disk-space management.

## Documentation Index

- [Installation & Service Setup](installation.md) — Hardware requirements, `install.sh`, `systemd` service (`ufo-dap-zero.service`), and running tests.
- [Configuration & Settings Reference](configuration.md) — Complete `config.yaml` schema, defaults, environment variables, and CLI flags.
- [Features & Usability Guide](features-and-usability.md) — Step-by-step usage for the 320×170 TUI Dashboard, Radar, Camera, Demo, Logs, Settings, Web UI, Vision AI, Motion Detection, and Disk Guard.

## Architecture Overview

```text
  CameraSource (CSI / USB / RTSP / Video)
        │
        ▼
  SkyMotionDetector (absdiff / MOG2 + sky mask)
        │
        ▼
  MotionTracker (centroid matching, persistence, peak-frame retention)
        │
        ▼
  EventLogger (logs/YYYY-MM-DD/event_HHMMSS_id/ + Disk Guard)
        │
        ▼
  AIWorker (background daemon queue)
     ├── Optional ADS-B lookup (adsb.lol -> OpenSky fallback)
     └── VisionProvider (Ollama / OpenAI-compatible / Gemini)
        │
        ▼
  Outputs: Rich TUI Dashboard (320×170) + Optional Flask Web UI (:8080)
```

### Package Layout

| Module | Responsibility |
| :--- | :--- |
| `ufo_dap_zero/main.py` | CLI argument parsing (`parse_args`), dashboard vs headless routing, capture loop orchestration (`run_app`). |
| `ufo_dap_zero/config.py` | Typed dataclasses (`AppConfig`, `CameraConfig`, `DetectorConfig`, `AIConfig`, `LoggingConfig`, `UIConfig`, `LocationConfig`) and YAML `load_config` / `save_config`. |
| `ufo_dap_zero/camera/` | Pluggable `CameraSource` backends: `CSICamera` (`picamera2`), `USBCamera` (`V4L2`/OpenCV), `RTSPCamera`, `VideoFileCamera`, and `create_camera()` auto-detector. |
| `ufo_dap_zero/vision/` | `SkyMotionDetector` (`absdiff`/`mog2`, sky masking) and `MotionTracker` (centroid tracking, velocity calculation, peak frame selection). |
| `ufo_dap_zero/ai/` | `AIWorker` daemon queue, `OllamaVisionProvider`, `CloudVisionProvider` (OpenAI-compatible & Gemini), and strict JSON verdict parser (`parse_verdict_json`). |
| `ufo_dap_zero/sensors/` | `flights.py`: IP geolocation (`detect_location_by_ip`), ADS-B radar (`fetch_nearby_flights`), haversine/bearing math, and dead-reckoning extrapolation. |
| `ufo_dap_zero/storage/` | `EventLogger` (JPEGs + `metadata.json` + manual snapshots) and `disk_guard.py` (auto-pruning oldest non-anomaly events). |
| `ufo_dap_zero/ui/` | `DashboardUI` (5-item 320×170 menu), `TerminalUI` (live capture telemetry), and `web.py` (Flask dashboard & PPI flight radar). |
