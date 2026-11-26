"""Configuration dataclasses and YAML loader for UFO-DAP-ZERO."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml


@dataclass
class CameraConfig:
    source: str = "auto"
    usb_device: str | int = "auto"
    rtsp_url: str = ""
    video_path: str = ""
    loop_video: bool = True
    width: int = 640
    height: int = 480
    fps: int = 8


@dataclass
class DetectorConfig:
    method: str = "absdiff"
    process_scale: float = 0.5
    sky_mask_bottom_pct: int = 20
    blur_kernel: int = 5
    threshold: int = 25
    min_brightness_delta: int = 15
    min_area: int = 25
    max_area: int = 12000
    persistence_frames: int = 3
    max_lost_frames: int = 4
    cooldown_sec: float = 1.5


@dataclass
class OllamaConfig:
    base_url: str = "http://127.0.0.1:11434"
    model: str = "llava"


@dataclass
class CloudAIConfig:
    endpoint_url: str = "https://api.openai.com/v1/chat/completions"
    api_key_env: str = "UFO_AI_API_KEY"
    model: str = "gpt-4o-mini"


@dataclass
class AIConfig:
    enabled: bool = True
    provider: str = "ollama"
    timeout_sec: int = 20
    max_queue_size: int = 8
    ollama: OllamaConfig = field(default_factory=OllamaConfig)
    cloud: CloudAIConfig = field(default_factory=CloudAIConfig)


@dataclass
class SensorHooksConfig:
    adsb_enabled: bool = False
    imu_enabled: bool = False
    magnetometer_enabled: bool = False


@dataclass
class LocationConfig:
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    radius_km: int = 50
    source: str = "manual"  # manual | ip | gps
    label: str = ""


@dataclass
class LoggingConfig:
    base_dir: str = "logs"
    min_free_mb: int = 500
    jpeg_quality: int = 85
    crop_padding_px: int = 24
    sensor_hooks: SensorHooksConfig = field(default_factory=SensorHooksConfig)


@dataclass
class UIConfig:
    tui_enabled: bool = True
    tui_refresh_hz: int = 2
    web_enabled: bool = False
    web_host: str = "0.0.0.0"
    web_port: int = 8080


@dataclass
class AppConfig:
    camera: CameraConfig = field(default_factory=CameraConfig)
    detector: DetectorConfig = field(default_factory=DetectorConfig)
    ai: AIConfig = field(default_factory=AIConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    ui: UIConfig = field(default_factory=UIConfig)
    location: LocationConfig = field(default_factory=LocationConfig)


def _merge_dataclass(cls: type, data: dict[str, Any] | None) -> Any:
    """Instantiate a dataclass from a dict, ignoring unknown keys."""
    if not data:
        return cls()
    valid = {f.name for f in cls.__dataclass_fields__.values()}  # type: ignore[attr-defined]
    filtered = {k: v for k, v in data.items() if k in valid}
    return cls(**filtered)


def load_config(path: str | Path | None = None) -> AppConfig:
    """Load AppConfig from a YAML file, falling back to defaults."""
    if path is None:
        return AppConfig()
    cfg_path = Path(path)
    if not cfg_path.exists():
        return AppConfig()

    with cfg_path.open("r", encoding="utf-8") as f:
        raw: dict[str, Any] = yaml.safe_load(f) or {}

    ai_raw = dict(raw.get("ai") or {})
    ollama_cfg = _merge_dataclass(OllamaConfig, ai_raw.pop("ollama", None))
    cloud_cfg = _merge_dataclass(CloudAIConfig, ai_raw.pop("cloud", None))
    ai_cfg = _merge_dataclass(AIConfig, ai_raw)
    ai_cfg.ollama = ollama_cfg
    ai_cfg.cloud = cloud_cfg

    log_raw = dict(raw.get("logging") or {})
    hooks_cfg = _merge_dataclass(SensorHooksConfig, log_raw.pop("sensor_hooks", None))
    log_cfg = _merge_dataclass(LoggingConfig, log_raw)
    log_cfg.sensor_hooks = hooks_cfg

    return AppConfig(
        camera=_merge_dataclass(CameraConfig, raw.get("camera")),
        detector=_merge_dataclass(DetectorConfig, raw.get("detector")),
        ai=ai_cfg,
        logging=log_cfg,
        ui=_merge_dataclass(UIConfig, raw.get("ui")),
        location=_merge_dataclass(LocationConfig, raw.get("location")),
    )


def save_config(cfg: AppConfig, path: str | Path) -> None:
    """Persist AppConfig back to YAML."""
    cfg_path = Path(path)
    cfg_path.write_text(yaml.safe_dump(asdict(cfg), sort_keys=False), encoding="utf-8")
