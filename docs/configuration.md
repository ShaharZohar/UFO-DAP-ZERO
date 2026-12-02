# Configuration & Settings Reference

UFO-DAP-ZERO reads its configuration from `config.yaml` (or a custom path passed via `-c` / `--config`). Missing keys automatically fall back to dataclass defaults in `ufo_dap_zero/config.py`, and unknown keys are safely ignored.

Changes made in the TUI **Settings** menu can be persisted back to `config.yaml` via **Save Config**.

---

## CLI Flags

| Flag | Default | Description |
| :--- | :--- | :--- |
| `-c`, `--config` | `config.yaml` | Path to YAML configuration file. |
| `--source` | *(from config)* | Override `camera.source` (`auto`, `csi`, `usb`, `rtsp`, `video`). |
| `--video` | *(none)* | Path to `.mp4`/`.avi` file; sets `camera.source = "video"`. |
| `--rtsp` | *(none)* | RTSP or HTTP MJPEG URL; sets `camera.source = "rtsp"`. |
| `--web` | `false` | Enable the Flask web viewer on `ui.web_port` (default `8080`). |
| `--no-tui` | `false` | Disable terminal UI (headless mode). |
| `--max-frames` | `0` | Stop capture after `N` frames (`0` = unlimited). |

> **Note:** When `ui.tui_enabled` is `true` and none of `--source`, `--video`, `--rtsp`, or `--max-frames` are passed, the app launches the interactive **DashboardUI** menu. Otherwise, it starts capture directly (`run_app`).

---

## `config.yaml` Reference

### `camera`

| Key | Default | Description |
| :--- | :--- | :--- |
| `source` | `"auto"` | Camera backend: `auto`, `csi`, `usb`, `rtsp`, or `video`. |
| `usb_device` | `"auto"` | `"auto"` (scans `/dev/video*` or `0,1,2`), integer index (`0`), or device path (`"/dev/video0"`). |
| `rtsp_url` | `""` | Stream URL (e.g. `"rtsp://192.168.1.50:8554/stream"`). |
| `video_path` | `""` | Local video file path (e.g. `"samples/sky_sample.mp4"`). |
| `loop_video` | `true` | Loop video playback when EOF is reached. |
| `width` | `640` | Capture frame width in pixels. |
| `height` | `480` | Capture frame height in pixels. |
| `fps` | `8` | Target capture FPS (5–10 recommended for Cardputer Zero). |

### `detector`

| Key | Default | Description |
| :--- | :--- | :--- |
| `method` | `"absdiff"` | Motion detection algorithm: `absdiff` (weighted running average) or `mog2`. |
| `process_scale` | `0.5` | Downscale factor (`0.2`–`1.0`) for detection. `0.5` runs at 320×240 for ~4× lower CPU. |
| `sky_mask_bottom_pct` | `20` | Bottom percentage of frame (`0`–`90`) to ignore (trees, rooftops, horizon clutter). |
| `blur_kernel` | `5` | Gaussian blur kernel size (automatically rounded up to odd integer ≥ 3). |
| `threshold` | `25` | Pixel intensity delta threshold (`absdiff` binary threshold / `MOG2` `varThreshold`). |
| `min_brightness_delta` | `15` | Minimum peak contrast delta inside a contour ROI to accept a detection. |
| `min_area` | `25` | Minimum contour area in scaled pixels. |
| `max_area` | `12000` | Maximum contour area in scaled pixels (filters whole-frame cloud shifts). |
| `persistence_frames` | `3` | Consecutive/tracked detections required before a track is confirmed as an event. |
| `max_lost_frames` | `4` | Frames a track can go unmatched before closing and emitting an event. |
| `cooldown_sec` | `1.5` | Minimum seconds between emitted motion events. |

### `ai`

| Key | Default | Description |
| :--- | :--- | :--- |
| `enabled` | `true` | Enable/disable Vision AI classification. When `false`, events get `status: "disabled"`. |
| `provider` | `"ollama"` | Vision backend: `ollama`, `openai_compatible`, or `gemini`. |
| `timeout_sec` | `20` (`45` in `config.yaml`) | HTTP request timeout per classification call. |
| `max_queue_size` | `8` | Maximum queued `AIJob` items. Excess jobs get `status: "pending_ai"` (`"AI queue full"`). |
| `ollama.base_url` | `"http://127.0.0.1:11434"` | Ollama server URL (can point to a LAN/Tailscale host). |
| `ollama.model` | `"llava"` (`"gemma4:31b"` in `config.yaml`) | Vision-capable Ollama model name. |
| `cloud.endpoint_url` | `"https://api.openai.com/v1/chat/completions"` | OpenAI-compatible or Gemini endpoint URL (supports `{model}` placeholder for Gemini). |
| `cloud.api_key_env` | `"UFO_AI_API_KEY"` | Environment variable name holding the cloud API key. |
| `cloud.model` | `"gpt-4o-mini"` | Cloud model name (e.g. `gpt-4o-mini`, `gemini-2.5-flash`). |

### `logging`

| Key | Default | Description |
| :--- | :--- | :--- |
| `base_dir` | `"logs"` | Root directory for dated event folders (`logs/YYYY-MM-DD/event_HHMMSS_id/`). |
| `min_free_mb` | `500` | Minimum free disk space in MiB; oldest non-anomaly events are pruned below this. `0` disables pruning. |
| `jpeg_quality` | `85` | JPEG compression quality (`0`–`100`) for `full_frame.jpg` and `crop.jpg`. |
| `crop_padding_px` | `24` | Padding in pixels around the target bounding box when saving `crop.jpg`. |
| `sensor_hooks.adsb_enabled` | `false` | Attach nearby ADS-B flights to AI prompts and `metadata.json`. |
| `sensor_hooks.imu_enabled` | `false` | Placeholder flag for IMU sensor metadata (`pitch`, `roll`, `yaw`). |
| `sensor_hooks.magnetometer_enabled` | `false` | Placeholder flag for magnetometer metadata (`heading_deg`, `ut`). |

### `ui`

| Key | Default | Description |
| :--- | :--- | :--- |
| `tui_enabled` | `true` | Enable terminal UI (`DashboardUI` / `TerminalUI`). |
| `tui_refresh_hz` | `2` | Live capture TUI refresh rate (`1`–`10` Hz). |
| `web_enabled` | `false` | Enable Flask web viewer on startup. |
| `web_host` | `"0.0.0.0"` | Web server bind address. |
| `web_port` | `8080` | Web server port. |

### `location`

| Key | Default | Description |
| :--- | :--- | :--- |
| `latitude` | `null` | Observer latitude (`-90` to `90`). |
| `longitude` | `null` | Observer longitude (`-180` to `180`). |
| `radius_km` | `50` | Search radius in km for nearby ADS-B flights. |
| `source` | `"manual"` | Location origin: `manual`, `ip`, or `gps`. |
| `label` | `""` | Human-readable location label (e.g., `"Tel Aviv, IL"`). |
