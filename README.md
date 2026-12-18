# UFO-DAP-ZERO

Lightweight, modular sky anomaly & AI logging application built for the **M5Stack Cardputer Zero** (Raspberry Pi CM0, 512 MB RAM, 320×170 LCD).

**DAP** stands for **Data Acquisition Platform** (inspired by UFODAP — the *UFO Data Acquisition Project*): a system that continuously acquires camera/sensor data, detects moving aerial objects, correlates nearby ADS-B flights, classifies events with Vision AI, and logs structured telemetry.

## Screenshots

### Side-by-Side Web UI (Live PPI Flight Radar & Captured Events)
![UFO-DAP-ZERO Web UI Dashboard](docs/screenshots/web-dashboard.png)

### 320×170 Interactive TUI Dashboard (Main Menu, Live ADS-B Radar & Live Sky Capture)
![UFO-DAP-ZERO 320x170 TUI Dashboard](docs/screenshots/tui-dashboard.png)

### Standalone Web Flight Radar (`/radar`)
![UFO-DAP-ZERO Standalone Web Flight Radar](docs/screenshots/web-radar.png)

## Features
- **320×170 Interactive TUI Dashboard:**
  - Displays live Web UI status and address (`WEB: ON <ip>:<port>` / `OFF`) at the top.
  - **`1. Radar`** — Live, distance-ordered list of nearby aircraft (`adsb.lol` with OpenSky fallback), auto-refreshing every 5s (`↑`/`↓` scroll, `Enter` detail, `r` scan).
  - **`2. Camera`** — Connects to the configured camera and starts sky monitoring (`q` quit, `p` pause, `s` snapshot).
  - **`3. Demo`** — Run motion detection and AI classification offline on `.mp4` sample videos (e.g. `samples/sky_sample.mp4`).
  - **`4. Logs`** — Browse captured events and AI verdicts directly on the device.
  - **`5. Settings`** — Configure camera source, AI toggle, Web UI toggle, and Location/ADS-B (`Auto IP Location` or manual `lat,lon`), and persist to `config.yaml`.
- **Pluggable Camera Layer (`CameraSource`):** CSI (`picamera2` / IMX219), USB (`V4L2`), RTSP/MJPEG, or local `.mp4` video file.
- **Low-Overhead Sky Motion Detection:** Downscaled `absdiff` / `MOG2` + sky-mask + persistence & velocity tracking.
- **Async Vision AI + Flight Correlation:** Non-blocking background queue supporting **Ollama** (`gemma4`, `llava`) and **Cloud Vision APIs** (OpenAI-compatible / Gemini) with strict JSON schema, `pending_ai` offline fallback, and nearby ADS-B flight context injected into the AI prompt.
- **Structured Logging & Disk Guard:** Saves `full_frame.jpg`, `crop.jpg`, and `metadata.json` (including `sensors.adsb`) under `logs/YYYY-MM-DD/event_HHMMSS_id/`, auto-pruning oldest non-anomaly logs when microSD free space drops below `min_free_mb`.
- **Side-by-Side Web UI (Port `8080`):** Optional Flask dashboard (`/` and `/radar`, `/api/flights`, `/api/events`) showing an animated HTML5 Canvas PPI flight radar alongside captured event thumbnails and JSON reports.

## Quick Start (Raspberry Pi OS / Cardputer Zero)
```bash
chmod +x install.sh
./install.sh
.venv/bin/python -m ufo_dap_zero.main --web
```

## Quick Test (Sample Video or Webcam)
Run offline against the included sample sky video with the local web viewer enabled:
```bash
.venv/bin/python -m ufo_dap_zero.main --video samples/sky_sample.mp4 --web
```

Run with an attached USB webcam:
```bash
.venv/bin/python -m ufo_dap_zero.main --source usb
```

## Running Tests
```bash
.venv/bin/python -m unittest discover -s tests -v
```

## Disclaimer
UFO-DAP-ZERO is an experimental, hobbyist sky-monitoring and data acquisition project provided **for educational and informational purposes only**.

- **No Warranty:** This software is provided "as is", without warranty of any kind. AI classifications, motion detections, and ADS-B flight correlations may be inaccurate, incomplete, or delayed, and should not be relied upon for aviation safety, navigation, surveillance, or critical decision-making.
- **Third-Party Data & APIs:** Nearby flight data relies on public third-party feeds (`adsb.lol`, OpenSky Network) and IP geolocation services, whose availability and accuracy are outside this project's control.
- **Compliance & Privacy:** Users are solely responsible for ensuring that camera placement, recording, and network usage comply with all applicable local laws, privacy regulations, and airspace/property rules.

## License
Licensed under the [MIT License](LICENSE) — Copyright (c) 2026 Shahar Zohar.
