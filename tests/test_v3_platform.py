"""
Модульные и интеграционные тесты платформы V3:
1. CameraModel (ground_station.mapping.mapper) — проекция надира OPT (-90°) и MAIN (-80°),
   отсечение лучей в горизонт (+10°) и вверх (+25°).
2. PioneerSimulator (ground_station.gui.sim_engine) — двухкамерный 3D-рендер MAIN (1080x720)
   и OPT (1280x800), сервоподвес, взлёт, микро-шаги в границах клетки и мягкая посадка.
3. Математика координат FLU относительно носа дрона (pioneer_kit.drone_agent):
   точность прямого и обратного пересчёта nose_to_sdk_offset <-> sdk_offset_to_nose.
4. Полевой ретранслятор (ground_station.gui.uplink_relay): normalize_server_url и полный
   жизненный цикл UplinkRelayClient start/stop с локальным ThreadingHTTPServer.

Команда «Цундере» — кейс «Обнаружение и картографирование мусора» (tech-tsundere).
"""

from __future__ import annotations

import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
import threading
import time
from typing import Any, Dict, List
import unittest

import numpy as np

from ground_station.gui.sim_engine import PioneerSimulator
from ground_station.gui.uplink_relay import UplinkRelayClient, normalize_server_url
from ground_station.mapping.mapper import CameraModel
from pioneer_kit.drone_agent import nose_to_sdk_offset, sdk_offset_to_nose


class TestCameraModelV3(unittest.TestCase):
    """Проверка 3D-геометрии проекции пикселей в пол клетки для камер OPT и MAIN."""

    def test_opt_nadir_center_projection_and_gsd(self) -> None:
        cam_opt = CameraModel.from_fov(
            width=1280,
            height=800,
            fov_h_deg=84.0,
            gimbal_deg=-90.0,
        )
        altitude_m = 1.40

        offset = cam_opt.pixel_to_offset(640.0, 400.0, altitude_m=altitude_m)
        self.assertIsNotNone(offset)
        assert offset is not None
        fwd_m, right_m = offset
        self.assertAlmostEqual(fwd_m, 0.0, places=7)
        self.assertAlmostEqual(right_m, 0.0, places=7)

        gsd = cam_opt.gsd_m_per_px(altitude_m=altitude_m)
        self.assertGreater(gsd, 0.0)
        expected_fx = 1280.0 / (2.0 * math.tan(math.radians(42.0)))
        self.assertAlmostEqual(gsd, altitude_m / expected_fx, places=7)

        # Проверка знаков смещения: верх кадра -> вперёд (+fwd), правая часть -> вправо (+right)
        top_off = cam_opt.pixel_to_offset(640.0, 200.0, altitude_m=altitude_m)
        right_off = cam_opt.pixel_to_offset(960.0, 400.0, altitude_m=altitude_m)
        self.assertIsNotNone(top_off)
        self.assertIsNotNone(right_off)
        assert top_off is not None and right_off is not None
        self.assertGreater(top_off[0], 0.0)
        self.assertAlmostEqual(top_off[1], 0.0, places=7)
        self.assertAlmostEqual(right_off[0], 0.0, places=7)
        self.assertGreater(right_off[1], 0.0)

    def test_main_down_center_projects_under_drone(self) -> None:
        cam_main_down = CameraModel.from_fov(
            width=1080,
            height=720,
            fov_h_deg=70.0,
            gimbal_deg=-80.0,
        )
        altitude_m = 1.35

        offset = cam_main_down.pixel_to_offset(540.0, 360.0, altitude_m=altitude_m)
        self.assertIsNotNone(offset)
        assert offset is not None
        fwd_m, right_m = offset
        self.assertAlmostEqual(fwd_m, 0.0, places=6)
        self.assertAlmostEqual(right_m, 0.0, places=6)
        self.assertGreater(cam_main_down.gsd_m_per_px(altitude_m), 0.0)

        room_pt = cam_main_down.pixel_to_room(
            540.0,
            360.0,
            drone_x_m=0.32,
            drone_y_m=-0.24,
            altitude_m=altitude_m,
        )
        self.assertEqual(room_pt, (0.32, -0.24))

    def test_main_horizontal_and_upward_reject_sky_and_horizon_rays(self) -> None:
        # На Пионер Мини 2: +10° = строго горизонт (депрессия 0°), +25° = вверх (+15° над горизонтом)
        cam_horizon = CameraModel.from_fov(
            width=1080,
            height=720,
            fov_h_deg=70.0,
            gimbal_deg=10.0,
        )
        cam_upward = CameraModel.from_fov(
            width=1080,
            height=720,
            fov_h_deg=70.0,
            gimbal_deg=25.0,
        )

        test_pixels = [
            (540.0, 360.0),  # центр кадра
            (540.0, 180.0),  # верхняя половина по центру
            (540.0, 0.0),    # верхний край кадра
            (120.0, 90.0),   # левый верхний угол
            (960.0, 240.0),  # правая верхняя область
        ]
        for cam in (cam_horizon, cam_upward):
            self.assertEqual(cam.gsd_m_per_px(1.40), 0.0)
            for u, v in test_pixels:
                self.assertIsNone(
                    cam.pixel_to_offset(u, v, altitude_m=1.40),
                    msg=f"Ожидался None для gimbal={cam.gimbal_deg}° и пикселя ({u}, {v})",
                )
                self.assertIsNone(
                    cam.pixel_to_room(u, v, drone_x_m=0.0, drone_y_m=0.0, altitude_m=1.40),
                )


