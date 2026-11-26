"""Base VisionProvider interface and strict JSON verdict parser."""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from typing import Any, Dict

ALLOWED_CLASSIFICATIONS = frozenset(
    {"aircraft", "bird", "insect", "cloud", "satellite", "unidentified"}
)

SYSTEM_PROMPT = (
    "You are an automated sky-monitoring vision classifier. "
    "You are given two images: (1) a zoomed-in crop of a moving object in the sky, "
    "and (2) the full context frame. "
    "Classify the object and respond ONLY with valid JSON matching this exact schema:\n"
    '{"classification": "aircraft | bird | insect | cloud | satellite | unidentified", '
    '"confidence": 0.0, "description": "short summary", "is_anomaly": false}\n'
    "Rules:\n"
    "- classification must be one of: aircraft, bird, insect, cloud, satellite, unidentified\n"
    "- confidence must be a float between 0.0 and 1.0\n"
    "- description must be under 140 characters\n"
    "- is_anomaly should be true only for unidentified or unusual aerial phenomena"
)


def format_motion_and_flights(motion_context: Dict[str, Any]) -> str:
    """Build concise motion + nearby ADS-B flight context for Vision AI."""
    base = (
        f"Motion telemetry: duration={motion_context.get('duration_sec')}s, "
        f"velocity={motion_context.get('velocity_px_per_sec')} px/s, "
        f"area={motion_context.get('peak_area_px2', motion_context.get('peak_area'))} px^2."
    )
    flights = motion_context.get("nearby_flights")
    if flights is None:
        return base
    if not flights:
        return f"{base}\nNearby ADS-B flights: None reported within radar radius."
    lines = [
        f"{f.get('callsign', '?')} ({f.get('distance_km', '?')}km, "
        f"{f.get('altitude_ft', '?')}ft, {f.get('speed_kts', '?')}kt)"
        for f in flights[:5]
    ]
    return f"{base}\nNearby ADS-B flights: {'; '.join(lines)}. Consider if object matches a known flight."


@dataclass
class AIVerdict:
    """Validated AI classification result."""

    classification: str
    confidence: float
    description: str
    is_anomaly: bool
    status: str = "classified"  # classified | pending_ai | disabled
    provider: str = ""
    error: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def pending_verdict(provider: str = "", error: str = "") -> AIVerdict:
    """Return a fallback verdict when offline or AI endpoint fails."""
    return AIVerdict(
        classification="unidentified",
        confidence=0.0,
        description="Pending AI classification",
        is_anomaly=False,
        status="pending_ai",
        provider=provider,
        error=error[:200] if error else "",
    )


def parse_verdict_json(raw_text: str, provider: str = "") -> AIVerdict:
    """Extract and strictly validate JSON verdict from model output."""
    text = raw_text.strip()
    # Strip markdown code fences if present
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence_match:
        text = fence_match.group(1)
    else:
        brace_match = re.search(r"\{.*\}", text, re.DOTALL)
        if brace_match:
            text = brace_match.group(0)

    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("AI response JSON is not an object")

    classification = str(data.get("classification", "unidentified")).lower().strip()
    if classification not in ALLOWED_CLASSIFICATIONS:
        classification = "unidentified"

    confidence = float(data.get("confidence", 0.0))
    confidence = max(0.0, min(1.0, round(confidence, 3)))

    description = str(data.get("description", "")).strip()[:160]
    if not description:
        description = f"Detected {classification}"

    raw_anomaly = data.get("is_anomaly", False)
    if isinstance(raw_anomaly, str):
        is_anomaly = raw_anomaly.lower().strip() in {"true", "1", "yes"}
    else:
        is_anomaly = bool(raw_anomaly)

    return AIVerdict(
        classification=classification,
        confidence=confidence,
        description=description,
        is_anomaly=is_anomaly,
        status="classified",
        provider=provider,
    )


class VisionProvider(ABC):
    """Abstract base class for vision classification backends."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Short provider identifier."""

    @abstractmethod
    def classify(
        self,
        crop_jpeg: bytes,
        full_jpeg: bytes,
        motion_context: Dict[str, Any],
    ) -> AIVerdict:
        """Classify a sky event given crop and full-frame JPEGs."""
