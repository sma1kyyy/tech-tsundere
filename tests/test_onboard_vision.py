"""Offline mapping contract: calibrated projection, stale-pose rejection and persistence."""

from __future__ import annotations

import json
import http.client
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from pioneer_kit.onboard_vision import NadirCalibration, OnboardVision
from pioneer_kit.drone_agent import DroneAgent, ReusableHTTPServer, make_handler
from tests.test_drone_agent_math import FakePioneer


class Scalar:
    def __init__(self, value):
        self.value = value

    def item(self):
        return self.value


class Coordinates:
    def __init__(self, values):
        self.values = values

    def tolist(self):
        return self.values


class Box:
    cls = [Scalar(0)]
    conf = [Scalar(0.86)]

    def __init__(self, xyxy):
        self.xyxy = [Coordinates(xyxy)]


class Model:
    def predict(self, **kwargs):
        return [type("Result", (), {"names": {0: "plastic"},
                                    "boxes": [Box([55, 45, 65, 55])]})()]


class FakeFrame:
    shape = (100, 100, 3)


class TestOnboardVision(unittest.TestCase):
    def setUp(self):
        self.cal = NadirCalibration(100, 100, 100, 100, 50, 50, -1, 1)
        self.pose = {"position": [10, 20, 1], "yaw_deg": 0, "dist_m": 2,
                     "nav_status": "OK", "fly_state": "IN_SKY", "time": time.time()}

    def test_orientation_and_yaw_change_local_map_coordinates(self):
        self.assertEqual(self.cal.project(60, 40, self.pose, 100, 100), (10.2, 19.8))
        self.pose["yaw_deg"] = 90
        self.assertEqual(self.cal.project(60, 40, self.pose, 100, 100), (10.2, 20.2))

    def test_stale_or_missing_navigation_never_creates_map_point(self):
        self.pose["time"] -= 2
        self.assertIsNone(self.cal.project(60, 40, self.pose, 100, 100))
        self.pose["time"] = time.time()
        self.pose["nav_status"] = "NO_DATA"
        self.assertIsNone(self.cal.project(60, 40, self.pose, 100, 100))
        self.pose["nav_status"] = "OK"
        self.pose["fly_state"] = "ON_LAND"
        self.assertIsNone(self.cal.project(60, 40, self.pose, 100, 100))

    def test_local_model_detection_is_merged_and_saved_without_network(self):
        with tempfile.TemporaryDirectory() as temp:
            weights = Path(temp) / "trash.rknn"
            weights.write_bytes(b"model placeholder for injected detector")
            vision = OnboardVision(weights, self.cal, Path(temp) / "out",
                                   lambda seq, timeout: (None, seq, {}),
                                   model=Model(), decoder=lambda jpg: FakeFrame())
            self.assertEqual(vision.process(b"frame", self.pose), 1)
            self.assertEqual(vision.process(b"frame", self.pose), 1)
            payload = json.loads((Path(temp) / "out" / "detections.local.json").read_text())
            self.assertEqual(len(payload["items"]), 1)
            self.assertEqual(payload["items"][0]["observations"], 2)
            self.assertEqual((payload["items"][0]["x_m"], payload["items"][0]["y_m"]), (10.0, 19.8))
            self.assertFalse(payload["metadata"]["georeferenced"])
            vision.begin_sortie()
            self.assertEqual(vision.status()["items"], 0)
            self.assertEqual(vision.process(b"frame", self.pose), 1)
            self.assertEqual(len(list((Path(temp) / "out").glob("sortie_*/detections.local.json"))), 1)

    def test_pose_is_validated_at_capture_even_when_inference_is_slow(self):
        captured_at = self.pose["time"] + 0.1
        self.pose["captured_at"] = captured_at
        with tempfile.TemporaryDirectory() as temp:
            weights = Path(temp) / "trash.rknn"
            weights.touch()
            vision = OnboardVision(weights, self.cal, Path(temp) / "out",
                                   lambda seq, timeout: (None, seq, {}),
                                   model=Model(), decoder=lambda jpg: FakeFrame())
            with patch("pioneer_kit.onboard_vision.time.time", return_value=captured_at + 2.0):
                self.assertEqual(vision.process(b"frame", self.pose), 1)
            self.pose["time"] -= 1.0
            with self.assertRaisesRegex(ValueError, "Fresh position"):
                vision.process(b"frame", self.pose)

    def test_calibration_orientation_is_required(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "opt.json"
            path.write_text(json.dumps({"image_width": 100, "image_height": 100,
                                        "fx": 100, "fy": 100, "cx": 50, "cy": 50}))
            with self.assertRaisesRegex(ValueError, "forward_sign"):
                NadirCalibration.load(path)

    def test_onboard_control_token_blocks_unauthorized_commands(self):
        agent = DroneAgent(_drone=FakePioneer(), _start_threads=False,
                           control_token="a" * 40)
        server = ReusableHTTPServer(("127.0.0.1", 0), make_handler(agent))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for token, expected in ((None, 401), ("Bearer " + "a" * 40, 200)):
                headers = {"Content-Type": "application/json"}
                if token:
                    headers["Authorization"] = token
                conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=2)
                conn.request("POST", "/gimbal", body='{"angle": 10}', headers=headers)
                response = conn.getresponse()
                self.assertEqual(response.status, expected)
                response.read()
                conn.close()
        finally:
            server.shutdown()
            server.server_close()
            agent.close()

    def test_agent_serves_map_generated_onboard(self):
        with tempfile.TemporaryDirectory() as temp:
            weights = Path(temp) / "trash.rknn"
            weights.write_bytes(b"model placeholder for injected detector")
            agent = DroneAgent(_drone=FakePioneer(), _start_threads=False)
            agent.onboard_vision = OnboardVision(
                weights, self.cal, Path(temp) / "out",
                lambda seq, timeout: (None, seq, {}),
                model=Model(), decoder=lambda jpg: FakeFrame(),
            )
            agent.onboard_vision.process(b"frame", self.pose)
            server = ReusableHTTPServer(("127.0.0.1", 0), make_handler(agent))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=2)
                conn.request("GET", "/vision/map.geojson")
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                payload = json.loads(response.read())
                self.assertEqual(len(payload["features"]), 1)
                self.assertIsNone(payload["features"][0]["geometry"])
                conn.request("GET", "/vision/map.json")
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(json.loads(response.read())["items"][0]["x_m"], 10.0)
                self.assertEqual(payload["metadata"]["coordinate_frame"], "autopilot_local_flu_m")
                conn.close()
            finally:
                server.shutdown()
                server.server_close()
                agent.close()


if __name__ == "__main__":
    unittest.main()
