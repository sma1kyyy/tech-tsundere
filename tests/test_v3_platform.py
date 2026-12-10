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
from pioneer_kit.drone_agent import (
    angle_diff_deg,
    compute_cage_net_ahead_m,
    compute_heading_to_point_deg,
    compute_nudge_target,
    normalize_start_pos,
    nose_to_sdk_offset,
    sdk_offset_to_nose,
)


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

    def test_default_gimbal_and_status_parity_fields(self) -> None:
        # По умолчанию передняя камера MAIN смотрит строго прямо по курсу (+10° = горизонт 0°)
        self.assertAlmostEqual(self.sim.gimbal_deg, 10.0, places=4)
        self.assertAlmostEqual(self.sim.target_gimbal_deg, 10.0, places=4)

        st = self.sim.get_status()
        self.assertAlmostEqual(st["gimbal_deg"], 10.0, places=4)
        self.assertIs(st["no_mpph264_conflict"], True)
        self.assertIs(st["main_shm_ready"], True)
        self.assertIs(st["opt_shm_ready"], True)
        self.assertIs(st["preflight_ready"], True)
        self.assertEqual(st["preflight_blockers"], [])

    def test_arbitrary_start_point_and_manual_obstacle_brake(self) -> None:
        # 1. Произвольная точка старта не в центре клетки + проверка зажатия в [-0.85, +0.85] м
        sp_res = self.sim.set_start_point(0.45, -0.35)
        self.assertTrue(sp_res["ok"])
        self.assertEqual(sp_res["start_nose"], [0.45, -0.35])

        st_ground = self.sim.get_status()
        self.assertEqual(st_ground["start_nose"], [0.45, -0.35])
        self.assertEqual(st_ground["nose_position"], [0.45, -0.35, 0.03])
        self.assertAlmostEqual(st_ground["net_ahead_m"], 1.05, places=3)

        clamped_res = self.sim.set_start_point(1.45, -1.30)
        self.assertEqual(clamped_res["start_nose"], [0.85, -0.85])

        # 2. Взлёт с произвольной нецентральной точки (-0.40, +0.30) м
        self.sim.set_start_point(-0.40, 0.30)
        tk_res = self.sim.takeoff_hover(1.20)
        self.assertTrue(tk_res["ok"])
        self.assertEqual(tk_res["start_nose"], [-0.40, 0.30])
        self.assertAlmostEqual(self.sim.fwd_m, -0.40, places=2)
        self.assertAlmostEqual(self.sim.right_m, 0.30, places=2)

        # 3. Шаг вперёд-вправо и немедленное торможение на месте по курсу камеры MAIN
        nudge_res = self.sim.nudge(fwd_m=0.35, right_m=0.30, yaw_deg=20.0)
        self.assertTrue(nudge_res["ok"])

        brake_res = self.sim.obstacle_brake()
        self.assertEqual(brake_res, {"ok": True, "braked": True})

        st_braked = self.sim.get_status()
        self.assertEqual(st_braked["fly_state"], "IN_SKY")
        self.assertEqual(st_braked["velocity"], [0.0, 0.0, 0.0])
        self.assertTrue(
            any("🛑 Торможение на месте по курсу камеры MAIN" in line for line in st_braked["logs"]),
            msg=f"Запись о торможении не найдена в логах: {st_braked['logs']}",
        )
        held_f, held_r, held_z = st_braked["nose_position"]
        time.sleep(0.18)
        st_hold = self.sim.get_status()
        self.assertEqual(st_hold["fly_state"], "IN_SKY")
        self.assertAlmostEqual(st_hold["nose_position"][0], held_f, delta=0.02)
        self.assertAlmostEqual(st_hold["nose_position"][1], held_r, delta=0.02)
        self.assertAlmostEqual(st_hold["nose_position"][2], held_z, delta=0.10)

    def test_nose_first_mission_turn_in_place_and_obstacle_brake(self) -> None:
        # Стартуем не из центра клетки (-0.30, -0.30) к боковой зоне (-0.30, +0.45):
        # вектор смещения направлен строго вправо (+right -> курс -90° в FLU CCW)
        res = self.sim.start_mission(
            zones=[{"name": "Правый сектор", "fwd": -0.30, "right": 0.45}],
            altitude_m=0.85,
            hover_s=2.5,
            gimbal_deg=10.0,
            start_pos={"fwd": -0.30, "right": -0.30},
            nose_first=True,
        )
        self.assertTrue(res["ok"])
        self.assertTrue(res["nose_first"])
        self.assertEqual(res["start_nose"], [-0.30, -0.30])

        # Во время активной миссии preflight_ready обязан быть False с понятной причиной блокировки
        st_active = self.sim.get_status()
        self.assertTrue(st_active["mission_active"])
        self.assertFalse(st_active["preflight_ready"])
        self.assertEqual(st_active["preflight_blockers"], ["Выполняется активная миссия"])

        # Дожидаемся фазы разворота на месте и начала движения носом к зоне
        saw_turn_stage = False
        turn_xy_drift = 0.0
        reached_forward_leg = False
        deadline = time.monotonic() + 5.5
        while time.monotonic() < deadline:
            st = self.sim.get_status()
            stage = st["mission_stage"]
            if stage == "turn_zone_01":
                saw_turn_stage = True
                nf, nr, _ = st["nose_position"]
                turn_xy_drift = max(turn_xy_drift, math.hypot(nf - (-0.30), nr - (-0.30)))
            elif stage == "zone_01":
                reached_forward_leg = True
                break
            time.sleep(0.04)

        st_leg = self.sim.get_status()
        logs_joined = "\n".join(st_leg["logs"])
        self.assertTrue(saw_turn_stage or "Разворот на месте" in logs_joined)
        self.assertLess(turn_xy_drift, 0.08, "Во время разворота на месте дрон не должен смещаться боком по XY")
        self.assertTrue(reached_forward_leg, f"Не дождались перехода к полёту передом: stage={st_leg['mission_stage']}")
        self.assertLess(
            abs(angle_diff_deg(-90.0, st_leg["yaw_deg"])),
            12.0,
            msg=f"Ожидался разворот носом на -90°, получен yaw={st_leg['yaw_deg']}°",
        )
        self.assertIn("Полёт ПЕРЕДОМ [Правый сектор]", logs_joined)

        # Даём дрону немного продвинуться по курсу и вызываем obstacle_brake() без аварийного падения
        time.sleep(0.20)
        brake_res = self.sim.obstacle_brake()
        self.assertEqual(brake_res, {"ok": True, "braked": True})

        st_braked = self.sim.get_status()
        self.assertEqual(st_braked["fly_state"], "IN_SKY")
        self.assertFalse(st_braked["mission_active"])
        self.assertTrue(st_braked["preflight_ready"])
        self.assertEqual(st_braked["preflight_blockers"], [])
        self.assertTrue(any("🛑 Торможение на месте по курсу камеры MAIN" in line for line in st_braked["logs"]))

        bf, br, bz = st_braked["nose_position"]
        time.sleep(0.25)
        st_after = self.sim.get_status()
        self.assertEqual(st_after["fly_state"], "IN_SKY")
        self.assertAlmostEqual(st_after["nose_position"][0], bf, delta=0.03)
        self.assertAlmostEqual(st_after["nose_position"][1], br, delta=0.03)
        self.assertAlmostEqual(st_after["nose_position"][2], bz, delta=0.05)
        self.assertLess(st_after["nose_position"][1], 0.35, "После obstacle_brake() движение к зоне должно остановиться")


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

    def test_angle_diff_and_compute_heading_to_point_deg(self) -> None:
        self.assertAlmostEqual(angle_diff_deg(0.0, 0.0), 0.0, places=7)
        self.assertAlmostEqual(angle_diff_deg(25.0, -15.0), 40.0, places=7)
        self.assertAlmostEqual(angle_diff_deg(-170.0, 170.0), 20.0, places=7)
        self.assertAlmostEqual(angle_diff_deg(170.0, -170.0), -20.0, places=7)
        self.assertAlmostEqual(angle_diff_deg(180.0, 0.0), 180.0, places=7)
        self.assertAlmostEqual(angle_diff_deg(-180.0, 0.0), 180.0, places=7)
        self.assertAlmostEqual(angle_diff_deg(540.0, 180.0), 0.0, places=7)

        # Основные направления FLU: +X -> 0°, +Y (влево) -> +90°, -Y (вправо) -> -90°, -X -> +180°
        self.assertAlmostEqual(compute_heading_to_point_deg(0.0, 0.0, 0.6, 0.0, -33.0), 0.0, places=7)
        self.assertAlmostEqual(compute_heading_to_point_deg(0.0, 0.0, 0.0, 0.6, 0.0), 90.0, places=7)
        self.assertAlmostEqual(compute_heading_to_point_deg(0.0, 0.0, 0.0, -0.6, 0.0), -90.0, places=7)
        self.assertAlmostEqual(compute_heading_to_point_deg(0.0, 0.0, -0.6, 0.0, 0.0), 180.0, places=7)
        self.assertAlmostEqual(compute_heading_to_point_deg(0.2, -0.3, 0.7, 0.2, 0.0), 45.0, places=7)

        # При микроскопическом шаге (< 0.06 м) сохраняется нормализованный fallback_yaw_deg
        self.assertAlmostEqual(compute_heading_to_point_deg(1.0, 2.0, 1.02, 2.02, -195.0), 165.0, places=7)

    def test_compute_cage_net_ahead_m(self) -> None:
        # Из центра клетки 3.0 x 3.0 м (half_cage_m = 1.50 м)
        self.assertAlmostEqual(compute_cage_net_ahead_m(0.0, 0.0, 0.0), 1.50, places=3)
        self.assertAlmostEqual(compute_cage_net_ahead_m(0.0, 0.0, 90.0), 1.50, places=3)
        self.assertAlmostEqual(compute_cage_net_ahead_m(0.0, 0.0, -90.0), 1.50, places=3)
        self.assertAlmostEqual(compute_cage_net_ahead_m(0.0, 0.0, 180.0), 1.50, places=3)
        self.assertAlmostEqual(compute_cage_net_ahead_m(0.0, 0.0, 45.0), round(1.50 * math.sqrt(2.0), 3), places=3)

        # Из смещённой точки (fwd=+0.65 м, right=-0.40 м):
        # вперёд (0°) -> 0.85 м, назад (180°) -> 2.15 м, влево (+90° к right=-1.50) -> 1.10 м, вправо (-90° к right=+1.50) -> 1.90 м
        self.assertAlmostEqual(compute_cage_net_ahead_m(0.65, -0.40, 0.0), 0.85, places=3)
        self.assertAlmostEqual(compute_cage_net_ahead_m(0.65, -0.40, 180.0), 2.15, places=3)
        self.assertAlmostEqual(compute_cage_net_ahead_m(0.65, -0.40, 90.0), 1.10, places=3)
        self.assertAlmostEqual(compute_cage_net_ahead_m(0.65, -0.40, -90.0), 1.90, places=3)

        # Зажатие минимума при выходе к самой сетке
        self.assertAlmostEqual(compute_cage_net_ahead_m(1.60, 0.0, 0.0), 0.05, places=3)

    def test_normalize_start_pos(self) -> None:
        self.assertEqual(normalize_start_pos(None, default=(0.25, -0.35)), (0.25, -0.35))
        self.assertEqual(normalize_start_pos({"fwd": 0.42, "right": -0.38}), (0.42, -0.38))
        self.assertEqual(normalize_start_pos({"x": -0.30, "y": 0.55}), (0.55, -0.30))
        self.assertEqual(normalize_start_pos([1.40, -1.25]), (0.85, -0.85))
        self.assertEqual(normalize_start_pos((-0.90, 0.90), max_offset_m=0.50), (-0.50, 0.50))

        with self.assertRaises(ValueError):
            normalize_start_pos("invalid")
        with self.assertRaises(ValueError):
            normalize_start_pos([0.1])

    def test_compute_nudge_target_with_arbitrary_cage_center(self) -> None:
        # Произвольный центр клетки в SDK LPS: cage_center=(10.0, -5.0, 0.10), курс клетки cage_yaw0_deg=90.0°.
        # Пусть дрон стартовал НЕ в центре клетки: start_nose=(+0.55, -0.55) м относительно центра клетки.
        cage_center = (10.0, -5.0, 0.10)
        cage_yaw0 = 90.0
        sdx, sdy = nose_to_sdk_offset(0.55, -0.55, cage_yaw0)
        home = (cage_center[0] + sdx, cage_center[1] + sdy, cage_center[2])
        cur_pos = (home[0], home[1], cage_center[2] + 1.25)

        # 1. Шаг к ближней стенке (+0.35 вперёд, -0.35 влево) обязан зажаться на ±0.70 м от cage_center (а не от home!)
        near_wall = compute_nudge_target(
            cur_pos=cur_pos,
            home=home,
            cur_yaw_deg=90.0,
            yaw0_deg=90.0,
            fwd_m=0.35,
            right_m=-0.35,
            up_m=1.10,
            yaw_deg=40.0,
            cage_center=cage_center,
            cage_yaw0_deg=cage_yaw0,
        )
        tx, ty, tz = near_wall["target"]
        cfwd, cright = sdk_offset_to_nose(tx - cage_center[0], ty - cage_center[1], cage_yaw0)
        self.assertAlmostEqual(cfwd, 0.70, places=3)
        self.assertAlmostEqual(cright, -0.70, places=3)
        # Высота зажата в [0.65, 2.00] над полом cage_center[2]=0.10 (единичный шаг Z ограничен 0.30 м -> 1.25+0.30=1.55)
        self.assertAlmostEqual(tz, cage_center[2] + 1.55, places=3)
        # Шаг курса зажат до +25.0° -> 90.0 + 25.0 = 115.0°
        self.assertAlmostEqual(near_wall["yaw0_deg"], 115.0, places=4)

        # 2. Серия шагов в противоположную сторону клетки (назад и вправо через центр клетки)
        # должна свободно проходить дальше 0.70 м от home вплоть до (-0.70, +0.70) м относительно cage_center
        pos = cur_pos
        for _ in range(5):
            plan = compute_nudge_target(
                cur_pos=pos,
                home=home,
                cur_yaw_deg=90.0,
                yaw0_deg=90.0,
                fwd_m=-0.35,
                right_m=0.35,
                up_m=-0.30,
                yaw_deg=0.0,
                cage_center=cage_center,
                cage_yaw0_deg=cage_yaw0,
            )
            pos = plan["target"]

        opp_fwd, opp_right = sdk_offset_to_nose(pos[0] - cage_center[0], pos[1] - cage_center[1], cage_yaw0)
        self.assertAlmostEqual(opp_fwd, -0.70, places=3)
        self.assertAlmostEqual(opp_right, 0.70, places=3)
        self.assertAlmostEqual(pos[2], cage_center[2] + 0.65, places=3)
        self.assertGreater(math.hypot(pos[0] - home[0], pos[1] - home[1]), 1.50)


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
