"""
Модульные тесты математики координат FLU относительно носа дрона, валидации миссий,
микро-сдвигов, отказоустойчивости сервоподвеса, двухступенчатой мягкой посадки и HTTP API
бортового агента v3-dualcam-softland (без необходимости физического железа).
"""

from __future__ import annotations

import http.client
import json
import math
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest import mock

from pioneer_kit import drone_agent as da


class FakePriority:
    HIGH = "HIGH"


class FakePioneer:
    """Потокобезопасный симулятор автопилота Pioneer Mini 2 для модульных тестов."""

    def __init__(
        self,
        *,
        yaw_deg: float = 0.0,
        battery_v: float = 8.15,
        nav_system: str = "OPT",
        nav_status: str = "OK",
        fly_state: str = "ON_LAND",
        pos: tuple[float, float, float] = (0.10, -0.20, 0.04),
    ) -> None:
        self.wait_callback = True
        self._lock = threading.Lock()
        self.yaw_deg = yaw_deg
        self.battery_v = battery_v
        self.battery_temp_c = 31.5
        self.nav_system = nav_system
        self.nav_status = nav_status
        self.fly_state = fly_state
        self.pos = pos
        self.orientation = (0.5, -1.2, yaw_deg)
        self.velocity = (0.01, -0.02, 0.0)
        self.dist_m = max(0.04, pos[2])

        self.waypoints: list[tuple[float, float, float, float, int]] = []
        self.arm_calls = 0
        self.disarm_calls = 0
        self.disarmed_in_sky = False
        self.takeoff_calls = 0
        self.land_calls = 0
        self.leds: list[tuple[float, float, float]] = []

    def get_nav_system(self, update: bool = False) -> str:
        return self.nav_system

    def get_nav_status_lps(self) -> str:
        return self.nav_status

    def get_battery_status(self) -> tuple[float, float]:
        return (self.battery_v, self.battery_temp_c)

    def get_fly_state(self) -> str:
        with self._lock:
            return self.fly_state

    def get_local_position_lps(self) -> tuple[float, float, float]:
        with self._lock:
            return self.pos

    def get_local_yaw_lps(self) -> float:
        with self._lock:
            return self.yaw_deg

    def get_dist_sensor_data(self) -> float:
        with self._lock:
            return self.dist_m

    def get_orientation(self) -> tuple[float, float, float]:
        with self._lock:
            return self.orientation

    def get_local_velocity_lps(self) -> tuple[float, float, float]:
        with self._lock:
            return self.velocity

    def led_control(self, led_id: int, r: float, g: float, b: float) -> None:
        self.leds.append((r, g, b))

    def arm(self, timeout: int = 5, retries: int = 1) -> bool:
        with self._lock:
            self.arm_calls += 1
            self.fly_state = "ARMED"
            return True

    def disarm(self) -> bool:
        with self._lock:
            self.disarm_calls += 1
            if self.fly_state == "IN_SKY":
                self.disarmed_in_sky = True
            self.fly_state = "ON_LAND"
            return True

    def takeoff(self) -> bool:
        with self._lock:
            self.takeoff_calls += 1
            self.fly_state = "IN_SKY"
            # Имитация OPT: при взлёте локальные XY сбрасываются, высота ~0.95 м
            self.pos = (0.02, -0.03, 0.99)
            self.dist_m = 0.95
            return True

    def go_to_local_point(self, x: float, y: float, z: float, yaw: float = 0.0, time: int = 0) -> bool:
        with self._lock:
            self.waypoints.append((float(x), float(y), float(z), float(yaw), int(time)))
            self.pos = (float(x), float(y), float(z))
            self.yaw_deg = float(yaw)
            self.orientation = (0.0, 0.0, float(yaw))
            self.dist_m = max(0.04, float(z) - 0.04)
            return True

    def land(self) -> bool:
        with self._lock:
            self.land_calls += 1
            self.fly_state = "ON_LAND"
            self.pos = (self.pos[0], self.pos[1], 0.04)
            self.dist_m = 0.04
            return True

    def close_connection(self) -> None:
        return