class TestPioneerSimulatorV3(unittest.TestCase):
    """Тесты двухкамерного 3D-симулятора Пионер Мини 2 и его полётного автомата."""

    def setUp(self) -> None:
        self.sim = PioneerSimulator()

    def tearDown(self) -> None:
        self.sim._running = False

    def test_dual_camera_render_shapes_and_dtypes(self) -> None:
        for angle in (-80.0, -45.0, 10.0, 25.0):
            self.sim.set_gimbal(angle)
            self.sim.gimbal_deg = angle
            main_frame, main_dets = self.sim.render_main_frame()
            self.assertIsInstance(main_frame, np.ndarray)
            self.assertEqual(main_frame.shape, (720, 1080, 3))
            self.assertEqual(main_frame.dtype, np.uint8)
            self.assertGreater(int(main_frame.max()), 0)
            self.assertIsInstance(main_dets, list)

        opt_frame, opt_dets = self.sim.render_opt_frame()
        self.assertIsInstance(opt_frame, np.ndarray)
        self.assertEqual(opt_frame.shape, (800, 1280, 3))
        self.assertEqual(opt_frame.dtype, np.uint8)
        self.assertGreater(int(opt_frame.max()), 0)
        self.assertIsInstance(opt_dets, list)

    def test_gimbal_takeoff_nudge_bounds_and_soft_land(self) -> None:
        # 1. Установка угла сервоподвеса
        gimbal_res = self.sim.set_gimbal(-45)
        self.assertTrue(gimbal_res["ok"])
        self.assertAlmostEqual(self.sim.target_gimbal_deg, -45.0, places=4)

        # На земле микро-шаг запрещён
        pre_nudge = self.sim.nudge(fwd_m=0.25, right_m=-0.15)
        self.assertFalse(pre_nudge["ok"])

        # 2. Взлёт в режим зависания
        tk_res = self.sim.takeoff_hover(1.2)
        self.assertTrue(tk_res["ok"])
        self.assertAlmostEqual(tk_res["altitude_m"], 1.2, places=3)
        self.assertEqual(self.sim.fly_state, "IN_SKY")
        self.assertEqual(self.sim.get_status()["fly_state"], "IN_SKY")

        # 3. Микро-шаг относительно носа и проверка геофенсинга клетки [-0.75, +0.75] м
        nudge_res = self.sim.nudge(fwd_m=0.25, right_m=-0.15)
        self.assertTrue(nudge_res["ok"])
        tf, tr, tz = nudge_res["target"]
        self.assertAlmostEqual(tf, 0.25, places=4)
        self.assertAlmostEqual(tr, -0.15, places=4)
        self.assertAlmostEqual(tz, 1.20, places=4)

        # Серия больших шагов к стенке не должна выводить целевую точку за пределы безопасного бокса клетки
        for _ in range(6):
            res_wall = self.sim.nudge(fwd_m=0.35, right_m=-0.35, up_m=0.30)
            self.assertTrue(res_wall["ok"])
            wf, wr, wz = res_wall["target"]
            self.assertLessEqual(abs(wf), 0.75)
            self.assertLessEqual(abs(wr), 0.75)
            self.assertGreaterEqual(wz, 0.60)
            self.assertLessEqual(wz, 2.00)

        time.sleep(0.12)
        st_air = self.sim.get_status()
        self.assertLessEqual(abs(st_air["nose_position"][0]), 0.75)
        self.assertLessEqual(abs(st_air["nose_position"][1]), 0.75)

        # 4. Двухступенчатая мягкая посадка обратно в ON_LAND
        land_res = self.sim.stop_and_land()
        self.assertTrue(land_res["ok"])

        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline and self.sim.get_status()["fly_state"] != "ON_LAND":
            time.sleep(0.05)

        st_landed = self.sim.get_status()
        self.assertEqual(st_landed["fly_state"], "ON_LAND")
        self.assertEqual(st_landed["mission_stage"], "idle")
        self.assertAlmostEqual(self.sim.z_m, 0.03, places=3)


