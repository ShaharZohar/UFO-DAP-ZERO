"""Camera factory with auto-detection across CSI, USB, RTSP, and Video backends."""

from __future__ import annotations

from ..config import CameraConfig
from .base import CameraSource
from .csi_camera import CSICamera
from .rtsp_camera import RTSPCamera
from .usb_camera import USBCamera
from .video_camera import VideoFileCamera


def create_camera(cfg: CameraConfig) -> CameraSource:
    """Instantiate and open the configured CameraSource."""
    source = cfg.source.lower().strip()

    if source == "video":
        cam: CameraSource = VideoFileCamera(
            video_path=cfg.video_path,
            width=cfg.width,
            height=cfg.height,
            fps=cfg.fps,
            loop=cfg.loop_video,
        )
        if not cam.open():
            raise RuntimeError(f"Could not open video file: {cfg.video_path!r}")
        return cam

    if source == "rtsp":
        cam = RTSPCamera(url=cfg.rtsp_url, width=cfg.width, height=cfg.height, fps=cfg.fps)
        if not cam.open():
            raise RuntimeError(f"Could not connect to RTSP/MJPEG stream: {cfg.rtsp_url!r}")
        return cam

    if source == "csi":
        cam = CSICamera(width=cfg.width, height=cfg.height, fps=cfg.fps)
        if not cam.open():
            raise RuntimeError("CSI camera (picamera2/IMX219) unavailable.")
        return cam

    if source == "usb":
        cam = USBCamera(device=cfg.usb_device, width=cfg.width, height=cfg.height, fps=cfg.fps)
        if not cam.open():
            raise RuntimeError(f"No USB camera found (requested={cfg.usb_device!r}).")
        return cam

    if source == "auto":
        if cfg.video_path:
            cam = VideoFileCamera(
                video_path=cfg.video_path,
                width=cfg.width,
                height=cfg.height,
                fps=cfg.fps,
                loop=cfg.loop_video,
            )
            if cam.open():
                return cam

        if cfg.rtsp_url:
            cam = RTSPCamera(url=cfg.rtsp_url, width=cfg.width, height=cfg.height, fps=cfg.fps)
            if cam.open():
                return cam

        if CSICamera.is_available():
            cam = CSICamera(width=cfg.width, height=cfg.height, fps=cfg.fps)
            if cam.open():
                return cam

        cam = USBCamera(device=cfg.usb_device, width=cfg.width, height=cfg.height, fps=cfg.fps)
        if cam.open():
            return cam

        raise RuntimeError("Auto-detect failed: no CSI, USB, RTSP, or video camera available.")

    raise ValueError(f"Unsupported camera source: {cfg.source!r}")


__all__ = [
    "CameraSource",
    "CSICamera",
    "USBCamera",
    "RTSPCamera",
    "VideoFileCamera",
    "create_camera",
]
