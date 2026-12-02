"""Unit tests for camera backends and create_camera factory."""

from __future__ import annotations

import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np

from ufo_dap_zero.camera import (
    CSICamera,
    RTSPCamera,
    USBCamera,
    VideoFileCamera,
    create_camera,
)
from ufo_dap_zero.camera.base import CameraSource
from ufo_dap_zero.config import CameraConfig


class _DummyCamera(CameraSource):
    def __init__(self, should_open: bool = True, fps: int = 0) -> None:
        super().__init__(width=320, height=240, fps=fps)
        self._should_open = should_open
        self.released = False

    @property
    def name(self) -> str:
        return "DUMMY"

    def open(self) -> bool:
        return self._should_open

    def read(self):
        return False, None

    def release(self) -> None:
        self.released = True


class TestCameraBase(unittest.TestCase):
    def test_fps_clamped_and_context_manager(self) -> None:
        cam = _DummyCamera(should_open=True, fps=0)
        self.assertEqual(cam.fps, 1)
        with cam as entered:
            self.assertIs(entered, cam)
            self.assertFalse(cam.released)
        self.assertTrue(cam.released)

    def test_context_manager_raises_when_open_fails(self) -> None:
        cam = _DummyCamera(should_open=False)
        with self.assertRaises(RuntimeError):
            with cam:
                pass


