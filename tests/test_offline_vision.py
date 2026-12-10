"""Regression coverage for offline inference setup and live geolocation."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ground_station.gui.live_bridge import DroneBridge
from ground_station.vision.detect_mosaic import build_parser, camera_for, frame_pose
from ground_station.vision.local_models import available_models, is_coco, load_model


class OfflineModelsTest(unittest.TestCase):
    def test_only_installed_models_are_offered(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("best.pt", "yolo26n.pt", "test.txt"):
                (root / name).touch()
            (root / "empty_openvino_model").mkdir()
            self.assertEqual(available_models(root), ["best.pt", "yolo26n.pt"])
            with patch.dict("sys.modules", {"ultralytics": None}):
                with self.assertRaises(FileNotFoundError):
                    load_model(root / "absent.pt")

    def test_custom_model_classes_survive(self):
        self.assertFalse(is_coco({0: "bottle", 1: "bag"}))

    def test_archived_frame_pose(self):
        args = build_parser().parse_args([])
        frame = {"target_room_m": [0.2, 0.5, 1], "nose_target_m": [0.2, -0.5, 1],
                 "yaw_relative_deg": 90, "gimbal_deg": 10}
        self.assertEqual(frame_pose(frame, args), (-0.5, 0.2, 1.0))
        frame["position_room_m"] = [0.4, -0.1, 1.1]
        self.assertEqual(frame_pose(frame, args), (0.4, -0.1, 1.1))
        cam = camera_for(80, 80, args, frame)
        self.assertEqual((cam.forward_deg, cam.gimbal_deg), (180, 10))
        self.assertEqual(camera_for(80, 80, args, frame, optical=True).gimbal_deg, -90)


class PinSampleTest(unittest.TestCase):
    def setUp(self):
        try:
            import cv2
            import numpy as np
        except ImportError:
            self.skipTest("Test requires OpenCV and NumPy")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bridge = DroneBridge(self.root)
        self.addCleanup(self.bridge.close)
        self.frame = np.ones((100, 100, 3), dtype=np.uint8) * 180
        self.dets = [{"class": "bottle", "conf": 0.9, "bbox": [40, 20, 60, 30], "source": "yolo"}]
        self.pose = {"nose_position": [0.1, 0.2, 1.0], "yaw_deg": 100.0,
                     "yaw0_deg": 10.0, "dist_m": 1.0, "gimbal_deg": -80.0}
        self.bridge._frame_source = "LIVE"
        self.bridge._main_connected = True
        self.bridge._pin_samples["main"] = (self.frame, self.dets, self.pose, "LIVE", 1.0)

    def test_pin_uses_inferred_image_and_pose_and_restores_map(self):
        b = self.bridge
        with patch.object(b, "_fast_cached_drone_status", side_effect=AssertionError("pose must match the frame")):
            item = b.capture_and_pin_detections(camera="main")["items"][0]
        self.assertLess(item["x_m"], 0.2)
        self.assertAlmostEqual(item["y_m"], 0.1)
        self.assertEqual(item["source"], "yolo")
        self.assertTrue((self.root / item["crop_url"].removeprefix("/files/")).is_file())
        b.sim_enabled = True
        self.assertEqual(b.live_map_items, [])
        self.assertFalse(b.capture_and_pin_detections(camera="main")["ok"])
        b.clear_live_map()
        self.assertEqual(json.loads((self.root/"live_simulator/detections.json").read_text())["items"], [])
        restarted = DroneBridge(self.root)
        self.addCleanup(restarted.close)
        self.assertEqual(restarted.live_map_items, [item])
        restarted.clear_live_map()
        self.assertEqual(json.loads((self.root/"live_session/detections.json").read_text())["items"], [])

    def test_missing_telemetry_does_not_invent_coordinates(self):
        self.bridge._pin_samples["main"] = (self.frame, self.dets, None, "LIVE", 0.0)
        self.assertFalse(self.bridge.capture_and_pin_detections(camera="main")["ok"])
        self.assertEqual(self.bridge.live_map_items, [])


if __name__ == "__main__":
    unittest.main()
