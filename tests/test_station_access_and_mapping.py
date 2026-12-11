"""Проверки доступа станции и соответствия находки исходному кадру."""
import base64
import http.client
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from ground_station.gui.live_bridge import DroneBridge
from ground_station.gui.server import ReusableHTTPServer, make_handler
from ground_station.gui.uplink_relay import fetch_drone_snapshot
from pioneer_kit import drone_agent
from test_drone_agent_math import FakePioneer


class StationAccessTests(unittest.TestCase):
    def _start_server(self, *, simulator=False, **environment):
        patcher = patch.dict("os.environ", {"STATION_TOKEN": "", "RELAY_TOKEN": "", **environment})
        patcher.start()
        self.addCleanup(patcher.stop)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        bridge = Mock()
        bridge._map_lock = threading.Lock()
        bridge.live_map_items = [{"id": 1, "x_m": 2, "y_m": 3, "class": "bottle"}]
        bridge.command_drone.return_value = {"ok": True}
        bridge.ingest_relay_push.return_value = {"ok": True}
        server = ReusableHTTPServer(("127.0.0.1", 0), make_handler(
            Path(directory.name), bridge, public_simulator=simulator))
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server, bridge

    def _request(self, server, method, path, headers=None):
        connection = http.client.HTTPConnection(*server.server_address, timeout=2)
        try:
            connection.request(method, path, body=b"{}" if method == "POST" else None, headers=headers or {})
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def test_operator_and_relay_use_independent_credentials(self):
        server, bridge = self._start_server(STATION_TOKEN="test-operator", RELAY_TOKEN="test-relay")
        auth = base64.b64encode(b"operator:test-operator").decode("ascii")
        operator = {"Authorization": f"Basic {auth}"}
        self.assertEqual(self._request(server, "GET", "/")[0], 401)
        self.assertEqual(self._request(server, "GET", "/", operator)[0], 200)
        for headers in ({}, {"X-Relay-Token": "test-relay"}):
            self.assertEqual(self._request(server, "POST", "/api/drone/gimbal", headers)[0], 401)
        self.assertEqual(self._request(server, "POST", "/api/drone/gimbal", operator)[0], 200)
        self.assertEqual(self._request(server, "POST", "/api/relay/push", operator)[0], 403)
        self.assertEqual(self._request(server, "POST", "/api/relay/push", {"X-Relay-Token": "test-relay"})[0], 200)
        self.assertEqual(self._request(server, "POST", "/api/drone/gimbal",
                                       {**operator, "Origin": "https://example.test"})[0], 403)
        self.assertEqual(bridge.command_drone.call_count, 1)
        self.assertEqual(bridge.ingest_relay_push.call_count, 1)

    def test_public_simulator_rejects_station_operations(self):
        server, bridge = self._start_server(simulator=True, STATION_TOKEN="test-operator", RELAY_TOKEN="test-relay")
        external = {"Sec-Fetch-Site": "cross-site"}
        self.assertEqual(self._request(server, "GET", "/", external)[0], 200)
        self.assertEqual(self._request(server, "POST", "/api/drone/gimbal", external)[0], 403)
        self.assertEqual(self._request(server, "POST", "/api/drone/gimbal")[0], 200)
        for path in ("/api/drone/connect", "/api/sim/toggle", "/api/relay/push",
                     "/api/relay/client", "/api/vision/config", "/api/studio/extract"):
            self.assertEqual(self._request(server, "POST", path)[0], 403)
        bridge.toggle_simulator.assert_not_called()
        bridge.ingest_relay_push.assert_not_called()
        bridge.connect_effective_drone.assert_not_called()

    def test_map_export_requires_anchor_and_csv_stays_in_metres(self):
        server, _ = self._start_server()
        export_path = "/api/vision/export.geojson"
        self.assertEqual(self._request(server, "GET", "/map/export")[0], 200)
        self.assertEqual(self._request(server, "GET", export_path)[0], 400)
        status, response = self._request(server, "GET", export_path + "?lat=55&lon=37&heading=0")
        self.assertEqual(status, 200)
        feature = json.loads(response)["features"][0]
        longitude, latitude = feature["geometry"]["coordinates"]
        self.assertAlmostEqual(longitude, 37, places=3)
        self.assertAlmostEqual(latitude, 55, places=3)
        self.assertGreater(longitude, 37)
        self.assertGreater(latitude, 55)
        self.assertEqual(feature["properties"]["x_m"], 2)
        status, response = self._request(server, "GET", "/api/vision/export.csv")
        self.assertEqual(status, 200)
        self.assertIn(b"2.000,3.000", response)


class FrameMappingTests(unittest.TestCase):
    def test_snapshot_transports_only_its_own_pose(self):
        agent = drone_agent.DroneAgent(_drone=FakePioneer(), _start_threads=False)
        self.addCleanup(agent.close)
        captured_at = time.time()
        agent._latest_main_jpeg, agent._latest_main_pose = b"main", {"captured_at": captured_at, "yaw_deg": 10}
        agent._latest_opt_jpeg, agent._latest_opt_pose = b"opt", {"captured_at": captured_at, "yaw_deg": 20}
        server = drone_agent.ReusableHTTPServer(("127.0.0.1", 0), drone_agent.make_handler(agent))
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        for camera, yaw in (("main", 10), ("opt", 20)):
            image, status, pose = fetch_drone_snapshot(*server.server_address, f"/snapshot/{camera}.jpg", 2)
            self.assertEqual(status, 200)
            self.assertEqual(image, camera.encode("ascii"))
            self.assertEqual(pose["yaw_deg"], yaw)

    def test_pin_uses_inferred_image_and_pose_after_input_advances(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(DroneBridge, "ensure_vision_running"):
                bridge = DroneBridge(Path(directory), simulator_only=True)
            self.addCleanup(bridge.close)
            bridge.auto_pin = False
            bridge.yolo_target = "opt"
            bridge._vision_running = bridge._stream_connected = bridge._opt_connected = True
            bridge._capture_source = "SIM 3D"
            bridge._raw_opt_bgr = np.full((100, 100, 3), 220, dtype=np.uint8)
            pose = {"nose_position": [0.4, -0.5, 1.0], "dist_m": 1.0, "yaw_deg": 0.0,
                    "gimbal_deg": 10.0, "nav_status": "OK", "fly_state": "IN_SKY"}
            bridge._frame_metadata["opt"] = pose, time.monotonic()

            def predict(image, camera):
                self.assertEqual(camera, "opt")
                bridge._raw_opt_bgr = np.zeros_like(image)
                bridge._frame_metadata["opt"] = {**pose, "nose_position": [1, 1, 1]}, time.monotonic()
                bridge._vision_running = False
                return [{"class": "bottle", "conf": 0.9, "bbox": [40, 40, 60, 60]}], 20

            with patch.object(bridge, "_predict_single_frame", side_effect=predict):
                bridge._yolo_loop()
            result = bridge.capture_and_pin_detections(camera="opt")
            self.assertTrue(result["ok"])
            item = bridge.live_map_items[0]
            self.assertAlmostEqual(item["x_m"], -0.5, places=2)
            self.assertAlmostEqual(item["y_m"], 0.4, places=2)
            crop = cv2.imread(str(Path(directory) / "live_session/crops/live_001.jpg"))
            self.assertGreater(crop.mean(), 200)
