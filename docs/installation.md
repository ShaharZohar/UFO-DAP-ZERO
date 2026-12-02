# Installation & Service Setup

## Hardware & OS Target

- **Primary Target:** M5Stack Cardputer Zero (Raspberry Pi CM0, `aarch64`, 512 MB LPDDR2 RAM, 320×170 LCD).
- **Development / Desktop:** Linux or macOS with Python 3.9+ (USB webcam, RTSP stream, or `.mp4` sample video).

## 1. Automated Installation (Raspberry Pi OS / Cardputer Zero)

Run the provided installer script from the repository root:

```bash
chmod +x install.sh
./install.sh
```

What `install.sh` does:
1. Installs system packages via `apt-get`: `python3-venv`, `python3-pip`, `python3-opencv`, `python3-numpy`, `python3-picamera2`, `libcamera-apps`.
2. Creates `.venv` with `--system-site-packages` so `picamera2` and `libcamera` are accessible inside the virtualenv.
3. Installs Python packages (`PyYAML`, `requests`, `rich`, `psutil`, `Flask`) with `--no-cache-dir` to conserve microSD space.
4. Creates the `logs/` directory.

## 2. Manual / Desktop Setup

On macOS or non-Pi Linux (where `picamera2` is not needed):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 3. Running the Application

- **Interactive 320×170 TUI Dashboard (default):**
  ```bash
  .venv/bin/python -m ufo_dap_zero.main
  ```
- **Interactive TUI + Web Viewer on port 8080:**
  ```bash
  .venv/bin/python -m ufo_dap_zero.main --web
  ```
- **Offline Demo with Sample Video:**
  ```bash
  .venv/bin/python -m ufo_dap_zero.main --video samples/sky_sample.mp4 --web
  ```

## 4. Headless `systemd` Service

For unattended 24/7 sky monitoring on Cardputer Zero, install `ufo-dap-zero.service`:

```bash
sudo cp ufo-dap-zero.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now ufo-dap-zero
```

Key service settings in `ufo-dap-zero.service`:
- **Command:** Runs `--no-tui --web` with `config.yaml`.
- **Memory Protection (512 MB RAM):** `MemoryHigh=180M` and `MemoryMax=220M` prevent OOM crashes on the CM0.
- **API Keys:** Optional environment variables (such as `UFO_AI_API_KEY`) can be placed in `/etc/default/ufo-dap-zero`.

Check service status and logs:
```bash
sudo systemctl status ufo-dap-zero
journalctl -u ufo-dap-zero -f
```

## 5. Running Unit Tests

Run the full unit test suite with Python's built-in `unittest` runner:

```bash
.venv/bin/python -m unittest discover -s tests -v
```
