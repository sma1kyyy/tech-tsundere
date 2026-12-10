"""Flight and simulator regressions. All hardware calls use FakePioneer."""
import math
from pathlib import Path
import tempfile
import time
import unittest
from unittest import mock

from ground_station.gui.live_bridge import DroneBridge
from ground_station.gui.sim_engine import PioneerSimulator, SIM_TRASH_OBJECTS
from ground_station.mapping.mapper import CameraModel
from pioneer_kit import drone_agent as da
from test_drone_agent_math import FakePioneer


class FlightControlTests(unittest.TestCase):
    def test_stop_after_arm_cancels_takeoff_on_both_paths(self):
        for mode in ("manual", "survey"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as outbox:
                drone = FakePioneer()
                agent = da.DroneAgent(_drone=drone, _start_threads=False)
                arm = drone.arm

                def arm_then_stop(**kwargs):
                    result = arm(**kwargs)
                    agent.stop_and_land()
                    return result

                with mock.patch.object(drone, "arm", arm_then_stop), mock.patch.object(da, "OUTBOX", Path(outbox)):
                    if mode == "manual":
                        agent.manual_takeoff()
                        worker = agent._manual_thread
                    else:
                        agent.start_mission([{"fwd": 0.0, "right": 0.0}])
                        worker = agent.mission_thread
                    worker.join(3.0)
                    self.assertFalse(worker.is_alive())
                    self.assertEqual(drone.takeoff_calls, 0)
                    self.assertEqual(drone.get_fly_state(), "ON_LAND")

    def test_navigation_error_during_descent_still_sends_land(self):
        drone = FakePioneer(fly_state="IN_SKY")
        agent = da.DroneAgent(_drone=drone, _start_threads=False)
        with mock.patch.object(drone, "get_nav_status_lps", side_effect=TimeoutError()):
            agent._soft_land()
        self.assertEqual(drone.land_calls, 1)
        self.assertFalse(drone.disarmed_in_sky)

    def test_simulator_stop_and_concurrent_commands(self):
        sim = PioneerSimulator()
        try:
            self.assertTrue(sim.start_mission([{"fwd": 0.5}])["ok"])
            self.assertFalse(sim.takeoff_hover()["ok"])
            self.assertFalse(sim.start_mission([{"right": 0.5}])["ok"])
            self.assertFalse(sim.nudge(fwd_m=0.1)["ok"])
            self.assertTrue(sim.stop_and_land()["ok"])
            self.assertTrue(sim.stop_and_land()["ok"])
            deadline = time.monotonic() + 4
            while sim.fly_state != "ON_LAND" and time.monotonic() < deadline:
                time.sleep(0.03)
            self.assertEqual(sim.fly_state, "ON_LAND")
            self.assertEqual(sim.zones_done, 0)
            self.assertFalse(sim.mission_active)
        finally:
            sim._running = False

    def test_simulator_keeps_both_cameras_in_the_same_map_after_turn(self):
        sim = PioneerSimulator()
        # Freeze the virtual camera at a known pose for reversible projections.
        sim._running = False
        time.sleep(0.06)
        sim.fwd_m, sim.right_m, sim.z_m = 0.17, 0.02, 1.4
        sim.yaw_deg = 60.0
        for name, fov in (("main", 70.), ("opt", 84.)):
            method = sim.render_main_frame if name == "main" else sim.render_opt_frame
            frame, detections = method()
            model = CameraModel.from_fov(frame.shape[1], frame.shape[0], fov, -80., 150.)
            self.assertGreater(len(detections), 2)
            for det in detections:
                x1, y1, x2, y2 = det["bbox"]
                xy = model.pixel_to_room((x1 + x2) / 2, (y1 + y2) / 2,
                                         sim.right_m, sim.fwd_m, sim.z_m)
                self.assertIsNotNone(xy)
                nearest = min(math.dist(xy, [obj["right"], obj["fwd"]])
                              for obj in SIM_TRASH_OBJECTS if obj["class"] == det["class"])
                self.assertLess(nearest, 0.005)

    def test_simulator_cannot_be_switched_by_relay_or_wifi_poll(self):
        with mock.patch.object(DroneBridge, "ensure_vision_running"), tempfile.TemporaryDirectory() as store:
            bridge = DroneBridge(Path(store), sim_enabled=True)
            try:
                with mock.patch.object(bridge, "agent_get_json", side_effect=AssertionError("hardware call")), \
                     mock.patch("ground_station.gui.live_bridge.get_current_wifi_info",
                                side_effect=AssertionError("hardware probe")):
                    self.assertFalse(bridge.ingest_relay_push({"status": {"fly_state": "ON_LAND"}})["ok"])
                    self.assertEqual(bridge.get_mode(), "simulator")
                    self.assertEqual(bridge.get_effective_wifi_current()["source"], "simulator")
                    self.assertTrue(bridge.command_drone("/flight/takeoff")["ok"])
                    self.assertFalse(bridge.toggle_simulator(False)["ok"])
            finally:
                bridge.close()
