"""
Бортовой HTTP-агент для Геоскан Пионер Мини 2 (PioneerOS / pioneer_sdk2 0.16.1).
Команда «Цундере» — tech-tsundere.

Объединяет в одном безопасном процессе без конфликтов за камеру/автопилот:
1. Живой RTSP-стрим камеры (CameraType.MAIN -> ImageViewer -> rtsp://10.42.0.1:8554/MAIN)
   + мгновенный HTTP JPEG-снапшот GET /snapshot.jpg.
2. Управление сервоподвесом камеры POST /gimbal {"angle": -80..30}.
3. Живую телеметрию GET /status (АКБ, FlyState, Nav, XYZ, относительные координаты, логи).
4. Безопасный автономный полёт по выбранным зонам клетки 3x3x3 м:
   - POST /mission/start  (фиксация OPT-нуля ПОСЛЕ взлёта, геофенсинг, постоянный yaw)
   - POST /mission/stop   (немедленная отмена маршрута + штатный LAND)
   - POST /land           (принудительная посадка в любой момент)
   - POST /led            (управление RGB-подсветкой)
"""

from __future__ import annotations

import argparse
from collections import deque
from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
from statistics import median
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

MAX_XY_GUARD_M = 1.00
MAX_Z_GUARD_M = 2.20
MIN_TAKEOFF_BATTERY_V = 7.50
SOFT_LAND_STAGE_Z_M = 0.55
SOFT_LAND_SPEED_MPS = 0.25
CRUISE_SPEED_MPS = 0.25
OUTBOX = Path.home() / "workspace" / "pioneer_kit" / "outbox"


def enum_name(val: Any) -> str:
    return getattr(val, "name", str(val)).split(".")[-1]


def finite_tuple(val: Any, size: int) -> Optional[Tuple[float, ...]]:
    if val is None or len(val) != size:
        return None
    out = tuple(float(x) for x in val)
    return out if all(math.isfinite(x) for x in out) else None


