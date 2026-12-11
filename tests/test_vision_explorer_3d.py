"""
Модульные и сквозные тесты автономного исследования территории по зрению (MAIN + OPT)
и построения 3D-модели клетки (OBJ / MTL / PLY / JSON).
Команда «Цундере» — tech-tsundere.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from urllib.request import Request, urlopen

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ground_station.gui.live_bridge import DroneBridge
from ground_station.gui.server import ReusableHTTPServer, make_handler
from ground_station.gui.sim_engine import PioneerSimulator
from ground_station.gui.vision_explorer import verify_run_sha256
from ground_station.mapping.cage_3d_builder import Cage3DMapper, project_opt_pixel_to_floor
from ground_station.vision.forward_net_scanner import ForwardNetScanner
from pioneer_kit.drone_agent import (
    DroneAgent,
    ReusableHTTPServer as AgentHTTPServer,
    make_handler as make_agent_handler,
)


class TestForwardNetScanner(unittest.TestCase):
    def test_simulator_visual_net_distance_monotonically_tracks_wall(self) -> None:
        sim = PioneerSimulator()
        try:
            sim.fly_state = "IN_SKY"
            sim.z_m = 1.5
            sim.gimbal_deg = 10.0
            sim.target_gimbal_deg = 10.0

            measured = []
            for fwd in (0.0, 0.45, 0.75, 0.95):
                sim.fwd_m = fwd
                sim.right_m = 0.0
                sim._target_pos = [fwd, 0.0, 1.5, 0.0]
                frame, dets = sim.render_main_frame()
                scanner = ForwardNetScanner(stop_dist_m=0.82)
                res = scanner.analyze(frame, altitude_m=1.5, gimbal_deg=10.0, yolo_dets=dets, is_simulator=True)
                self.assertTrue(res["ok"])
                self.assertTrue(res["net_detected"])
                self.assertIsNotNone(res["visual_wall_dist_m"])
                true_d = 1.5 - fwd
                self.assertLess(abs(res["visual_wall_dist_m"] - true_d), 0.15)
                measured.append((true_d, res["visual_wall_dist_m"], res["wall_reached"]))

            # Расстояние должно строго уменьшаться при приближении к сетке
            dists = [m[1] for m in measured]
            self.assertEqual(dists, sorted(dists, reverse=True))
            self.assertFalse(measured[0][2])
            self.assertFalse(measured[1][2])
            self.assertTrue(measured[2][2])
            self.assertTrue(measured[3][2])
        finally:
            sim._running = False

    def test_yolo_center_obstacle_triggers_brake_and_turn_choice(self) -> None:
        blank = np.full((720, 1080, 3), 120, dtype=np.uint8)
        scanner = ForwardNetScanner(stop_dist_m=0.80)
        # Крупное препятствие по центру кадра (>14% площади)
        dets = [{"class": "person", "conf": 0.92, "bbox": [310, 100, 770, 560]}]
        res = scanner.analyze(blank, altitude_m=1.5, gimbal_deg=10.0, yolo_dets=dets, is_simulator=False)
        self.assertTrue(res["obstacle_ahead"])
        self.assertTrue(res["wall_reached"])
        self.assertEqual(res["status"], "brake")
        self.assertIn(res["recommended_action"], ("TURN_LEFT", "TURN_RIGHT"))


class TestCage3DMapper(unittest.TestCase):
    def test_reconstructs_cage_bounds_localization_and_exports_obj_ply(self) -> None:
        mapper = Cage3DMapper()
        dummy_wall = np.full((360, 540, 3), (70, 90, 110), dtype=np.uint8)
        dummy_opt = np.full((400, 640, 3), (85, 88, 82), dtype=np.uint8)

        # Наблюдения всех 4 стен клетки 3.0 x 3.0 м из разных точек
        observations = [
            (0.4, 0.0, 1.5, 0.0, 1.10),     # North -> y ≈ +1.50
            (0.4, 0.0, 1.5, 0.0, 1.12),
            (0.0, 0.5, 1.5, -90.0, 1.00),   # East  -> x ≈ +1.50
            (0.0, 0.5, 1.5, -90.0, 0.98),
            (-0.4, 0.0, 1.5, 180.0, 1.10),  # South -> y ≈ -1.50
            (-0.4, 0.0, 1.5, 180.0, 1.08),
            (0.0, -0.5, 1.5, 90.0, 1.00),   # West  -> x ≈ -1.50
            (0.0, -0.5, 1.5, 90.0, 1.02),
        ]
        for fwd, right, z, yaw, dist in observations:
            mapper.record_pose(fwd, right, z, yaw, stage="explore_forward")
            mapper.add_opt_frame(dummy_opt, fwd, right, z, yaw)
            scan = {
                "net_detected": True,
                "net_confidence": 0.85,
                "visual_wall_dist_m": dist,
                "wall_angle_deg": 0.0,
                "wall_profile_local_m": [[dist, -0.3], [dist, 0.0], [dist, 0.3]],
            }
            mapper.add_wall_observation(fwd, right, z, yaw, scan, main_bgr=dummy_wall)

        # Две близкие детекции одного объекта должны слиться через Spatial NMS
        mapper.add_trash_observation(cls_name="bottle", x_m=0.45, y_m=0.30, conf=0.80, crop_bgr=dummy_opt[:60, :60])
        mapper.add_trash_observation(cls_name="bottle", x_m=0.52, y_m=0.34, conf=0.91, crop_bgr=dummy_opt[:60, :60])
        mapper.add_trash_observation(cls_name="cup", x_m=-0.60, y_m=-0.40, conf=0.85, crop_bgr=dummy_opt[:60, :60])

        est = mapper.get_cage_estimate()
        self.assertEqual(est["walls_discovered_count"], 4)
        self.assertAlmostEqual(est["cage_size_m"][0], 3.0, delta=0.25)
        self.assertAlmostEqual(est["cage_size_m"][1], 3.0, delta=0.25)
        self.assertEqual(est["trash_count"], 2)

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "explore_test"
            scene = mapper.export_run(out_dir, run_id="explore_test")
            self.assertEqual(scene["trash_count"], 2)
            for fname in (
                "cage_3d.obj",
                "cage_3d.mtl",
                "cage_3d.ply",
                "cage_3d.json",
                "floor_mosaic.jpg",
                "room_map.jpg",
                "detections.json",
                "wall_north.jpg",
                "wall_east.jpg",
                "wall_south.jpg",
                "wall_west.jpg",
            ):
                p = out_dir / fname
                self.assertTrue(p.is_file(), f"Missing {fname}")
                self.assertGreater(p.stat().st_size, 100, f"Empty {fname}")

            obj_text = (out_dir / "cage_3d.obj").read_text(encoding="utf-8")
            self.assertIn("g cage_floor", obj_text)
            self.assertIn("g trash_markers", obj_text)
            self.assertIn("g flight_trajectory", obj_text)
            ply_text = (out_dir / "cage_3d.ply").read_text(encoding="utf-8")
            self.assertTrue(ply_text.startswith("ply\nformat ascii 1.0"))


class TestVisionExplorerEndToEndHTTP(unittest.TestCase):
    def test_autonomous_vision_flight_turns_at_nets_scans_trash_and_builds_3d(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            rec_dir = Path(td)
            bridge = DroneBridge(received_dir=rec_dir, sim_enabled=True)
            # Отключаем тяжёлый инференс YOLO-весов на CPU в юнит-тесте: используем живые сим-детекции OPT/MAIN
            bridge.yolo_enabled = True
            server = ReusableHTTPServer(("127.0.0.1", 0), make_handler(rec_dir, bridge))
            th = threading.Thread(target=server.serve_forever, daemon=True)
            th.start()
            base = f"http://127.0.0.1:{server.server_port}"

            try:
                # 1. Проверяем, что /3d открывается оффлайн
                with urlopen(base + "/3d", timeout=4) as r:
                    html = r.read().decode("utf-8")
                    self.assertEqual(r.status, 200)
                    self.assertIn("/vendor/three.module.min.js", html)

                # 2. Запускаем автономное исследование строго по зрению (3 прохода: вперёд -> поворот -> следующая сетка -> поворот -> возврат)
                req = Request(
                    base + "/api/explore/start",
                    data=json.dumps({
                        "altitude_m": 1.45,
                        "stop_dist_m": 0.82,
                        "step_m": 0.32,
                        "max_legs": 4,
                        "return_to_center": True,
                    }).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(req, timeout=5) as r:
                    launch = json.loads(r.read().decode("utf-8"))
                self.assertTrue(launch["ok"])

                # 3. Ждём завершения автономного цикла (взлёт -> пролёты до сеток -> развороты -> возврат -> мягкая посадка -> экспорт 3D)
                t0 = time.monotonic()
                final_st = None
                while time.monotonic() - t0 < 75.0:
                    time.sleep(0.6)
                    with urlopen(base + "/api/explore/status", timeout=4) as r:
                        st = json.loads(r.read().decode("utf-8"))
                    if not st["active"] and st["stage"] in ("complete", "error"):
                        final_st = st
                        break

                self.assertIsNotNone(final_st, "Explorer did not finish within timeout")
                self.assertEqual(final_st["stage"], "complete", f"Explorer error: {final_st.get('last_error')}")
                self.assertGreaterEqual(final_st["legs_done"], 3)
                self.assertGreaterEqual(final_st["turns_done"], 2)
                self.assertTrue(final_st["has_3d_export"])
                self.assertGreaterEqual(final_st["cage"]["walls_discovered_count"], 2)
                self.assertGreater(final_st["cage"]["trash_count"], 0)
                self.assertGreater(final_st["cage"]["coverage_pct"], 25.0)

                rid = final_st["last_run_id"]
                with urlopen(base + f"/api/explore/scene3d?run={rid}", timeout=4) as r:
                    scene3d = json.loads(r.read().decode("utf-8"))
                self.assertTrue(scene3d["ok"])
                self.assertGreater(len(scene3d["trajectory"]), 5)
                self.assertTrue((rec_dir / rid / "cage_3d.obj").is_file())
                self.assertTrue((rec_dir / rid / "cage_3d.ply").is_file())
                self.assertTrue((rec_dir / rid / "floor_mosaic.jpg").is_file())
                self.assertTrue((rec_dir / rid / "room_map.jpg").is_file())
                ok_sha, v_cnt, v_tot = verify_run_sha256(rec_dir / rid)
                self.assertTrue(ok_sha)
                self.assertGreaterEqual(v_cnt, 8)
                self.assertEqual(v_cnt, v_tot)
            finally:
                server.shutdown()
                server.server_close()
                bridge.close()


class TestPrecisionAndWifiBlackoutChaos(unittest.TestCase):
    def test_ransac_wall_accuracy_with_oblique_outliers_and_outside_cage_filter(self) -> None:
        mapper = Cage3DMapper(enable_floor_canvas=False)
        # 1) Ортогональные наблюдения стен ровно на ±1.50 м
        for _ in range(5):
            for fwd, rgt, yaw, d in (
                (0.4, 0.0, 0.0, 1.10),
                (0.0, 0.4, -90.0, 1.10),
                (-0.4, 0.0, 180.0, 1.10),
                (0.0, -0.4, 90.0, 1.10),
            ):
                mapper.add_wall_observation(
                    fwd, rgt, 1.5, yaw,
                    {"net_detected": True, "net_confidence": 0.9, "visual_wall_dist_m": d, "wall_profile_local_m": [[d, 0.0]]},
                )
        # 2) Закидываем жёсткие косые выбросы во время разворота (dev=35°) и один шумовой выброс
        for fwd, rgt, yaw, d in (
            (0.0, 0.0, 35.0, 2.45),
            (0.0, 0.0, -55.0, 2.35),
            (0.0, 0.0, 145.0, 0.65),
            (0.4, 0.0, 0.0, 2.30),  # одиночный выброс по северу — RANSAC должен его отбросить!
        ):
            mapper.add_wall_observation(
                fwd, rgt, 1.5, yaw,
                {"net_detected": True, "net_confidence": 0.4, "visual_wall_dist_m": d, "wall_profile_local_m": [[d, 0.0]]},
            )

        # 3) 2 реальных мусора внутри клетки и 2 ложных объекта снаружи защитной сетки!
        mapper.add_trash_observation(cls_name="bottle", x_m=0.40, y_m=-0.35, conf=0.88)
        mapper.add_trash_observation(cls_name="can", x_m=-0.65, y_m=0.55, conf=0.84)
        mapper.add_trash_observation(cls_name="shoe_outside", x_m=1.72, y_m=0.10, conf=0.75)
        mapper.add_trash_observation(cls_name="drone_outside", x_m=-0.10, y_m=-1.68, conf=0.81)

        est = mapper.get_cage_estimate()
        self.assertEqual(est["walls_discovered_count"], 4)
        self.assertAlmostEqual(est["cage_size_m"][0], 3.00, delta=0.03)
        self.assertAlmostEqual(est["cage_size_m"][1], 3.00, delta=0.03)
        self.assertAlmostEqual(est["cage_center_m"][0], 0.0, delta=0.02)
        self.assertAlmostEqual(est["cage_center_m"][1], 0.0, delta=0.02)
        inside, outside = mapper.get_filtered_trash_items()
        self.assertEqual(len(inside), 2)
        self.assertEqual(len(outside), 2)

    def test_attitude_compensated_opt_floor_projection_precision(self) -> None:
        import math

        # Дрон на высоте 2.0 м, (fwd=0.20, right=-0.10), yaw=+30°, roll=-6°, pitch=+8°
        # Берём известную точку пола прямо под лучом (p_fwd_world, p_right_world)
        w, h, fov = 1280, 800, 84.0
        fx = (w * 0.5) / math.tan(math.radians(fov * 0.5))
        # Проверка для центрального пикселя (u=640, v=400) при pitch=+8° (нос вверх -> нижняя камера смотрит вперёд!), roll=0, yaw=0
        # При pitch=+8° вектор (0, 0, -1) поворачивается вокруг +right: x1 = -sin(8°), z1 = -cos(8°) -> попадает на p_fwd = -z * tan(8°)
        pt = project_opt_pixel_to_floor(
            w * 0.5, h * 0.5, w, h,
            fwd_m=0.0, right_m=0.0, z_m=2.0, yaw_deg=0.0, roll_deg=0.0, pitch_deg=8.0, fov_h_deg=fov,
        )
        self.assertIsNotNone(pt)
        expected_y = -2.0 * math.tan(math.radians(8.0))
        self.assertAlmostEqual(pt[0], 0.0, delta=0.005)
        self.assertAlmostEqual(pt[1], expected_y, delta=0.005)

        # И наоборот: при нулевом крене/тангаже и yaw=+90° (нос смотрит влево = -X_room), пиксель выше центра (-v) -> -X_room!
        pt90 = project_opt_pixel_to_floor(
            w * 0.5, h * 0.5 - fx * 0.25, w, h,
            fwd_m=0.0, right_m=0.0, z_m=2.0, yaw_deg=90.0, roll_deg=0.0, pitch_deg=0.0, fov_h_deg=fov,
        )
        self.assertIsNotNone(pt90)
        self.assertAlmostEqual(pt90[0], -0.50, delta=0.005)
        self.assertAlmostEqual(pt90[1], 0.0, delta=0.005)

    def test_onboard_zero_wifi_blackout_chaos_and_sha256_reconnect_sync(self) -> None:
        """
        ХАОС-ТЕСТ ПОЛНОГО ОБРЫВА WI-FI В ПОЛЁТЕ:
        1) Станция заливает конфиг на бортовой агент (/explore/start -> execution_mode='onboard').
        2) Сразу после взлёта физически рвём Wi-Fi канал (все HTTP запросы станции падают с TimeoutError!).
        3) Борт БЕЗ Wi-Fi долетает все 4 стены по зрению, поворачивается у сеток, возвращается в центр,
           мягко садится и сохраняет 3D-модель + SHA-256 в бортовой outbox.
        4) Возвращаем Wi-Fi -> станция автоматически переподключается, докачивает 3D-модель с проверкой
           SHA-256 (100% файлов) и подтверждает точную геометрию клетки 3.0×3.0 м!
        """
        import cv2

        sim = PioneerSimulator()

        class _SimBackedPioneerSDK:
            """Адаптер Pioneer SDK, привязанный к физике и камерам PioneerSimulator (для теста борта)."""
            def __init__(self) -> None:
                self.wait_callback = True
                self._state = "ON_LAND"
                self._pos = [0.0, 0.0, 0.03]  # SDK FLU: +X=fwd, +Y=-right, +Z=up
                self._yaw = 0.0

            def _sync_sim(self) -> None:
                sim.fly_state = self._state
                sim.fwd_m = self._pos[0]
                sim.right_m = -self._pos[1]
                sim.z_m = self._pos[2]
                sim.yaw_deg = self._yaw
                sim._target_pos = [sim.fwd_m, sim.right_m, sim.z_m, sim.yaw_deg]

            def get_nav_system(self, update: bool = True) -> str:
                return "OPT"

            def get_nav_status_lps(self) -> str:
                return "OK"

            def get_fly_state(self) -> str:
                return self._state

            def get_battery_status(self):
                return (8.15, 29.0)

            def get_local_position_lps(self):
                return tuple(self._pos)

            def get_local_yaw_lps(self):
                return self._yaw

            def get_dist_sensor_data(self):
                return self._pos[2]

            def get_orientation(self):
                return (0.4, -0.5, self._yaw)

            def led_control(self, *args, **kwargs):
                return True

            def arm(self, **kwargs):
                self._state = "ARMED"
                self._sync_sim()
                return True

            def disarm(self):
                self._state = "ON_LAND"
                self._sync_sim()
                return True

            def takeoff(self):
                self._state = "IN_SKY"
                self._pos[2] = 0.95
                self._sync_sim()
                return True

            def go_to_local_point(self, x, y, z, yaw=0.0, time=1):
                self._pos = [float(x), float(y), float(z)]
                self._yaw = float(yaw)
                self._sync_sim()
                return True

            def land(self):
                self._state = "ON_LAND"
                self._pos[2] = 0.03
                self._sync_sim()
                return True

            def close_connection(self):
                pass

        class _LiveSimAgent(DroneAgent):
            """Бортовой агент с живыми рендерами MAIN/OPT прямо из симулятора."""
            def get_main_snapshot(self):
                frame, _ = sim.render_main_frame()
                ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
                return buf.tobytes() if ok else None

            def get_opt_snapshot(self):
                frame, _ = sim.render_opt_frame()
                ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
                return buf.tobytes() if ok else None

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            onboard_outbox = td_path / "onboard_outbox"
            ground_received = td_path / "ground_received"

            sdk_mock = _SimBackedPioneerSDK()
            agent = _LiveSimAgent(_drone=sdk_mock, _start_threads=False, outbox_dir=onboard_outbox)
            agent.camera_ok = True
            agent.opt_camera_ok = True
            agent.servo_ok = True

            agent_srv = AgentHTTPServer(("127.0.0.1", 0), make_agent_handler(agent))
            threading.Thread(target=agent_srv.serve_forever, daemon=True).start()

            bridge = DroneBridge(received_dir=ground_received, sim_enabled=False)
            bridge._auto_bootstrapping = True  # Отключаем фоновый SSH-автодеплой на localhost в тесте
            bridge.host = "127.0.0.1"
            bridge.agent_port = agent_srv.server_port
            bridge.yolo_enabled = False  # Проверка чистого бортового контура + SHA-256 докачки

            orig_http = bridge._drone_http_request
            wifi_cut = threading.Event()

            def _flaky_http(*args, **kwargs):
                if wifi_cut.is_set():
                    raise TimeoutError("SIMULATED TOTAL WI-FI BLACKOUT!")
                return orig_http(*args, **kwargs)

            bridge._drone_http_request = _flaky_http

            try:
                # 1. Запускаем через наземную станцию -> должна выбрать ONBOARD режим!
                launch = bridge.explorer.start(
                    altitude_m=1.50,
                    stop_dist_m=0.82,
                    step_m=0.32,
                    max_legs=5,
                    return_to_center=True,
                    prefer_onboard=True,
                    is_simulator_override=True,
                )
                self.assertTrue(launch["ok"])
                self.assertEqual(launch["execution_mode"], "onboard")

                # 2. РВЁМ WI-FI ПОЛНОСТЬЮ через 0.3 с после старта!
                time.sleep(0.35)
                wifi_cut.set()

                # Ждём, пока станция зафиксирует потерю связи, а борт ПОЛНОСТЬЮ завершит 360° скан + облёт в оффлайне!
                t0 = time.monotonic()
                while time.monotonic() - t0 < 40.0:
                    if not agent.explore_active and agent.explore_stage == "complete":
                        break
                    time.sleep(0.25)

                self.assertEqual(agent.explore_stage, "complete", f"Onboard failed offline: {agent.last_error}")
                self.assertEqual(sdk_mock.get_fly_state(), "ON_LAND")
                self.assertGreaterEqual(bridge.explorer.get_status()["link_drops_survived"], 1)
                self.assertEqual(bridge.explorer.get_status()["link_state"], "link_lost_onboard_flying")

                # 3. ВОЗВРАЩАЕМ WI-FI -> станция должна сама докачать 3D-модель с проверкой SHA-256!
                wifi_cut.clear()
                t_sync = time.monotonic()
                while time.monotonic() - t_sync < 12.0:
                    st_g = bridge.explorer.get_status()
                    if not st_g["active"]:
                        break
                    time.sleep(0.25)

                st_fin = bridge.explorer.get_status()
                self.assertFalse(st_fin["active"])
                self.assertEqual(st_fin["stage"], "complete")
                self.assertTrue(st_fin["sha256_verified"], "SHA-256 integrity check failed after reconnect!")
                self.assertEqual(st_fin["link_state"], "synced_verified")
                self.assertGreaterEqual(st_fin["link_drops_survived"], 1)

                rid = st_fin["last_run_id"]
                synced_dir = ground_received / rid
                for fname in ("cage_3d.obj", "cage_3d.mtl", "cage_3d.ply", "cage_3d.json", "floor_mosaic.jpg", "room_map.jpg", "manifest_sha256.json", "frames_telemetry.json"):
                    self.assertTrue((synced_dir / fname).is_file(), f"Missing synced file after Wi-Fi recovery: {fname}")

                # Проверяем точность 3D-клетки, восстановленной БОРТОМ полностью без Wi-Fi!
                c3d = json.loads((synced_dir / "cage_3d.json").read_text(encoding="utf-8"))
                self.assertEqual(c3d["walls_discovered_count"], 4)
                self.assertAlmostEqual(c3d["cage_size_m"][0], 3.00, delta=0.22)
                self.assertAlmostEqual(c3d["cage_size_m"][1], 3.00, delta=0.22)
                self.assertAlmostEqual(c3d["cage_center_m"][0], 0.0, delta=0.14)
                self.assertAlmostEqual(c3d["cage_center_m"][1], 0.0, delta=0.14)
            finally:
                wifi_cut.clear()
                agent_srv.shutdown()
                agent_srv.server_close()
                agent.close()
                bridge.close()
                sim._running = False


if __name__ == "__main__":
    unittest.main()