class TestNoseFLUCoordinateMath(unittest.TestCase):
    """Тесты преобразования координат носа дрона <-> FLU автопилота (решение ухода боком в сетку)."""

    def test_yaw_zero_axes(self) -> None:
        # При yaw=0°: +X = вперёд, +Y = влево (т.е. вправо = -Y)
        dx, dy = da.nose_to_sdk_offset(fwd_m=0.50, right_m=0.0, yaw0_deg=0.0)
        self.assertAlmostEqual(dx, 0.50, places=6)
        self.assertAlmostEqual(dy, 0.00, places=6)

        dx, dy = da.nose_to_sdk_offset(fwd_m=0.0, right_m=0.45, yaw0_deg=0.0)
        self.assertAlmostEqual(dx, 0.00, places=6)
        self.assertAlmostEqual(dy, -0.45, places=6)

        dx, dy = da.nose_to_sdk_offset(fwd_m=0.0, right_m=-0.45, yaw0_deg=0.0)
        self.assertAlmostEqual(dx, 0.00, places=6)
        self.assertAlmostEqual(dy, 0.45, places=6)

    def test_yaw_plus_90_ccw_prevents_sideways_flyaway(self) -> None:
        # При повороте дрона на +90° (CCW): нос смотрит вдоль +Y, правый борт вдоль +X
        dx, dy = da.nose_to_sdk_offset(fwd_m=0.60, right_m=0.0, yaw0_deg=90.0)
        self.assertAlmostEqual(dx, 0.00, places=6)
        self.assertAlmostEqual(dy, 0.60, places=6)

        dx, dy = da.nose_to_sdk_offset(fwd_m=0.0, right_m=0.50, yaw0_deg=90.0)
        self.assertAlmostEqual(dx, 0.50, places=6)
        self.assertAlmostEqual(dy, 0.00, places=6)

    def test_yaw_minus_90_cw(self) -> None:
        # При повороте на -90° (CW): нос вдоль -Y, правый борт вдоль -X
        dx, dy = da.nose_to_sdk_offset(fwd_m=0.55, right_m=0.0, yaw0_deg=-90.0)
        self.assertAlmostEqual(dx, 0.00, places=6)
        self.assertAlmostEqual(dy, -0.55, places=6)

        dx, dy = da.nose_to_sdk_offset(fwd_m=0.0, right_m=0.35, yaw0_deg=-90.0)
        self.assertAlmostEqual(dx, -0.35, places=6)
        self.assertAlmostEqual(dy, 0.00, places=6)

    def test_yaw_180_inverted(self) -> None:
        dx, dy = da.nose_to_sdk_offset(fwd_m=0.40, right_m=-0.25, yaw0_deg=180.0)
        self.assertAlmostEqual(dx, -0.40, places=6)
        self.assertAlmostEqual(dy, -0.25, places=6)

    def test_roundtrip_inverse_and_norm_preservation(self) -> None:
        yaws = [-179.5, -135.0, -90.0, -33.7, 0.0, 18.4, 45.0, 90.0, 142.3, 180.0, 360.0]
        coords = [(-0.6, -0.6), (-0.45, 0.2), (0.0, 0.0), (0.312, -0.518), (0.6, 0.6)]
        for yaw in yaws:
            for fwd, right in coords:
                dx, dy = da.nose_to_sdk_offset(fwd, right, yaw)
                self.assertAlmostEqual(math.hypot(dx, dy), math.hypot(fwd, right), places=9)
                rec_fwd, rec_right = da.sdk_offset_to_nose(dx, dy, yaw)
                self.assertAlmostEqual(rec_fwd, round(fwd, 3), places=3)
                self.assertAlmostEqual(rec_right, round(right, 3), places=3)
                # Проверка отсутствия знакового -0.0
                if rec_fwd == 0.0:
                    self.assertFalse(math.copysign(1.0, rec_fwd) < 0)
                if rec_right == 0.0:
                    self.assertFalse(math.copysign(1.0, rec_right) < 0)

    def test_rejects_non_finite_values(self) -> None:
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                da.nose_to_sdk_offset(bad, 0.0, 0.0)
            with self.assertRaises(ValueError):
                da.nose_to_sdk_offset(0.0, bad, 0.0)
            with self.assertRaises(ValueError):
                da.nose_to_sdk_offset(0.0, 0.0, bad)
            with self.assertRaises(ValueError):
                da.sdk_offset_to_nose(bad, 0.0, 0.0)