class TestDroneAgentMathRoundTripV3(unittest.TestCase):
    """Проверка точности пересчёта координат носа дрона <-> FLU автопилота."""

    def test_nose_sdk_round_trip_across_required_yaws(self) -> None:
        required_yaws = (0.0, 45.0, 90.0, -135.0, 180.0)
        nose_vectors = (
            (0.00, 0.00),
            (0.50, 0.00),
            (0.00, 0.40),
            (0.35, -0.25),
            (-0.45, 0.30),
            (-0.60, -0.55),
        )

        for yaw_deg in required_yaws:
            for fwd_m, right_m in nose_vectors:
                dx, dy = nose_to_sdk_offset(fwd_m, right_m, yaw_deg)
                self.assertAlmostEqual(
                    math.hypot(dx, dy),
                    math.hypot(fwd_m, right_m),
                    places=9,
                    msg=f"Нарушена длина вектора при yaw={yaw_deg}°",
                )
                rec_fwd, rec_right = sdk_offset_to_nose(dx, dy, yaw_deg)
                self.assertAlmostEqual(rec_fwd, round(fwd_m, 3), places=3)
                self.assertAlmostEqual(rec_right, round(right_m, 3), places=3)

        # Явная проверка знаков на диагональных курсах 45° и -135° для шага строго вперёд
        s2 = math.sqrt(0.5)
        dx45, dy45 = nose_to_sdk_offset(1.0, 0.0, 45.0)
        self.assertAlmostEqual(dx45, s2, places=7)
        self.assertAlmostEqual(dy45, s2, places=7)

        dx_m135, dy_m135 = nose_to_sdk_offset(1.0, 0.0, -135.0)
        self.assertAlmostEqual(dx_m135, -s2, places=7)
        self.assertAlmostEqual(dy_m135, -s2, places=7)


