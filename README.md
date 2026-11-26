# UFO-DAP-ZERO

Lightweight, modular sky anomaly & AI logging application built for the **M5Stack Cardputer Zero** (Raspberry Pi CM0, 512 MB RAM, 320×170 LCD).

DAP stands for Data Acquisition Platform (inspired by UFODAP — the UFO Data Acquisition Project): a system that continuously acquires camera/sensor data, detects moving aerial objects, classifies them with Vision AI, and logs structured telemetry.

## Features
- **Pluggable Camera Layer (`CameraSource`):** CSI (`picamera2` / IMX219), USB (`V4L2`), RTSP/MJPEG, or local `.mp4` video file.
- **Low-Overhead Sky Motion Detection:** Downscaled `absdiff` / `MOG2` + sky-mask + persistence & velocity tracking.
- **Async Vision AI:** Non-blocking background queue supporting **Ollama** (`llava`, `gemma4`) and **Cloud Vision APIs** (OpenAI-compatible / Gemini) with strict JSON schema + `pending_ai` offline fallback.
- **Structured Logging & Disk Guard:** Saves `full_frame.jpg`, `crop.jpg`, and `metadata.json` under `logs/YYYY-MM-DD/event_HHMMSS_id/`, auto-pruning oldest non-anomaly logs when microSD free space drops below `min_free_mb`.
- **Compact TUI & Optional Web Viewer:** `rich` dashboard sized for 320×170 (`q` quit, `p` pause, `s` snapshot) and toggleable Flask viewer on port `8080`.

## Quick Start (Raspberry Pi OS / Cardputer Zero)
```bash
chmod +x install.sh
./install.sh
.venv/bin/python -m ufo_dap_zero.main
```

## Quick Test (Sample Video or Webcam)
Run offline against a sample sky video with the local web viewer enabled:
```bash
python3 -m ufo_dap_zero.main --video path/to/sky_sample.mp4 --web
```

Run with an attached USB webcam:
```bash
python3 -m ufo_dap_zero.main --source usb
```