class TestMissionValidationAndNudgeMath(unittest.TestCase):
    """Тесты валидации зон клетки 3x3x3 м и ограничений микро-сдвига."""

    def test_normalize_zones_fwd_right_and_legacy_xy(self) -> None:
        zones = [
            {"name": "FrontRight", "fwd": 0.45, "right": 0.30},
            {"name": "LegacyScreen", "x": -0.25, "y": 0.50},
            {"fwd": 2.50, "right": -1.80},  # Должны зажаться в [-0.60, +0.60]
        ]
        clean = da.normalize_zones(zones)
        self.assertEqual(len(clean), 3)

        self.assertEqual(clean[0]["name"], "FrontRight")
        self.assertAlmostEqual(clean[0]["fwd"], 0.45)
        self.assertAlmostEqual(clean[0]["right"], 0.30)

        self.assertEqual(clean[1]["name"], "LegacyScreen")
        self.assertAlmostEqual(clean[1]["fwd"], 0.50)
        self.assertAlmostEqual(clean[1]["right"], -0.25)

        self.assertAlmostEqual(clean[2]["fwd"], 0.60)
        self.assertAlmostEqual(clean[2]["right"], -0.60)

        # Даже при повороте оси OPT на 45° зона [-0.60, 0.60] остаётся строго внутри MAX_XY_GUARD_M=1.00 м
        dx, dy = da.nose_to_sdk_offset(clean[2]["fwd"], clean[2]["right"], 45.0)
        self.assertLess(abs(dx), da.MAX_XY_GUARD_M)
        self.assertLess(abs(dy), da.MAX_XY_GUARD_M)

    def test_normalize_zones_invalid_inputs(self) -> None:
        with self.assertRaises(ValueError):
            da.normalize_zones([])
        with self.assertRaises(ValueError):
            da.normalize_zones("invalid")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            da.normalize_zones([{"fwd": float("nan"), "right": 0.1}])
        with self.assertRaises(ValueError):
            da.normalize_zones([123])  # type: ignore[list-item]

    def test_compute_nudge_target_clamping_and_rotation(self) -> None:
        home = (1.0, 2.0, 0.05)
        cur_pos = (1.0, 2.0, 1.25)
        # При cur_yaw=90° шаг вперёд 0.90 м зажимается до 0.35 м и идёт в +Y
        plan = da.compute_nudge_target(
            cur_pos=cur_pos,
            home=home,
            cur_yaw_deg=90.0,
            yaw0_deg=90.0,
            fwd_m=0.90,
            right_m=-0.80,
            up_m=0.80,
            yaw_deg=-60.0,
        )
        self.assertAlmostEqual(plan["step"]["fwd_m"], 0.35)
        self.assertAlmostEqual(plan["step"]["right_m"], -0.35)
        self.assertAlmostEqual(plan["step"]["up_m"], 0.30)
        self.assertAlmostEqual(plan["step"]["yaw_deg"], -25.0)
        self.assertAlmostEqual(plan["yaw0_deg"], 65.0)

        # Вперёд (+0.35 при 90°) -> dy=+0.35; влево (right=-0.35 при 90°) -> dx=-0.35
        tx, ty, tz = plan["target"]
        self.assertAlmostEqual(tx, 1.0 - 0.35, places=6)
        self.assertAlmostEqual(ty, 2.0 + 0.35, places=6)
        self.assertAlmostEqual(tz, 1.25 + 0.30, places=6)

    def test_compute_nudge_home_cage_fence(self) -> None:
        home = (0.0, 0.0, 0.0)
        # Дрон уже у края [0.65, -0.62, 1.95], попытка шагнуть дальше зажимается в [-0.70, 0.70] и [0.65, 2.00]
        plan = da.compute_nudge_target(
            cur_pos=(0.65, -0.62, 1.95),
            home=home,
            cur_yaw_deg=0.0,
            yaw0_deg=0.0,
            fwd_m=0.35,
            right_m=0.35,
            up_m=0.30,
            yaw_deg=10.0,
        )
        self.assertEqual(plan["rel_target"], (0.70, -0.70, 2.00))

        # Попытка снизиться ниже 0.65 м над полом зажимается на 0.65 м
        low_plan = da.compute_nudge_target(
            cur_pos=(0.0, 0.0, 0.70),
            home=home,
            cur_yaw_deg=0.0,
            yaw0_deg=0.0,
            up_m=-0.30,
        )
        self.assertAlmostEqual(low_plan["rel_target"][2], 0.65, places=6)