class DroneAgent:
    def __init__(self, tcp: str = "127.0.0.1:20556", stream_name: str = "MAIN", fps: int = 20) -> None:
        import cv2
        from pioneer_sdk2 import Camera, CameraType, Event, ImageViewer, Pioneer, ServoCamera, ServoPriority

        self._cv2 = cv2
        self._Event = Event
        self._ServoPriority = ServoPriority
        self.stream_name = stream_name
        self.target_fps = fps

        self.logs: deque[str] = deque(maxlen=40)
        self.log("Инициализация бортового агента...")

        self.drone = Pioneer(tcp=tcp, wait_callback=True, safety_command=True, logger=False)
        self.servo = ServoCamera()
        self.gimbal_deg = -80.0
        try:
            self.servo.set_angle(self.gimbal_deg, priority=ServoPriority.HIGH)
        except Exception as exc:
            self.log(f"Предупреждение подвеса: {exc}")

        self.camera = None
        self.viewer = None
        self.camera_ok = False
        self.camera_fps = 0.0
        self._latest_jpeg: Optional[bytes] = None
        self._frame_lock = threading.Lock()
        self._running = True

        self.emergency = threading.Event()
        self.stop_event = threading.Event()
        self._shock_event = threading.Event()
        self._force_immediate_land = threading.Event()
        self._land_lock = threading.Lock()
        self._landing_active = False
        for ev in (Event.LOW_VOLTAGE1, Event.LOW_VOLTAGE2, Event.LOW_CHARGE, Event.SHOCK):
            self.drone.subscribe(self._on_autopilot_event, ev)

        self.mission_thread: Optional[threading.Thread] = None
        self.mission_lock = threading.Lock()
        self.mission_active = False
        self.mission_stage = "idle"
        self.current_zone = ""
        self.zones_done = 0
        self.zones_total = 0
        self.last_error = ""
        self.last_run_id = ""

        self.home: Optional[Tuple[float, float, float]] = None
        self.yaw0 = 0.0
        self._tele_lock = threading.Lock()
        self.telemetry: Dict[str, Any] = {
            "fly_state": "UNKNOWN",
            "battery_v": None,
            "battery_temp_c": None,
            "nav_system": "UNKNOWN",
            "nav_status": "UNKNOWN",
            "position": None,
            "rel_position": None,
            "yaw_deg": 0.0,
            "dist_m": None,
            "time": time.time(),
        }

        # Старт камеры и фоновых потоков
        try:
            self.camera = Camera(CameraType.MAIN)
            self.viewer = ImageViewer()
            self.camera_ok = True
            self.log(f"Камера MAIN запущена -> rtsp://10.42.0.1:8554/{stream_name}")
        except Exception as exc:
            self.log(f"Ошибка запуска камеры: {exc}")

        self._cam_thread = threading.Thread(target=self._camera_loop, daemon=True)
        self._cam_thread.start()
        self._tele_thread = threading.Thread(target=self._telemetry_loop, daemon=True)
        self._tele_thread.start()

    def log(self, msg: str) -> None:
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        self.logs.append(line)
        print(line, flush=True)

    def _on_autopilot_event(self, *args: Any, **kwargs: Any) -> None:
        ev_str = " ".join(str(a) for a in args)
        if "SHOCK" in ev_str or "LOW_VOLTAGE2" in ev_str:
            self._shock_event.set()
        self.log(f"СОБЫТИЕ АВТОПИЛОТА ({ev_str or 'alert'})! Выполняю безопасную посадку.")
        self.emergency.set()
        self.stop_event.set()

    def _send_nowait(self, fn):
        prev = self.drone.wait_callback
        self.drone.wait_callback = False
        try:
            return fn()
        finally:
            self.drone.wait_callback = prev

    def _camera_loop(self) -> None:
        cv2 = self._cv2
        frames = 0
        fps_t0 = time.monotonic()
        while self._running:
            if self.camera is None:
                try:
                    from pioneer_sdk2 import Camera, CameraType, ImageViewer
                    self.camera = Camera(CameraType.MAIN)
                    if self.viewer is None:
                        self.viewer = ImageViewer()
                    self.camera_ok = True
                    self.log(f"Камера MAIN подключена -> rtsp://10.42.0.1:8554/{self.stream_name}")
                except Exception:
                    time.sleep(2.0)
                    continue
            try:
                frame = self.camera.get_cv_frame(timeout=2.0)
                if frame is None:
                    continue
                self.camera_ok = True
                if self.viewer is not None:
                    self.viewer.imshow(self.stream_name, frame, fps=self.target_fps)
                ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
                if ok:
                    with self._frame_lock:
                        self._latest_jpeg = jpg.tobytes()
                frames += 1
                now = time.monotonic()
                if now - fps_t0 >= 2.0:
                    self.camera_fps = round(frames / (now - fps_t0), 1)
                    frames = 0
                    fps_t0 = now
            except TimeoutError:
                self.camera_ok = False
            except Exception as exc:
                self.camera_ok = False
                self.log(f"Камера ошибка: {exc}")
                time.sleep(0.5)

    def _telemetry_loop(self) -> None:
        nav_refresh_t = 0.0
        nav_sys = "UNKNOWN"
        while self._running:
            try:
                now = time.monotonic()
                if now - nav_refresh_t > 5.0:
                    nav_sys = enum_name(self.drone.get_nav_system(update=True))
                    nav_refresh_t = now
                batt = self.drone.get_battery_status()
                bv = round(float(batt[0]), 3) if batt and batt[0] and math.isfinite(batt[0]) else None
                bt = round(float(batt[1]), 1) if batt and len(batt) > 1 and batt[1] is not None and math.isfinite(batt[1]) else None
                pos = finite_tuple(self.drone.get_local_position_lps(), 3)
                yaw = self.drone.get_local_yaw_lps()
                dist = self.drone.get_dist_sensor_data()
                st = enum_name(self.drone.get_fly_state())
                nav = enum_name(self.drone.get_nav_status_lps())
                rel = None
                if pos is not None and self.home is not None:
                    rel = (
                        round(pos[0] - self.home[0], 3),
                        round(pos[1] - self.home[1], 3),
                        round(pos[2] - self.home[2], 3),
                    )
                with self._tele_lock:
                    self.telemetry = {
                        "fly_state": st,
                        "battery_v": bv,
                        "battery_temp_c": bt,
                        "nav_system": nav_sys,
                        "nav_status": nav,
                        "position": [round(v, 3) for v in pos] if pos else None,
                        "rel_position": list(rel) if rel else None,
                        "yaw_deg": round(float(yaw), 1) if yaw is not None and math.isfinite(float(yaw)) else 0.0,
                        "dist_m": round(float(dist), 3) if dist is not None and math.isfinite(float(dist)) else None,
                        "time": time.time(),
                    }
            except Exception:
                pass
            time.sleep(0.20)

    def get_snapshot(self) -> Optional[bytes]:
        with self._frame_lock:
            return self._latest_jpeg

    def set_gimbal(self, angle: float) -> float:
        clamped = max(-80.0, min(30.0, float(angle)))
        ok = self.servo.set_angle(clamped, priority=self._ServoPriority.HIGH)
        if not ok:
            raise RuntimeError(f"Сервопривод отклонил угол {clamped}°")
        self.gimbal_deg = clamped
        self.log(f"Подвес камеры -> {clamped:.0f}°")
        return clamped

    def set_led(self, r: float, g: float, b: float) -> None:
        self.drone.led_control(255, max(0.0, min(1.0, r)), max(0.0, min(1.0, g)), max(0.0, min(1.0, b)))

    def get_status(self) -> Dict[str, Any]:
        with self._tele_lock:
            tele = dict(self.telemetry)
        return {
            **tele,
            "home": [round(v, 3) for v in self.home] if self.home else None,
            "gimbal_deg": self.gimbal_deg,
            "camera_ok": self.camera_ok,
            "camera_fps": self.camera_fps,
            "stream_rtsp": f"rtsp://10.42.0.1:8554/{self.stream_name}",
            "stream_webrtc": f"http://10.42.0.1:8889/{self.stream_name}/",
            "mission_active": self.mission_active,
            "mission_stage": self.mission_stage,
            "current_zone": self.current_zone,
            "zones_done": self.zones_done,
            "zones_total": self.zones_total,
            "last_error": self.last_error,
            "last_run_id": self.last_run_id,
            "soft_land": True,
            "agent_version": "soft-land-v2",
            "logs": list(self.logs),
        }

    def _soft_land(self, reason: str = "Штатная посадка") -> str:
        """
        Двухступенчатая мягкая посадка (никогда не вызывает disarm в воздухе!):
        1) Гасим горизонтальную скорость и плавно снижаемся по позиции до 0.55 м (0.25 м/с).
        2) Стабилизируемся 0.7 с над полом по оптическому потоку и лазерному дальномеру.
        3) Даём штатную команду land() с высоты 0.55 м и ждём ON_LAND.
        """
        with self._land_lock:
            self._landing_active = True
            self.mission_stage = "soft_landing"
            try:
                st = enum_name(self.drone.get_fly_state())
                if st == "ON_LAND":
                    self.log("Дрон уже на земле (ON_LAND).")
                    return "Already ON_LAND"
                if st == "ARMED":
                    self.drone.disarm()
                    self.log("Моторы сняты с арма на земле (DISARM).")
                    return "DISARM on ground"

                self.set_led(1.0, 0.55, 0.0)
                self.log(f"Мягкая посадка ({reason})...")

                # Шаг 1–2: плавное снижение до 0.55 м, если навигация исправна и нет удара/повторного СТОП
                nav = enum_name(self.drone.get_nav_status_lps())
                pos = finite_tuple(self.drone.get_local_position_lps(), 3)
                ground_z = self.home[2] if self.home is not None else 0.03
                if (
                    nav == "OK"
                    and pos is not None
                    and not self._shock_event.is_set()
                    and not self._force_immediate_land.is_set()
                ):
                    cur_x, cur_y, cur_z = pos
                    dist_m = self.drone.get_dist_sensor_data()
                    height_m = (
                        float(dist_m)
                        if (dist_m is not None and math.isfinite(float(dist_m)) and 0.05 < float(dist_m) < 3.5)
                        else max(0.0, cur_z - ground_z)
                    )
                    if height_m > SOFT_LAND_STAGE_Z_M + 0.15:
                        # Сначала гасим инерцию по XY на текущей высоте (0.6 с)
                        self.drone.go_to_local_point(cur_x, cur_y, cur_z, yaw=self.yaw0, time=1)
                        t_brake = time.monotonic() + 0.65
                        while time.monotonic() < t_brake and not self._force_immediate_land.is_set():
                            if enum_name(self.drone.get_fly_state()) != "IN_SKY":
                                break
                            time.sleep(0.08)

                        # Теперь плавно снижаемся до 0.55 м со скоростью ~0.25 м/с
                        pos2 = finite_tuple(self.drone.get_local_position_lps(), 3) or (cur_x, cur_y, cur_z)
                        target_z = min(pos2[2], ground_z + SOFT_LAND_STAGE_Z_M)
                        drop_m = max(0.1, pos2[2] - target_z)
                        desc_s = max(2, min(7, math.ceil(drop_m / SOFT_LAND_SPEED_MPS)))
                        self.log(f"Ступень 1: плавное снижение с {height_m:.2f} м до {SOFT_LAND_STAGE_Z_M:.2f} м ({desc_s} с)...")
                        self.drone.go_to_local_point(pos2[0], pos2[1], target_z, yaw=self.yaw0, time=int(desc_s))

                        t_end = time.monotonic() + desc_s + 2.0
                        while time.monotonic() < t_end and not self._force_immediate_land.is_set():
                            if enum_name(self.drone.get_fly_state()) != "IN_SKY":
                                break
                            if enum_name(self.drone.get_nav_status_lps()) != "OK":
                                self.log("Навигация ослабла — перехожу сразу к финальной посадке land().")
                                break
                            p_now = finite_tuple(self.drone.get_local_position_lps(), 3)
                            d_now = self.drone.get_dist_sensor_data()
                            h_now = (
                                float(d_now)
                                if (d_now is not None and math.isfinite(float(d_now)) and 0.05 < float(d_now) < 3.5)
                                else ((p_now[2] - ground_z) if p_now else 9.9)
                            )
                            if h_now <= SOFT_LAND_STAGE_Z_M + 0.12:
                                break
                            time.sleep(0.10)

                        # Короткая стабилизация перед касанием пола
                        if not self._force_immediate_land.is_set() and enum_name(self.drone.get_fly_state()) == "IN_SKY":
                            self.log("Ступень 2: выравнивание над полом (0.7 с)...")
                            t_hold = time.monotonic() + 0.7
                            while time.monotonic() < t_hold and not self._force_immediate_land.is_set():
                                if enum_name(self.drone.get_fly_state()) != "IN_SKY":
                                    break
                                time.sleep(0.08)

                # Шаг 3: финальное мягкое приземление штатным land()
                if enum_name(self.drone.get_fly_state()) == "IN_SKY":
                    self.log("Ступень 3: финальное мягкое приземление (LAND)...")
                    self._send_nowait(self.drone.land)
                    end_t = time.monotonic() + 18.0
                    while time.monotonic() < end_t:
                        if enum_name(self.drone.get_fly_state()) == "ON_LAND":
                            self.log("Мягкая посадка завершена (ON_LAND) ✓")
                            return "Soft landed (ON_LAND)"
                        time.sleep(0.15)
                    self.log("Ожидание ON_LAND истекло (команда LAND уже активна).")
                    return "LAND sent"
                return f"Final state: {enum_name(self.drone.get_fly_state())}"
            finally:
                self._landing_active = False
                self._force_immediate_land.clear()
                self.set_led(0.0, 1.0, 0.0)
                if self.mission_stage == "soft_landing":
                    self.mission_stage = "idle"

    def stop_and_land(self) -> str:
        self.stop_event.set()
        st = enum_name(self.drone.get_fly_state())
        if self._landing_active:
            self.log("Повторный СТОП во время снижения -> ускоренный LAND (без отключения моторов в воздухе).")
            self._force_immediate_land.set()
            if st == "IN_SKY":
                self._send_nowait(self.drone.land)
            return "Immediate LAND sent"
        self.log("КОМАНДА СТОП -> запускаю мягкую посадку!")
        if self.mission_active:
            # _run_mission_worker немедленно выйдет из цикла (<=0.1с) и вызовет _soft_land()
            return "Soft landing triggered"
        if st == "IN_SKY":
            threading.Thread(target=self._soft_land, args=("Ручной СТОП",), daemon=True).start()
            return "Soft landing started"
        if st == "ARMED":
            self.drone.disarm()
            return "DISARM sent"
        return f"Already {st}"

    def start_mission(self, zones: List[Dict[str, Any]], altitude_m: float = 1.6,
                      hover_s: float = 2.0, gimbal_deg: float = -80.0) -> Dict[str, Any]:
        with self.mission_lock:
            if self.mission_active:
                raise RuntimeError("Миссия уже выполняется! Сначала нажмите СТОП.")
            if not zones:
                raise ValueError("Выберите хотя бы одну зону для облёта.")
            alt = max(0.85, min(2.05, float(altitude_m)))
            hover = max(0.8, min(6.0, float(hover_s)))
            # Валидация всех зон внутри безопасного квадрата клетки (запас до сетки >= 0.8 м)
            clean_zones = []
            for z in zones:
                zx = max(-0.70, min(0.70, float(z["x"])))
                zy = max(-0.70, min(0.70, float(z["y"])))
                clean_zones.append({"name": str(z.get("name", f"({zx:+.2f},{zy:+.2f})")), "x": zx, "y": zy})

            self.emergency.clear()
            self.stop_event.clear()
            self._shock_event.clear()
            self._force_immediate_land.clear()
            self.last_error = ""
            self.home = None
            self.mission_active = True
            self.mission_stage = "starting"
            self.zones_done = 0
            self.zones_total = len(clean_zones)
            self.current_zone = ""
            self.mission_thread = threading.Thread(
                target=self._run_mission_worker,
                args=(clean_zones, alt, hover, gimbal_deg),
                daemon=True,
            )
            self.mission_thread.start()
            return {"started": True, "zones": len(clean_zones), "altitude_m": alt}

    def _check_safe(self, airborne: bool = True) -> Tuple[float, float, float]:
        if self.stop_event.is_set() or self.emergency.is_set():
            raise InterruptedError("Остановлено оператором или защитой")
        nav = enum_name(self.drone.get_nav_status_lps())
        pos = finite_tuple(self.drone.get_local_position_lps(), 3)
        st = enum_name(self.drone.get_fly_state())
        if nav != "OK" or pos is None:
            raise RuntimeError(f"Потеряна навигация: {nav}")
        if airborne and st != "IN_SKY":
            raise RuntimeError(f"Дрон не в воздухе: {st}")
        if self.home is not None:
            dx, dy, dz = pos[0] - self.home[0], pos[1] - self.home[1], pos[2] - self.home[2]
            if abs(dx) > MAX_XY_GUARD_M or abs(dy) > MAX_XY_GUARD_M:
                raise RuntimeError(f"Выход за геофенсинг XY: ({dx:+.2f}, {dy:+.2f}) м")
            if dz > MAX_Z_GUARD_M or dz < -0.35:
                raise RuntimeError(f"Выход за геофенсинг Z: {dz:.2f} м")
        return pos

    def _run_mission_worker(self, zones: List[Dict[str, Any]], altitude_m: float,
                            hover_s: float, gimbal_deg: float) -> None:
        took_off = False
        run_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
        run_dir = OUTBOX / run_id
        frames_meta: List[Dict[str, Any]] = []
        try:
            OUTBOX.mkdir(parents=True, exist_ok=True)
            run_dir.mkdir(parents=True, exist_ok=True)
            self.last_run_id = run_id

            self.mission_stage = "preflight"
            nav_sys = enum_name(self.drone.get_nav_system(update=True))
            batt = self.drone.get_battery_status()
            if nav_sys not in ("OPT", "LPS"):
                raise RuntimeError(f"Неверная навигация: {nav_sys} (нужна OPT или LPS)")
            if not batt or batt[0] < MIN_TAKEOFF_BATTERY_V:
                raise RuntimeError(f"Низкий заряд АКБ: {batt[0] if batt else 'нет данных'} V (< {MIN_TAKEOFF_BATTERY_V} V)")
            if enum_name(self.drone.get_fly_state()) != "ON_LAND":
                raise RuntimeError("Дрон не на земле (ON_LAND)")

            self.set_gimbal(gimbal_deg)
            samples = []
            for _ in range(5):
                samples.append(self._check_safe(airborne=False))
                time.sleep(0.10)
            ground_z = median(p[2] for p in samples)

            # ARM + TAKEOFF
            self.mission_stage = "takeoff"
            self.set_led(0.0, 0.8, 1.0)
            self.log(f"Взлёт на {altitude_m:.2f} м (АКБ {batt[0]:.2f} V, зон: {len(zones)})...")
            if not self.drone.arm(timeout=5, retries=1):
                raise RuntimeError("ARM отклонён (проверьте SwB / Copter_flyWithoutRc)")
            time.sleep(0.4)
            took_off = True
            if not self._send_nowait(self.drone.takeoff):
                raise RuntimeError("TAKEOFF отклонён")

            tk_end = time.monotonic() + 10.0
            while time.monotonic() < tk_end:
                if self.stop_event.is_set():
                    raise InterruptedError("Стоп во время взлёта")
                if enum_name(self.drone.get_fly_state()) == "IN_SKY":
                    break
                time.sleep(0.12)
            else:
                raise TimeoutError("Таймаут подтверждения IN_SKY")

            time.sleep(0.8)
            # ВАЖНО: фиксируем home XY ПОСЛЕ взлёта (OPT обнуляет локальные XY при взлёте!)
            air_pos = self._check_safe(airborne=True)
            self.home = (air_pos[0], air_pos[1], ground_z)
            self.yaw0 = float(self.drone.get_local_yaw_lps() or 0.0)
            self.log(f"В воздухе! Ноль зафиксирован: ({self.home[0]:.2f}, {self.home[1]:.2f}), yaw={self.yaw0:.1f}°")

            # Облёт по выбранным зонам (строго постоянный yaw = yaw0, без дрейфа!)
            for idx, zone in enumerate(zones, start=1):
                zx, zy, zname = zone["x"], zone["y"], zone["name"]
                self.mission_stage = f"zone_{idx:02d}"
                self.current_zone = zname
                tx, ty, tz = self.home[0] + zx, self.home[1] + zy, self.home[2] + altitude_m
                cur = self._check_safe(airborne=True)
                dist = math.dist(cur, (tx, ty, tz))
                travel_s = max(3, min(7, math.ceil(dist / CRUISE_SPEED_MPS)))
                self.set_led(0.2, 0.5, 1.0)
                self.log(f"Зона {idx}/{len(zones)} [{zname}] -> ({zx:+.2f}, {zy:+.2f}, {altitude_m:.2f}) [{travel_s}s]")
                self.drone.go_to_local_point(tx, ty, tz, yaw=self.yaw0, time=int(travel_s))

                t_start = time.monotonic()
                t_deadline = t_start + travel_s + 3.5
                while time.monotonic() < t_deadline:
                    p = self._check_safe(airborne=True)
                    if time.monotonic() >= t_start + max(1.0, travel_s * 0.7) and math.dist(p, (tx, ty, tz)) <= 0.18:
                        break
                    time.sleep(0.10)

                # Зависание и фото для карты/YOLO
                self.set_led(0.0, 1.0, 0.3)
                hover_end = time.monotonic() + hover_s
                while time.monotonic() < hover_end:
                    self._check_safe(airborne=True)
                    time.sleep(0.10)

                jpg = self.get_snapshot()
                if jpg:
                    fname = f"frame_{idx:03d}.jpg"
                    (run_dir / fname).write_bytes(jpg)
                    p_now = self._check_safe(airborne=True)
                    frames_meta.append({
                        "file": fname,
                        "bytes": len(jpg),
                        "sha256": hashlib.sha256(jpg).hexdigest(),
                        "zone": zname,
                        "target_room_m": [zx, zy, altitude_m],
                        "position_m": [round(v, 3) for v in p_now],
                        "time": time.time(),
                    })
                    self.log(f"Снимок {fname} в зоне [{zname}] сохранён")
                self.zones_done = idx

            # Плавный возврат в центр (0, 0) перед мягкой посадкой
            self.mission_stage = "return_center"
            self.current_zone = "Возврат в центр"
            self.set_led(1.0, 0.8, 0.0)
            cur = self._check_safe(airborne=True)
            tx, ty, tz = self.home[0], self.home[1], self.home[2] + min(altitude_m, 1.15)
            ret_s = max(3, min(6, math.ceil(math.dist(cur, (tx, ty, tz)) / CRUISE_SPEED_MPS)))
            self.drone.go_to_local_point(tx, ty, tz, yaw=self.yaw0, time=int(ret_s))
            t_end = time.monotonic() + ret_s + 2.5
            while time.monotonic() < t_end:
                p = self._check_safe(airborne=True)
                if math.dist(p, (tx, ty, tz)) <= 0.16:
                    break
                time.sleep(0.10)

            self.mission_stage = "complete"
            self.log("Все зоны облетены! Начинаю двухступенчатую мягкую посадку...")

        except InterruptedError as exc:
            self.last_error = str(exc)
            self.mission_stage = "stopped"
            self.log(f"Останов: {exc}")
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            self.mission_stage = "error"
            self.log(f"Ошибка миссии: {self.last_error}")
        finally:
            try:
                (run_dir / "run.json").write_text(json.dumps({
                    "mode": "survey",
                    "stage": self.mission_stage,
                    "finished": True,
                    "capture_complete": bool(frames_meta),
                    "latest": self.get_status(),
                    "frames": frames_meta,
                }, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                pass
            try:
                st = enum_name(self.drone.get_fly_state())
                if took_off or st == "IN_SKY":
                    self._soft_land(reason=self.mission_stage or "Завершение миссии")
                elif st == "ARMED":
                    self.drone.disarm()
            finally:
                self.set_led(0.0, 1.0, 0.0)
                self.mission_active = False
                if self.mission_stage in ("landing", "soft_landing"):
                    self.mission_stage = "idle"

    def close(self) -> None:
        self._running = False
        if self.viewer is not None:
            try:
                self.viewer.close()
            except Exception:
                pass
        if self.camera is not None:
            try:
                self.camera.stop()
            except Exception:
                pass
        try:
            self.drone.close_connection()
        except Exception:
            pass


def make_handler(agent: DroneAgent):
    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, data: Dict[str, Any], status: int = 200) -> None:
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            if self.path == "/status":
                self._send_json(agent.get_status())
            elif self.path == "/snapshot.jpg":
                jpg = agent.get_snapshot()
                if not jpg:
                    self.send_error(503, "No frame yet")
                    return
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(len(jpg)))
                self.end_headers()
                self.wfile.write(jpg)
            else:
                self.send_error(404)

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length) or b"{}")
            try:
                if self.path == "/gimbal":
                    ang = agent.set_gimbal(body.get("angle", -80))
                    self._send_json({"ok": True, "angle": ang})
                elif self.path == "/led":
                    agent.set_led(float(body.get("r", 0)), float(body.get("g", 0)), float(body.get("b", 0)))
                    self._send_json({"ok": True})
                elif self.path == "/mission/start":
                    res = agent.start_mission(
                        zones=body.get("zones", []),
                        altitude_m=float(body.get("altitude_m", 1.6)),
                        hover_s=float(body.get("hover_s", 2.0)),
                        gimbal_deg=float(body.get("gimbal_deg", agent.gimbal_deg)),
                    )
                    self._send_json({"ok": True, **res})
                elif self.path in ("/mission/stop", "/land"):
                    msg = agent.stop_and_land()
                    self._send_json({"ok": True, "message": msg})
                else:
                    self.send_error(404)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)

        def log_message(self, fmt: str, *args: Any) -> None:
            return

    return Handler


class ReusableHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True


def main() -> None:
    parser = argparse.ArgumentParser(description="Бортовой агент Pioneer Mini 2 (камера + подвес + полёт по зонам)")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8866)
    parser.add_argument("--stream", default="MAIN")
    parser.add_argument("--fps", type=int, default=20)
    args = parser.parse_args()

    Path("/tmp/drone_agent.pid").write_text(str(os.getpid()), encoding="utf-8")
    agent = DroneAgent(stream_name=args.stream, fps=args.fps)
    srv = ReusableHTTPServer((args.host, args.port), make_handler(agent))
    print(f"[drone_agent] Ready on http://{args.host}:{args.port} (RTSP: {args.stream})", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        agent.close()


if __name__ == "__main__":
    main()