class TestUplinkRelayV3(unittest.TestCase):
    """Тесты нормализации URL и жизненного цикла UplinkRelayClient с локальным HTTP-сервером."""

    def setUp(self) -> None:
        self._prev_no_proxy = os.environ.get("NO_PROXY")
        self._prev_no_proxy_lc = os.environ.get("no_proxy")
        os.environ["NO_PROXY"] = "127.0.0.1,localhost"
        os.environ["no_proxy"] = "127.0.0.1,localhost"

    def tearDown(self) -> None:
        if self._prev_no_proxy is None:
            os.environ.pop("NO_PROXY", None)
        else:
            os.environ["NO_PROXY"] = self._prev_no_proxy
        if self._prev_no_proxy_lc is None:
            os.environ.pop("no_proxy", None)
        else:
            os.environ["no_proxy"] = self._prev_no_proxy_lc

    def test_normalize_server_url(self) -> None:
        self.assertEqual(normalize_server_url(""), "")
        self.assertEqual(normalize_server_url("   "), "")
        self.assertEqual(
            normalize_server_url("miwifi-rd04-srv.tail9832cb.ts.net/"),
            "https://miwifi-rd04-srv.tail9832cb.ts.net",
        )
        self.assertEqual(
            normalize_server_url("miwifi-rd04-srv.tail9832cb.ts.net:8080/"),
            "http://miwifi-rd04-srv.tail9832cb.ts.net:8080",
        )
        self.assertEqual(
            normalize_server_url("demo-tunnel.trycloudflare.com/"),
            "https://demo-tunnel.trycloudflare.com",
        )
        self.assertEqual(
            normalize_server_url("100.74.154.125:8080/"),
            "http://100.74.154.125:8080",
        )
        self.assertEqual(
            normalize_server_url("https://miwifi-rd04-srv.tail9832cb.ts.net/api/relay/push/"),
            "https://miwifi-rd04-srv.tail9832cb.ts.net",
        )

    def test_uplink_relay_client_lifecycle_with_mock_servers(self) -> None:
        main_jpeg = b"\xff\xd8MOCK_MAIN_JPEG\xff\xd9"
        opt_jpeg = b"\xff\xd8MOCK_OPT_JPEG\xff\xd9"
        state_lock = threading.Lock()
        drone_commands: List[Dict[str, Any]] = []
        cloud_pushes: List[Dict[str, Any]] = []
        cloud_tokens: List[str] = []
        command_dispatched = False

        class MockDroneHandler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                return

            def do_GET(self) -> None:
                path = self.path.split("?", 1)[0]
                if path == "/status":
                    body = json.dumps({
                        "agent_version": "v3-dualcam-softland",
                        "fly_state": "ON_LAND",
                        "battery_v": 8.24,
                        "gimbal_deg": -80.0,
                    }).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif path == "/snapshot/main.jpg":
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", str(len(main_jpeg)))
                    self.end_headers()
                    self.wfile.write(main_jpeg)
                elif path == "/snapshot/opt.jpg":
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", str(len(opt_jpeg)))
                    self.end_headers()
                    self.wfile.write(opt_jpeg)
                else:
                    self.send_response(404)
                    self.end_headers()

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length > 0 else b"{}"
                payload = json.loads(raw.decode("utf-8"))
                with state_lock:
                    drone_commands.append({"path": self.path, "payload": payload})
                resp = json.dumps({"ok": True, "applied": payload}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(resp)))
                self.end_headers()
                self.wfile.write(resp)

        class MockCloudHandler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                return

            def do_POST(self) -> None:
                nonlocal command_dispatched
                if self.path != "/api/relay/push":
                    self.send_response(404)
                    self.end_headers()
                    return
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length > 0 else b"{}"
                data = json.loads(raw.decode("utf-8"))
                cmds: List[Dict[str, Any]] = []
                with state_lock:
                    cloud_tokens.append(self.headers.get("X-Relay-Token", ""))
                    cloud_pushes.append(data)
                    if not command_dispatched:
                        command_dispatched = True
                        cmds.append({
                            "id": "cmd-gimbal-1",
                            "method": "POST",
                            "path": "/gimbal",
                            "payload": {"angle": -45.0},
                        })
                resp = json.dumps({"ok": True, "commands": cmds}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(resp)))
                self.end_headers()
                self.wfile.write(resp)

        drone_srv = ThreadingHTTPServer(("127.0.0.1", 0), MockDroneHandler)
        cloud_srv = ThreadingHTTPServer(("127.0.0.1", 0), MockCloudHandler)
        drone_port = drone_srv.server_address[1]
        cloud_port = cloud_srv.server_address[1]

        t_drone = threading.Thread(target=drone_srv.serve_forever, daemon=True)
        t_cloud = threading.Thread(target=cloud_srv.serve_forever, daemon=True)
        t_drone.start()
        t_cloud.start()

        relay = UplinkRelayClient(default_hz=15.0)
        try:
            bad_start = relay.start("")
            self.assertFalse(bad_start["ok"])

            start_res = relay.start(
                server_url=f"http://127.0.0.1:{cloud_port}/api/relay/push",
                drone_host="127.0.0.1",
                drone_port=drone_port,
                token="relay-test-token",
                hz=20.0,
            )
            self.assertTrue(start_res["ok"])
            self.assertTrue(start_res["running"])
            self.assertEqual(start_res["server_url"], f"http://127.0.0.1:{cloud_port}")

            # Ждём доставки кадров MAIN + OPT, исполнения команды на дроне и подтверждения cmd_results
            deadline = time.monotonic() + 4.0
            got_cmd_ack = False
            while time.monotonic() < deadline:
                with state_lock:
                    got_cmd_ack = any(
                        bool(p.get("cmd_results"))
                        for p in cloud_pushes
                    )
                if got_cmd_ack:
                    break
                time.sleep(0.05)

            self.assertTrue(got_cmd_ack, "Сервер не получил подтверждение cmd_results от ретранслятора")

            st_live = relay.get_status()
            self.assertTrue(st_live["running"])
            self.assertTrue(st_live["connected"])
            self.assertTrue(st_live["drone_connected"])
            self.assertGreaterEqual(st_live["frames_sent"], 1)
            self.assertGreaterEqual(st_live["commands_executed"], 1)

            with state_lock:
                self.assertIn("relay-test-token", cloud_tokens)
                first_push = cloud_pushes[0]
                self.assertEqual(base64.b64decode(first_push["main_b64"]), main_jpeg)
                self.assertEqual(base64.b64decode(first_push["opt_b64"]), opt_jpeg)
                self.assertEqual(first_push["status"]["agent_version"], "v3-dualcam-softland")
                self.assertEqual(len(drone_commands), 1)
                self.assertEqual(drone_commands[0]["path"], "/gimbal")
                self.assertEqual(drone_commands[0]["payload"], {"angle": -45.0})

            stop_res = relay.stop()
            self.assertTrue(stop_res["ok"])
            st_stopped = relay.get_status()
            self.assertFalse(st_stopped["running"])
            self.assertFalse(st_stopped["connected"])
            self.assertFalse(st_stopped["drone_connected"])
        finally:
            relay.stop()
            drone_srv.shutdown()
            cloud_srv.shutdown()
            drone_srv.server_close()
            cloud_srv.server_close()


if __name__ == "__main__":
    unittest.main()
