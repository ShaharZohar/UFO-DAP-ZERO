"""Cloud Vision API provider (OpenAI-compatible and Gemini REST endpoints)."""

from __future__ import annotations

import base64
import os
from typing import Any, Dict

import requests

from ..config import CloudAIConfig
from .base import SYSTEM_PROMPT, AIVerdict, VisionProvider, parse_verdict_json


class CloudVisionProvider(VisionProvider):
    """Supports OpenAI-compatible /chat/completions and Gemini generateContent APIs."""

    def __init__(
        self,
        cfg: CloudAIConfig,
        provider_type: str = "openai_compatible",
        timeout_sec: int = 20,
    ) -> None:
        self.cfg = cfg
        self.provider_type = provider_type.lower().strip()
        self.timeout_sec = timeout_sec

    @property
    def name(self) -> str:
        return f"{self.provider_type}:{self.cfg.model}"

    def _get_api_key(self) -> str:
        key = os.environ.get(self.cfg.api_key_env, "").strip()
        if not key:
            raise RuntimeError(f"Missing API key in env var {self.cfg.api_key_env}")
        return key

    def classify(
        self,
        crop_jpeg: bytes,
        full_jpeg: bytes,
        motion_context: Dict[str, Any],
    ) -> AIVerdict:
        api_key = self._get_api_key()
        crop_b64 = base64.b64encode(crop_jpeg).decode("ascii")
        full_b64 = base64.b64encode(full_jpeg).decode("ascii")
        user_text = (
            f"Motion telemetry: duration={motion_context.get('duration_sec')}s, "
            f"velocity={motion_context.get('velocity_px_per_sec')} px/s, "
            f"area={motion_context.get('peak_area')} px^2. "
            "Image 1 is the zoomed crop; Image 2 is the full sky frame."
        )

        if self.provider_type == "gemini":
            return self._call_gemini(api_key, crop_b64, full_b64, user_text)
        return self._call_openai_compatible(api_key, crop_b64, full_b64, user_text)

    def _call_openai_compatible(
        self,
        api_key: str,
        crop_b64: str,
        full_b64: str,
        user_text: str,
    ) -> AIVerdict:
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.cfg.model,
            "response_format": {"type": "json_object"},
            "max_tokens": 200,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_text},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{crop_b64}"},
                        },
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{full_b64}"},
                        },
                    ],
                },
            ],
        }
        resp = requests.post(
            self.cfg.endpoint_url, headers=headers, json=payload, timeout=self.timeout_sec
        )
        resp.raise_for_status()
        body = resp.json()
        raw_text = body["choices"][0]["message"]["content"]
        return parse_verdict_json(raw_text, provider=self.name)

    def _call_gemini(
        self,
        api_key: str,
        crop_b64: str,
        full_b64: str,
        user_text: str,
    ) -> AIVerdict:
        url = self.cfg.endpoint_url
        if "{model}" in url:
            url = url.format(model=self.cfg.model)
        if not url or "openai.com" in url:
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{self.cfg.model}:generateContent"
            )
        headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
        payload = {
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [
                {
                    "parts": [
                        {"text": user_text},
                        {"inlineData": {"mimeType": "image/jpeg", "data": crop_b64}},
                        {"inlineData": {"mimeType": "image/jpeg", "data": full_b64}},
                    ]
                }
            ],
            "generationConfig": {"responseMimeType": "application/json"},
        }
        resp = requests.post(url, headers=headers, json=payload, timeout=self.timeout_sec)
        resp.raise_for_status()
        body = resp.json()
        raw_text = body["candidates"][0]["content"]["parts"][0]["text"]
        return parse_verdict_json(raw_text, provider=self.name)