class TestVideoFileCamera(unittest.TestCase):
    def test_missing_file_returns_false(self) -> None:
        cam = VideoFileCamera("/nonexistent/video.mp4")
        self.assertFalse(cam.open())
        self.assertEqual(cam.read(), (False, None))
        self.assertEqual(cam.name, "FILE:video.mp4")

    def test_open_read_loop_and_resize(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vid_path = Path(tmp) / "clip.mp4"
            vid_path.write_bytes(b"fake")

            small_frame = np.zeros((100, 120, 3), dtype=np.uint8)
            mock_cap = MagicMock()
            mock_cap.isOpened.return_value = True
            mock_cap.read.side_effect = [
                (True, small_frame),
                (False, None),
                (True, small_frame),
            ]

            with patch("ufo_dap_zero.camera.video_camera.cv2.VideoCapture", return_value=mock_cap):
                cam = VideoFileCamera(str(vid_path), width=320, height=240, fps=100, loop=True)
                self.assertTrue(cam.open())
                ok1, f1 = cam.read()
                self.assertTrue(ok1)
                self.assertEqual(f1.shape, (240, 320, 3))

                # Second read hits EOF, rewinds and reads looped frame
                ok2, f2 = cam.read()
                self.assertTrue(ok2)
                self.assertEqual(f2.shape, (240, 320, 3))
                mock_cap.set.assert_called_once()
                cam.release()
                mock_cap.release.assert_called_once()

    def test_non_loop_returns_false_on_eof(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vid_path = Path(tmp) / "clip.mp4"
            vid_path.write_bytes(b"fake")
            mock_cap = MagicMock()
            mock_cap.isOpened.return_value = True
            mock_cap.read.return_value = (False, None)

            with patch("ufo_dap_zero.camera.video_camera.cv2.VideoCapture", return_value=mock_cap):
                cam = VideoFileCamera(str(vid_path), loop=False)
                self.assertTrue(cam.open())
                self.assertEqual(cam.read(), (False, None))
                cam.release()


class TestUSBCamera(unittest.TestCase):
    def test_candidate_devices(self) -> None:
        self.assertEqual(USBCamera(device="2")._candidate_devices(), [2])
        self.assertEqual(USBCamera(device=1)._candidate_devices(), [1])
        self.assertEqual(USBCamera(device="/dev/video3")._candidate_devices(), ["/dev/video3"])
        with patch("ufo_dap_zero.camera.usb_camera.glob.glob", return_value=[]):
            self.assertEqual(USBCamera(device="auto")._candidate_devices(), [0, 1, 2])
        with patch("ufo_dap_zero.camera.usb_camera.glob.glob", return_value=["/dev/video1", "/dev/video0"]):
            self.assertEqual(USBCamera(device="auto")._candidate_devices(), ["/dev/video0", "/dev/video1"])

    def test_open_read_and_release(self) -> None:
        frame = np.zeros((120, 160, 3), dtype=np.uint8)
        mock_cap = MagicMock()
        mock_cap.isOpened.return_value = True
        mock_cap.read.return_value = (True, frame)

        with patch("ufo_dap_zero.camera.usb_camera.cv2.VideoCapture", return_value=mock_cap):
            cam = USBCamera(device=0, width=320, height=240, fps=8)
            self.assertTrue(cam.open())
            self.assertEqual(cam.name, "USB:0 (320x240)")
            ok, out = cam.read()
            self.assertTrue(ok)
            self.assertEqual(out.shape, (240, 320, 3))
            cam.release()
            mock_cap.release.assert_called_once()
            self.assertEqual(cam.read(), (False, None))


class TestRTSPCamera(unittest.TestCase):
    def test_name_redacts_credentials_and_empty_url_fails(self) -> None:
        cam = RTSPCamera("rtsp://admin:secret@192.168.1.50:8554/stream")
        self.assertNotIn("secret", cam.name)
        self.assertTrue(cam.name.startswith("NET:192.168.1.50"))
        self.assertFalse(RTSPCamera("").open())

    def test_read_failure_releases_and_reconnects(self) -> None:
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        cap1 = MagicMock()
        cap1.isOpened.return_value = True
        cap1.read.return_value = (False, None)

        cap2 = MagicMock()
        cap2.isOpened.return_value = True
        cap2.read.return_value = (True, frame)

        with patch("ufo_dap_zero.camera.rtsp_camera.cv2.VideoCapture", side_effect=[cap1, cap2]), \
             patch("ufo_dap_zero.camera.rtsp_camera.time.sleep"):
            cam = RTSPCamera("rtsp://192.168.1.50/stream", reconnect_delay_sec=0.01)
            self.assertTrue(cam.open())
            self.assertEqual(cam.read(), (False, None))
            cap1.release.assert_called_once()
            ok, out = cam.read()
            self.assertTrue(ok)
            self.assertEqual(out.shape, (480, 640, 3))
            cam.release()


class TestCSICamera(unittest.TestCase):
    def test_is_available_false_without_picamera2(self) -> None:
        with patch.dict(sys.modules, {"picamera2": None}):
            self.assertFalse(CSICamera.is_available())

    def test_open_read_release_with_mock_picamera2(self) -> None:
        fake_mod = types.ModuleType("picamera2")
        mock_instance = MagicMock()
        mock_instance.capture_array.return_value = np.zeros((480, 640, 3), dtype=np.uint8)
        mock_cls = MagicMock(return_value=mock_instance)
        mock_cls.global_camera_info.return_value = [{"Model": "imx219"}]
        fake_mod.Picamera2 = mock_cls  # type: ignore[attr-defined]

        with patch.dict(sys.modules, {"picamera2": fake_mod}):
            self.assertTrue(CSICamera.is_available())
            cam = CSICamera(width=640, height=480, fps=8)
            self.assertEqual(cam.name, "CSI:IMX219 (640x480)")
            self.assertTrue(cam.open())
            ok, frame = cam.read()
            self.assertTrue(ok)
            self.assertEqual(frame.shape, (480, 640, 3))
            cam.release()
            mock_instance.stop.assert_called_once()
            mock_instance.close.assert_called_once()


class TestCreateCamera(unittest.TestCase):
    def test_unsupported_source_raises_value_error(self) -> None:
        with self.assertRaises(ValueError):
            create_camera(CameraConfig(source="firewire"))

    def test_explicit_sources_and_errors(self) -> None:
        mock_cam = MagicMock()
        mock_cam.open.return_value = True
        with patch("ufo_dap_zero.camera.VideoFileCamera", return_value=mock_cam):
            self.assertIs(create_camera(CameraConfig(source="video", video_path="a.mp4")), mock_cam)
        with patch("ufo_dap_zero.camera.RTSPCamera", return_value=mock_cam):
            self.assertIs(create_camera(CameraConfig(source="rtsp", rtsp_url="rtsp://x")), mock_cam)
        with patch("ufo_dap_zero.camera.CSICamera", return_value=mock_cam):
            self.assertIs(create_camera(CameraConfig(source="csi")), mock_cam)
        with patch("ufo_dap_zero.camera.USBCamera", return_value=mock_cam):
            self.assertIs(create_camera(CameraConfig(source="usb")), mock_cam)

        bad_cam = MagicMock()
        bad_cam.open.return_value = False
        with patch("ufo_dap_zero.camera.VideoFileCamera", return_value=bad_cam):
            with self.assertRaises(RuntimeError):
                create_camera(CameraConfig(source="video", video_path="missing.mp4"))

    def test_auto_fallback_to_usb_and_all_fail(self) -> None:
        usb_cam = MagicMock()
        usb_cam.open.return_value = True
        with patch("ufo_dap_zero.camera.CSICamera.is_available", return_value=False), \
             patch("ufo_dap_zero.camera.USBCamera", return_value=usb_cam):
            self.assertIs(create_camera(CameraConfig(source="auto")), usb_cam)

        usb_cam.open.return_value = False
        with patch("ufo_dap_zero.camera.CSICamera.is_available", return_value=False), \
             patch("ufo_dap_zero.camera.USBCamera", return_value=usb_cam):
            with self.assertRaises(RuntimeError):
                create_camera(CameraConfig(source="auto"))


if __name__ == "__main__":
    unittest.main()
