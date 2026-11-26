#!/usr/bin/env bash
set -euo pipefail

# Installer for M5Stack Cardputer Zero (Raspberry Pi OS / aarch64)
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${APP_DIR}/.venv"

echo "[1/4] Updating apt and installing system camera/OpenCV packages..."
sudo apt-get update -y
sudo apt-get install -y \
  python3-venv \
  python3-pip \
  python3-opencv \
  python3-numpy \
  python3-picamera2 \
  libcamera-apps

echo "[2/4] Creating Python virtualenv with system site-packages (for picamera2/libcamera)..."
python3 -m venv --system-site-packages "${VENV_DIR}"
"${VENV_DIR}/bin/pip" install --upgrade pip

echo "[3/4] Installing lightweight Python dependencies..."
"${VENV_DIR}/bin/pip" install --no-cache-dir PyYAML requests rich psutil Flask

echo "[4/4] Creating logs directory..."
mkdir -p "${APP_DIR}/logs"

echo ""
echo "Installation complete!"
echo "Quick test (TUI + auto camera): ${VENV_DIR}/bin/python -m ufo_dap_zero.main"
echo "Install systemd service:"
echo "  sudo cp ${APP_DIR}/ufo-dap-zero.service /etc/systemd/system/"
echo "  sudo systemctl daemon-reload && sudo systemctl enable --now ufo-dap-zero"