class TestServoResilience(unittest.TestCase):
    """Тесты непрерывного удержания сервоподвеса, fallback сигнатуры и переподключения."""

    def test_servo_priority_fallback_and_reinstantiation(self) -> None:
        class LegacyIntServo:
            def __init__(self) -> None:
                self.angles: list[int] = []

            def set_angle(self, angle: int) -> bool:
                if not isinstance(angle, int):
                    raise TypeError("Legacy set_angle accepts int without priority")
                self.angles.append(angle)
                return True

        class BrokenServo:
            def set_angle(self, *args: object, **kwargs: object) -> bool:
                raise RuntimeError("IPC broken")

        drone = FakePioneer()
        created: list[LegacyIntServo] = []

        def make_servo() -> LegacyIntServo:
            inst = LegacyIntServo()
            created.append(inst)
            return inst

        agent = da.DroneAgent(
            _drone=drone,
            _servo=BrokenServo(),
            _servo_cls=make_servo,
            _servo_priority=FakePriority,
            _start_threads=False,
        )
        # При инициализации BrokenServo упал -> агент однократно пересоздал LegacyIntServo и применил +10° (прямо по курсу)
        self.assertTrue(agent.servo_ok)
        self.assertEqual(agent.servo_holds, 1)
        self.assertEqual(len(created), 1)
        self.assertEqual(created[0].angles, [10])

        # Проверка зажатия угла [-80, 30]
        ok = agent.set_gimbal(55.0)
        self.assertTrue(ok)
        self.assertEqual(agent.gimbal_deg, 30.0)
        self.assertEqual(created[0].angles[-1], 30)
        self.assertEqual(agent.servo_holds, 2)


