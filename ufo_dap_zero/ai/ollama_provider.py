"""Local Ollama vision provider (/api/generate)."""

from __future__ import annotations

import base64
from typing import Any, Dict

import requests

from ..config import OllamaConfig
from .base import SYSTEM_PROMPT, AIVerdict, VisionProvider, parse_verdict_json


class OllamaVisionProvider(VisionProvider):
    """Sends crop + context frame to a local/LAN Ollama server."""

    def __init__(self, cfg: OllamaConfig, timeout_sec: int = 20) -> None:
        self.cfg = cfg
        self.timeout_sec = timeout_sec
        self._endpoint = f"{cfg.base_url.rstrip('/')}/api/generate"

    @property
    def name(self) -> str:
        return f"ollama:{self.cfg.model}"

    def classify(
        self,
        crop_jpeg: bytes,
        full_jpeg: bytes,
        motion_context: Dict[str, Any],
    ) -> AIVerdict:
        prompt = (
            f"{SYSTEM_PROMPT}\n\n"
            f"Motion telemetry: duration={motion_context.get('duration_sec')}s, "
            f"velocity={motion_context.get('velocity_px_per_sec')} px/s, "
            f"area={motion_context.get('peak_area')} px^2.\n"
            "Image 1 is the zoomed crop; Image 2 is the full sky frame."
        )
        payload = {
            "model": self.cfg.model,
            "prompt": prompt,
            "images": [
                base64.b64encode(crop_jpeg).decode("ascii"),
                base64.b64encode(full_jpeg).decode("ascii"),
            ],
            "format": "json",
            "stream": False,
        }
        resp = requests.post(self._endpoint, json=payload, timeout=self.timeout_sec)
        resp.raise_for_status()
        body = resp.json()
        raw_text = body.get("response", "")
        return parse_verdict_json(raw_text, provider=self.name)
