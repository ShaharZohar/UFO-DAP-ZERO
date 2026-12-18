# Features & Usability Guide

## 1. Interactive 320×170 TUI Dashboard

![UFO-DAP-ZERO 320x170 TUI Dashboard](screenshots/tui-dashboard.png)

Designed specifically for the Cardputer Zero's 320×170 LCD and SSH sessions, the main dashboard displays the Web UI status at the top (`WEB: ON <ip>:<port>` or `WEB: OFF`) and 5 menu items:

### Navigation Keys
- **Move Up:** `↑`, `k`, `w`, or `;`
- **Move Down:** `↓`, `j`, `s`, or `.`
- **Select / Jump:** `Enter` or number keys `1`–`5`
- **Back:** `b`, `q`, `Esc`, `Backspace`, `←`, or `,`
- **Quit Dashboard:** `q` on the main menu

### Menu Items

1. **`1. Radar`** — Live ADS-B flight scanner:
   - Auto-detects location via IP if coordinates are not yet set.
   - Polls nearby aircraft every **5 seconds**, sorted by distance.
   - Shows callsign, distance (km), altitude (`kft`), and ground speed (`kt`).
   - Press `Enter` on a flight for full details (aircraft type, bearing, heading, lat/lon), `r` to force a scan, or `b` to go back.

2. **`2. Camera`** — Live sky monitoring:
   - Connects to the configured `camera.source` (`auto`, `csi`, `usb`, `rtsp`, or `video`).
   - Enters the **Live Capture TUI**, displaying:
     - `CAM`: active camera name + `[LIVE]` / `[PAUSED]`
     - `FPS`: capture frame rate, `TRK` (active tracks), `AIQ` (AI queue depth)
     - `SYS`: process `RSS` memory (MB), system `RAM%`, `CPU%`
     - `EVT`: total events and anomaly count
     - `AI`: latest AI verdict summary
     - `WEB`: LAN URL if Web UI is active
   - **Live Capture Controls:** `p` pause/resume detection, `s` save manual snapshot, `q` quit back to dashboard.

3. **`3. Demo`** — Offline video testing:
   - Automatically scans `samples/`, `~/Videos`, `~`, `/media`, and `/mnt` for `.mp4` files (up to 12) or lets you enter a custom path.
   - Runs the full motion detector + tracker + AI pipeline on the chosen video.

4. **`4. Logs`** — On-device event browser:
   - Lists the 30 most recent captured events (with `!` for anomalies and `?` for `pending_ai`).
   - Press `Enter` on any row to view event ID, camera source, AI verdict, velocity, description, and folder path.

5. **`5. Settings`** — Runtime configuration:
   - Cycle **Cam Source** (`auto` → `csi` → `usb` → `rtsp` → `video`).
   - Toggle **AI Enabled** (`ON` / `OFF`).
   - Configure **Location/ADS-B** (`Auto IP Location`, `Manual Lat,Lon`, toggle `ADS-B Radar`, or `Check Flights Now`).
   - Toggle **Web Viewer** (`ON :8080` / `OFF`, starts immediately if enabled).
   - **Save Config** writes all changes to `config.yaml`.

---

## 2. Pluggable Camera Layer

`create_camera()` supports four backends, plus `auto` mode which probes in this order:
1. `video_path` (if non-empty in `config.yaml`)
2. `rtsp_url` (if non-empty in `config.yaml`)
3. `CSI:IMX219` (`picamera2` if available)
4. `USB` (`/dev/video*` or indices `0, 1, 2`)

All backends normalize output frames to `(width, height)` BGR and pace/reconnect appropriately.

---

## 3. Sky Motion Detection & Tracking

- **Detection (`SkyMotionDetector`):** Downscales frames by `process_scale`, applies Gaussian blur, and runs either `absdiff` (weighted background average) or `mog2` background subtraction.
- **Sky Masking:** Zeros out the bottom `sky_mask_bottom_pct`% of the frame to ignore trees, buildings, and horizon clutter.
- **Filtering:** Morphological open + dilate, followed by `min_area`/`max_area` contour filtering and `min_brightness_delta` contrast check.
- **Tracking (`MotionTracker`):** Matches detections across frames using greedy nearest-centroid matching (`max_match_dist_px=80.0`), retains only **one** peak frame per track (highest `area * brightness_delta` score) to save RAM, and emits a `MotionEvent` when a track closes after `max_lost_frames` with at least `persistence_frames` and outside `cooldown_sec`.

---

## 4. Vision AI & ADS-B Flight Correlation

When an event is logged, `EventLogger` saves `full_frame.jpg`, `crop.jpg`, and `metadata.json`, then submits an `AIJob` to the non-blocking `AIWorker` daemon thread:
- **ADS-B Enrichment:** If `adsb_enabled` is `true` and location is configured, `AIWorker` queries `fetch_nearby_flights()` (20-second in-memory cache; `adsb.lol` primary with `OpenSky` fallback) and injects nearby aircraft callsigns, distances, altitudes, and speeds into the Vision AI prompt and `metadata.json` (`sensors.adsb`).
- **Strict JSON Schema:** Responses are parsed by `parse_verdict_json()` into:
  - `classification`: `aircraft | bird | insect | cloud | satellite | unidentified`
  - `confidence`: clamped to `[0.0, 1.0]`
  - `description`: concise summary
  - `is_anomaly`: boolean
- **Offline Fallback:** If the AI endpoint is unreachable or the queue is full, the event is saved with `status: "pending_ai"` instead of blocking capture.

---

## 5. Web UI & Live Flight Radar

![UFO-DAP-ZERO Web UI Dashboard](screenshots/web-dashboard.png)

![UFO-DAP-ZERO Standalone Web Flight Radar](screenshots/web-radar.png)

When `--web` or `ui.web_enabled: true` is active, a lightweight Flask server runs on port `8080`:
- **`/`** — Side-by-side HTML5 Canvas PPI flight radar (auto-polling `/api/flights` every 5s) + grid of captured event cards with `crop.jpg`, `full_frame.jpg`, AI badges, and expandable `metadata.json`.
- **`/radar`** — Dedicated full-screen PPI radar scope.
- **`/api/flights`** — JSON list of nearby aircraft (`lat`, `lon`, `radius_km`, `flights`).
- **`/api/events`** — JSON list of up to 60 most recent logged events.
- **`/files/<date>/<folder>/<filename>`** — Serves event images safely (with path-traversal protection).

---

## 6. Structured Logging & Rolling Disk Guard

Events are stored at `logs/YYYY-MM-DD/event_HHMMSS_<id>/` containing:
- `full_frame.jpg` (annotated with bounding box, event ID, and velocity)
- `crop.jpg` (padded crop around the peak bounding box)
- `metadata.json` (timestamps, camera source, motion telemetry, `ai_verdict`, and `sensors`)

Before saving each new event, `enforce_disk_guard()` checks available disk space. If free space drops below `logging.min_free_mb`, it deletes the **oldest non-anomaly** event folders (and cleans up empty date directories) while **preserving** events marked `is_anomaly: true`.