class TestAgentMissionHoverAndHTTP(unittest.TestCase):
    """Интеграционные тесты полёта по зонам, dual-cam сохранения, ручного зависания и HTTP-сервера."""

    def test_zone_mission_with_90deg_yaw_dualcam_and_soft_land(self) -> None:
        drone = FakePioneer(yaw_deg=90.0)
        agent = da.DroneAgent(_drone=drone, _start_threads=False)
        agent._nav_ok_since = time.monotonic() - da.NAV_STABLE_BEFORE_TAKEOFF_S
        agent._latest_main_jpeg = b"\xff\xd8MAIN_JPEG\xff\xd9"
        agent._latest_opt_jpeg = b"\xff\xd8OPT_JPEG\xff\xd9"

        with tempfile.TemporaryDirectory() as tmpdir:
            with mock.patch.object(da, "OUTBOX", Path(tmpdir)):
                res = agent.start_mission(
                    zones=[{"name": "Ahead", "fwd": 0.50, "right": 0.20}],
                    altitude_m=1.40,
                    hover_s=0.8,
                    gimbal_deg=-75.0,
                )
                self.assertTrue(res["started"])
                assert agent.mission_thread is not None
                agent.mission_thread.join(timeout=15.0)
                self.assertFalse(agent.mission_thread.is_alive())

                # Проверка безопасности: НИКОГДА не вызывался disarm в воздухе, выполнен штатный land()
                self.assertFalse(drone.disarmed_in_sky)
                self.assertGreaterEqual(drone.land_calls, 1)
                self.assertEqual(drone.get_fly_state(), "ON_LAND")

                # С nose_first=True (по умолчанию):
                # 1) Сначала вертикальный выход на высоту 1.44 м на месте (0.02, -0.03),
                # 2) Разворот НА МЕСТЕ (0.02, -0.03, 1.44) лицом к (0.22, 0.47) -> курс atan2(0.50, 0.20) = +68.20°,
                # 3) Перелёт СТРОГО ПЕРЕДОМ в (0.22, 0.47, 1.44) с курсом +68.20°!
                expected_heading = math.degrees(math.atan2(0.50, 0.20))
                zone_wps = [wp for wp in drone.waypoints if abs(wp[0] - 0.22) < 1e-3 and abs(wp[1] - 0.47) < 1e-3]
                self.assertGreaterEqual(len(zone_wps), 1)
                self.assertAlmostEqual(zone_wps[0][2], 0.04 + 1.40, places=5)
                self.assertAlmostEqual(zone_wps[0][3], expected_heading, places=2)

                # Проверка сохранённых кадров MAIN + OPT и метаданных run.json
                run_dir = Path(tmpdir) / agent.last_run_id
                self.assertTrue((run_dir / "frame_001.jpg").is_file())
                self.assertTrue((run_dir / "opt_001.jpg").is_file())
                run_data = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
                self.assertEqual(run_data["agent_version"], "v3-dualcam-softland")
                self.assertEqual(len(run_data["frames"]), 1)
                fmeta = run_data["frames"][0]
                self.assertEqual(fmeta["file"], "frame_001.jpg")
                self.assertEqual(fmeta["opt_file"], "opt_001.jpg")
                self.assertEqual(fmeta["nose_target_m"], [0.5, 0.2, 1.4])
                self.assertEqual(fmeta["target_room_m"], [0.2, 0.5, 1.4])

    def test_arbitrary_non_center_start_point_cross_cage_and_return_to_launch(self) -> None:
        # Дрон поставлен у входа сзади-слева (-0.55, -0.50), курс OPT повёрнут на +90° CCW
        drone = FakePioneer(yaw_deg=90.0)
        agent = da.DroneAgent(_drone=drone, _start_threads=False)
        agent._nav_ok_since = time.monotonic() - da.NAV_STABLE_BEFORE_TAKEOFF_S
        agent._latest_main_jpeg = b"\xff\xd8MAIN_JPEG\xff\xd9"
        agent._latest_opt_jpeg = b"\xff\xd8OPT_JPEG\xff\xd9"

        # До взлёта на земле радар сразу отображает выбранную точку старта
        agent.set_start_point(-0.55, -0.50)
        pre_st = agent.get_status()
        self.assertEqual(pre_st["start_nose"], [-0.55, -0.5])
        self.assertEqual(pre_st["nose_position"], [-0.55, -0.5, 0.03])

        with tempfile.TemporaryDirectory() as tmpdir:
            with mock.patch.object(da, "OUTBOX", Path(tmpdir)):
                # Полёт через всю клетку: Центр (0,0) -> Вперёд-Право (+0.50, +0.50) (диагональ > 1.45 м от старта!)
                res = agent.start_mission(
                    zones=[
                        {"name": "Центр", "fwd": 0.0, "right": 0.0},
                        {"name": "Вперёд-Право", "fwd": 0.50, "right": 0.50},
                    ],
                    altitude_m=1.30,
                    hover_s=0.8,
                    gimbal_deg=-60.0,
                    start_pos={"fwd": -0.55, "right": -0.50},
                )
                self.assertTrue(res["started"])
                assert agent.mission_thread is not None
                agent.mission_thread.join(timeout=20.0)
                self.assertFalse(agent.mission_thread.is_alive())

                # Никаких ошибок геофенсинга при пролёте 1.45 м через клетку от заднего угла к переднему!
                self.assertEqual(agent.last_error, "")
                self.assertEqual(agent.zones_done, 2)
                self.assertFalse(drone.disarmed_in_sky)
                self.assertGreaterEqual(drone.land_calls, 1)
                self.assertEqual(drone.get_fly_state(), "ON_LAND")

                # При takeoff FakePioneer ставит home = (0.02, -0.03, 0.04), yaw0 = 90°:
                # start_nose = (-0.55, -0.50) -> sdx = -0.50, sdy = -0.55 -> cage_center = (0.52, 0.52, 0.04)
                assert agent.cage_center is not None
                self.assertAlmostEqual(agent.cage_center[0], 0.52, places=4)
                self.assertAlmostEqual(agent.cage_center[1], 0.52, places=4)

                # Проверяем, что были посещены обе зоны (Центр 0.52,0.52 и Вперёд-Право 1.02,1.02),
                # причём перед сменой направления дрон разворачивался НА МЕСТЕ (XY не менялись во время поворота!)
                visited_center = any(abs(w[0] - 0.52) < 1e-3 and abs(w[1] - 0.52) < 1e-3 for w in drone.waypoints)
                visited_fr = any(abs(w[0] - 1.02) < 1e-3 and abs(w[1] - 1.02) < 1e-3 for w in drone.waypoints)
                returned_home = any(
                    idx > 2 and abs(w[0] - 0.02) < 1e-3 and abs(w[1] - (-0.03)) < 1e-3
                    for idx, w in enumerate(drone.waypoints)
                )
                self.assertTrue(visited_center)
                self.assertTrue(visited_fr)
                self.assertTrue(returned_home)

                # Проверка отсутствия полёта боком: на каждом горизонтальном перелёте (dist_xy > 0.10)
                # заданный yaw строго совпадает с вектором движения atan2(dy, dx)!
                prev_x, prev_y = 0.02, -0.03
                for wx, wy, _wz, wyaw, _wt in drone.waypoints:
                    step_xy = math.hypot(wx - prev_x, wy - prev_y)
                    if step_xy > 0.10:
                        move_ang = da.wrap_angle_deg(math.degrees(math.atan2(wy - prev_y, wx - prev_x)))
                        ang_err = abs(da.angle_diff_deg(wyaw, move_ang))
                        self.assertLessEqual(ang_err, 1.0, f"Обнаружен полёт боком: курс {wyaw}° vs вектор {move_ang}°")
                    prev_x, prev_y = wx, wy

    def test_manual_takeoff_nudge_and_watchdog_soft_land(self) -> None:
        drone = FakePioneer(yaw_deg=0.0)
        agent = da.DroneAgent(_drone=drone, _start_threads=False)
        agent._nav_ok_since = time.monotonic() - da.NAV_STABLE_BEFORE_TAKEOFF_S
        agent.manual_hover_timeout_s = 0.45  # Ускоренный таймаут для быстрого теста

        res = agent.manual_takeoff(altitude_m=1.20)
        self.assertTrue(res["started"])

        # Дожидаемся перехода в manual_hover
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and agent.mission_stage != "manual_hover":
            time.sleep(0.05)
        self.assertEqual(agent.mission_stage, "manual_hover")

        # Выполняем микро-сдвиг вперёд и поворот
        nres = agent.nudge(fwd_m=0.25, right_m=-0.10, up_m=0.15, yaw_deg=15.0)
        self.assertAlmostEqual(nres["yaw0_deg"], 15.0, places=1)
        self.assertEqual(drone.waypoints[-1][4], 2)  # time=2

        # Ждём срабатывания watchdog-автопосадки
        assert agent._manual_thread is not None
        agent._manual_thread.join(timeout=8.0)
        self.assertFalse(agent._manual_thread.is_alive())
        self.assertFalse(drone.disarmed_in_sky)
        self.assertGreaterEqual(drone.land_calls, 1)
        self.assertEqual(drone.get_fly_state(), "ON_LAND")
        self.assertFalse(agent.manual_hover_active)

    def test_http_endpoints_snapshots_mjpeg_and_status(self) -> None:
        drone = FakePioneer(yaw_deg=90.0, fly_state="IN_SKY", pos=(0.20, 0.50, 1.25))
        agent = da.DroneAgent(_drone=drone, _start_threads=False)
        agent.home = (0.0, 0.0, 0.05)
        agent.yaw0 = 90.0
        agent.telemetry.update({
            "fly_state": "IN_SKY",
            "battery_v": 8.12,
            "nav_system": "OPT",
            "nav_status": "OK",
            "position": [0.20, 0.50, 1.25],
            "orientation": [0.5, -1.0, 90.0],
            "velocity": [0.01, 0.02, 0.0],
            "yaw_deg": 90.0,
        })

        srv = da.ReusableHTTPServer(("127.0.0.1", 0), da.make_handler(agent))
        port = srv.server_address[1]
        srv_thread = threading.Thread(target=srv.serve_forever, daemon=True)
        srv_thread.start()
        try:
            # 1. GET /status проверяет все поля v3-dualcam-softland и обратный пересчёт nose_position
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3.0)
            conn.request("GET", "/status")
            resp = conn.getresponse()
            self.assertEqual(resp.status, 200)
            st = json.loads(resp.read().decode("utf-8"))
            conn.close()

            self.assertEqual(st["agent_version"], "v3-dualcam-softland")
            self.assertTrue(st["soft_land"])
            self.assertIn("opt_camera_ok", st)
            self.assertIn("opt_camera_fps", st)
            self.assertIn("servo_ok", st)
            self.assertIn("servo_holds", st)
            self.assertEqual(st["orientation"], [0.5, -1.0, 90.0])
            self.assertEqual(st["velocity"], [0.01, 0.02, 0.0])
            self.assertEqual(st["yaw0_deg"], 90.0)
            # При yaw0=90°: dx=+0.20 (вправо), dy=+0.50 (вперёд), dz=1.20
            self.assertEqual(st["nose_position"], [0.5, 0.2, 1.2])

            # 2. До появления кадров снапшоты отдают 503
            for path in ("/snapshot.jpg", "/snapshot/main.jpg", "/snapshot/opt.jpg"):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3.0)
                conn.request("GET", path)
                r = conn.getresponse()
                r.read()
                self.assertEqual(r.status, 503)
                conn.close()

            # 3. Загружаем тестовые JPEG для обеих камер и проверяем снапшоты + MJPEG поток
            main_bytes = b"\xff\xd8MAIN_FRAME_DATA\xff\xd9"
            opt_bytes = b"\xff\xd8OPT_FRAME_DATA\xff\xd9"
            with agent._main_frame_cond:
                agent._latest_main_jpeg = main_bytes
                agent._main_frame_seq += 1
                agent._main_frame_cond.notify_all()
            with agent._opt_frame_cond:
                agent._latest_opt_jpeg = opt_bytes
                agent._opt_frame_seq += 1
                agent._opt_frame_cond.notify_all()

            for path, expected in (
                ("/snapshot.jpg", main_bytes),
                ("/snapshot/main.jpg?t=123", main_bytes),
                ("/snapshot/opt.jpg?t=456", opt_bytes),
            ):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3.0)
                conn.request("GET", path)
                r = conn.getresponse()
                self.assertEqual(r.status, 200)
                self.assertEqual(r.read(), expected)
                conn.close()

            # Читаем первый кадр MJPEG потока OPT и резко разрываем соединение (проверка BrokenPipe/Disconnect)
            for mjpeg_path, expected in (
                ("/stream/main.mjpeg", main_bytes),
                ("/stream/opt.mjpeg", opt_bytes),
            ):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3.0)
                conn.request("GET", mjpeg_path)
                r = conn.getresponse()
                self.assertEqual(r.status, 200)
                self.assertIn("multipart/x-mixed-replace", r.getheader("Content-Type", ""))
                chunk = r.fp.read(len(expected) + 64)
                self.assertIn(b"--frame\r\n", chunk)
                self.assertIn(expected, chunk)
                conn.close()

            # 4. POST /gimbal и POST /flight/nudge через HTTP
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3.0)
            conn.request("POST", "/gimbal", body=json.dumps({"angle": -45.0}), headers={"Content-Type": "application/json"})
            r = conn.getresponse()
            gdata = json.loads(r.read().decode("utf-8"))
            conn.close()
            self.assertEqual(r.status, 200)
            self.assertEqual(gdata["angle"], -45.0)
            self.assertIn("servo_ok", gdata)

            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3.0)
            conn.request(
                "POST",
                "/flight/nudge",
                body=json.dumps({"fwd_m": 0.15, "right_m": 0.0, "up_m": 0.0, "yaw_deg": 0.0}),
                headers={"Content-Type": "application/json"},
            )
            r = conn.getresponse()
            ndata = json.loads(r.read().decode("utf-8"))
            conn.close()
            self.assertEqual(r.status, 200)
            self.assertTrue(ndata["ok"])
            # При yaw=90° шаг fwd=0.15 увеличил Y с 0.50 до 0.65
            self.assertAlmostEqual(ndata["target"][1], 0.65, places=3)
        finally:
            agent.close()
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
