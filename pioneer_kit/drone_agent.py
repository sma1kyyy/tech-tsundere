"""
Бортовой HTTP-агент для Геоскан Пионер Мини 2 (PioneerOS / pioneer_sdk2 0.16.1).
Версия: v3-dualcam-softland — Команда «Цундере» (tech-tsundere).

Объединяет в одном отказоустойчивом процессе без конфликтов за камеры, серво и автопилот:
1. Одновременную работу двух камер (CameraType.MAIN + CameraType.OPT):
   - MAIN (1080x720 цветная OV13B10 на 1-осевом подвесе) -> RTSP (ImageViewer) + JPEG (q=82)
     + GET /snapshot.jpg, GET /snapshot/main.jpg, GET /stream/main.mjpeg.
   - OPT (1280x800 нижняя -90° OV9281 из /tmp/optcamera) в независимом потоке (без ImageViewer,
     чтобы исключить конкуренцию за аппаратный H.264-энкодер RK3576) -> JPEG (q=80)
     + GET /snapshot/opt.jpg, GET /stream/opt.mjpeg.
2. Непрерывное удержание угла сервоподвеса (ServoCamera каждые 0.40 с против истечения lease
   pm2-ctrl-server / RC) POST /gimbal + наземный тест прогона POST /gimbal/sweep.
3. Полное решение «ухода боком в сетку» — точный переход координат относительно НОСА дрона
   в локальную FLU-систему автопилота (nose_to_sdk_offset / sdk_offset_to_nose) по yaw0 после взлёта.
4. Автономный облёт зон клетки 3x3x3 м (POST /mission/start) с сохранением пар кадров MAIN + OPT,
   ручной управляемый взлёт и микро-сдвиги (POST /flight/takeoff, POST /flight/nudge)
   с watchdog-таймером бездействия 75 с и двухступенчатой мягкой посадкой (_soft_land,
   строгий запрет disarm() в воздухе).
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

AGENT_VERSION = "v3-dualcam-softland"

MAX_XY_GUARD_M = 1.00
MAX_Z_GUARD_M = 2.20
ZONE_MAX_OFFSET_M = 0.60
MIN_TAKEOFF_BATTERY_V = 7.50
SOFT_LAND_STAGE_Z_M = 0.55
SOFT_LAND_SPEED_MPS = 0.25
CRUISE_SPEED_MPS = 0.25

GIMBAL_MIN_DEG = -80.0
GIMBAL_MAX_DEG = 30.0
SERVO_HOLD_INTERVAL_S = 0.40

MANUAL_HOVER_TIMEOUT_S = 75.0
MANUAL_TAKEOFF_ALT_MIN_M = 0.85
MANUAL_TAKEOFF_ALT_MAX_M = 1.90
NUDGE_STEP_XY_MAX_M = 0.35
NUDGE_STEP_Z_MAX_M = 0.30
NUDGE_STEP_YAW_MAX_DEG = 25.0
NUDGE_HOME_XY_MAX_M = 0.70
NUDGE_HOME_Z_MIN_M = 0.65
NUDGE_HOME_Z_MAX_M = 2.00

OUTBOX = Path.home() / "workspace" / "pioneer_kit" / "outbox"


def enum_name(val: Any) -> str:
    return getattr(val, "name", str(val)).split(".")[-1]


def finite_tuple(val: Any, size: int) -> Optional[Tuple[float, ...]]:
    if val is None or len(val) != size:
        return None
    out = tuple(float(x) for x in val)
    return out if all(math.isfinite(x) for x in out) else None


def clamp(val: float, lo: float, hi: float) -> float:
    fval = float(val)
    if not math.isfinite(fval):
        raise ValueError(f"Некорректное числовое значение: {val!r}")
    return max(lo, min(hi, fval))


def nose_to_sdk_offset(fwd_m: float, right_m: float, yaw0_deg: float) -> Tuple[float, float]:
    """
    Преобразует координаты относительно носа дрона (fwd_m вперёд, right_m вправо)
    в смещение локальной системы FLU автопилота Pioneer (dx, dy) при курсе yaw0_deg (CCW, градусы).
    При yaw=0°: +X направлен вперёд (по носу), +Y направлен влево (-right_m).
    """
    body_x = float(fwd_m)
    body_y = -float(right_m)
    yaw_f = float(yaw0_deg)
    if not (math.isfinite(body_x) and math.isfinite(body_y) and math.isfinite(yaw_f)):
        raise ValueError("Некорректные (NaN/Inf) аргументы в nose_to_sdk_offset")
    rad = math.radians(yaw_f)
    dx = body_x * math.cos(rad) - body_y * math.sin(rad)
    dy = body_x * math.sin(rad) + body_y * math.cos(rad)
    return (dx, dy)


def sdk_offset_to_nose(dx: float, dy: float, yaw0_deg: float) -> Tuple[float, float]:
    """
    Точное обратное преобразование смещения автопилота FLU (dx, dy)
    в координаты относительно носа дрона (fwd_m, right_m) при курсе yaw0_deg.
    """
    dx_f = float(dx)
    dy_f = float(dy)
    yaw_f = float(yaw0_deg)
    if not (math.isfinite(dx_f) and math.isfinite(dy_f) and math.isfinite(yaw_f)):
        raise ValueError("Некорректные (NaN/Inf) аргументы в sdk_offset_to_nose")
    rad = math.radians(yaw_f)
    body_x = dx_f * math.cos(rad) + dy_f * math.sin(rad)
    body_y = -dx_f * math.sin(rad) + dy_f * math.cos(rad)
    return (round(body_x, 3) + 0.0, round(-body_y, 3) + 0.0)


def normalize_zones(
    zones: List[Dict[str, Any]],
    max_offset_m: float = ZONE_MAX_OFFSET_M,
) -> List[Dict[str, Any]]:
    """
    Валидирует и зажимает список зон миссии в безопасный квадрат [-max_offset_m, +max_offset_m] м.
    Поддерживает как новый формат {"fwd": ..., "right": ...},
    так и legacy-формат экрана {"x": right, "y": fwd}.
    """
    if not isinstance(zones, list) or not zones:
        raise ValueError("Выберите хотя бы одну зону для облёта.")
    clean: List[Dict[str, Any]] = []
    for idx, z in enumerate(zones, start=1):
        if not isinstance(z, dict):
            raise ValueError(f"Зона #{idx} должна быть JSON-объектом.")
        raw_fwd = float(z["fwd"]) if "fwd" in z else float(z.get("y", 0.0))
        raw_right = float(z["right"]) if "right" in z else float(z.get("x", 0.0))
        fwd = clamp(raw_fwd, -max_offset_m, max_offset_m)
        right = clamp(raw_right, -max_offset_m, max_offset_m)
        default_name = f"({fwd:+.2f},{right:+.2f})"
        name_val = str(z.get("name") or default_name)
        clean.append({
            "name": name_val,
            "fwd": fwd,
            "right": right,
            "x": right,
            "y": fwd,
        })
    return clean


def compute_nudge_target(
    cur_pos: Tuple[float, float, float],
    home: Tuple[float, float, float],
    cur_yaw_deg: float,
    yaw0_deg: float,
    fwd_m: float = 0.0,
    right_m: float = 0.0,
    up_m: float = 0.0,
    yaw_deg: float = 0.0,
) -> Dict[str, Any]:
    """
    Рассчитывает безопасную целевую точку микро-сдвига относительно текущего положения и курса,
    ограничивая единичный шаг и суммарное отклонение от точки взлёта home внутри клетки 3x3x3 м.
    """
    step_fwd = clamp(fwd_m, -NUDGE_STEP_XY_MAX_M, NUDGE_STEP_XY_MAX_M)
    step_right = clamp(right_m, -NUDGE_STEP_XY_MAX_M, NUDGE_STEP_XY_MAX_M)
    step_up = clamp(up_m, -NUDGE_STEP_Z_MAX_M, NUDGE_STEP_Z_MAX_M)
    step_yaw = clamp(yaw_deg, -NUDGE_STEP_YAW_MAX_DEG, NUDGE_STEP_YAW_MAX_DEG)

    step_dx, step_dy = nose_to_sdk_offset(step_fwd, step_right, cur_yaw_deg)

    rel_x = clamp((cur_pos[0] + step_dx) - home[0], -NUDGE_HOME_XY_MAX_M, NUDGE_HOME_XY_MAX_M)
    rel_y = clamp((cur_pos[1] + step_dy) - home[1], -NUDGE_HOME_XY_MAX_M, NUDGE_HOME_XY_MAX_M)
    rel_z = clamp((cur_pos[2] + step_up) - home[2], NUDGE_HOME_Z_MIN_M, NUDGE_HOME_Z_MAX_M)

    tx = home[0] + rel_x
    ty = home[1] + rel_y
    tz = home[2] + rel_z
    new_yaw0 = float(yaw0_deg) + step_yaw
    if not math.isfinite(new_yaw0):
        raise ValueError("Некорректный целевой курс yaw0")

    return {
        "target": (tx, ty, tz),
        "rel_target": (rel_x, rel_y, rel_z),
        "yaw0_deg": new_yaw0,
        "step": {
            "fwd_m": step_fwd,
            "right_m": step_right,
            "up_m": step_up,
            "yaw_deg": step_yaw,
        },
    }


class DroneAgent:
    def __init__(
        self,
        tcp: str = "127.0.0.1:20556",
        stream_name: str = "MAIN",
        fps: int = 20,
        *,
        _drone: Any = None,
        _servo: Any = None,
        _servo_cls: Any = None,
        _servo_priority: Any = None,
        _start_threads: bool = True,
    ) -> None:
        self.stream_name = stream_name
        self.target_fps = fps
        self._running = True

        self.logs: deque[str] = deque(maxlen=50)
        self.log(f"Инициализация бортового агента ({AGENT_VERSION})...")

        self._cv2: Any = None
        self._Event: Any = None
        self._ServoCamera: Any = _servo_cls
        self._ServoPriority: Any = _servo_priority

        self._servo_lock = threading.Lock()
        self._servo_sweeping = threading.Event()
        self.gimbal_deg = -80.0
        self.servo_ok = False
        self.servo_holds = 0
        self.servo: Any = _servo

        # Камера 1: MAIN (цветная на сервоподвесе)
        self.camera: Any = None
        self.viewer: Any = None
        self.camera_ok = False
        self.camera_fps = 0.0
        self._latest_main_jpeg: Optional[bytes] = None
        self._latest_jpeg: Optional[bytes] = None
        self._main_frame_time: Optional[float] = None
        self._main_frame_seq = 0
        self._frame_lock = threading.Lock()
        self._main_frame_cond = threading.Condition(self._frame_lock)

        # Камера 2: OPT (нижняя 1280x800 OV9281 -90°, без ImageViewer!)
        self.opt_camera: Any = None
        self.opt_camera_ok = False
        self.opt_camera_fps = 0.0
        self._latest_opt_jpeg: Optional[bytes] = None
        self._opt_frame_time: Optional[float] = None
        self._opt_frame_seq = 0
        self._opt_frame_lock = threading.Lock()
        self._opt_frame_cond = threading.Condition(self._opt_frame_lock)

        # События безопасности и блокировки полёта
        self._cmd_lock = threading.Lock()
        self._nudge_lock = threading.Lock()
        self.emergency = threading.Event()
        self.stop_event = threading.Event()
        self._shock_event = threading.Event()
        self._force_immediate_land = threading.Event()
        self._manual_nudge_event = threading.Event()
        self._land_lock = threading.Lock()
        self._landing_active = False

        # Состояние миссии и ручного зависания
        self.mission_thread: Optional[threading.Thread] = None
        self._manual_thread: Optional[threading.Thread] = None
        self.mission_lock = threading.Lock()
        self.mission_active = False
        self.manual_hover_active = False
        self.manual_hover_timeout_s = MANUAL_HOVER_TIMEOUT_S
        self._last_manual_cmd_ts = time.monotonic()
        self.mission_stage = "idle"
        self.current_zone = ""
        self.zones_done = 0
        self.zones_total = 0
        self.last_error = ""
        self.last_run_id = ""

        self.home: Optional[Tuple[float, float, float]] = None
        self.yaw0 = 0.0
        self._manual_yaw_target: Optional[float] = None
        self._tele_lock = threading.Lock()
        self.telemetry: Dict[str, Any] = {
            "fly_state": "UNKNOWN",
            "battery_v": None,
            "battery_temp_c": None,
            "nav_system": "UNKNOWN",
            "nav_status": "UNKNOWN",
            "position": None,
            "rel_position": None,
            "nose_position": None,
            "orientation": None,
            "velocity": None,
            "yaw_deg": 0.0,
            "dist_m": None,
            "time": time.time(),
        }

        if _drone is not None:
            self.drone = _drone
            if self.servo is not None or self._ServoCamera is not None:
                self._apply_servo_angle(self.gimbal_deg)
        else:
            import cv2
            from pioneer_sdk2 import Camera, CameraType, Event, Pioneer

            self._cv2 = cv2
            self._Event = Event
            try:
                from pioneer_sdk2 import ServoCamera, ServoPriority

                self._ServoCamera = ServoCamera
                self._ServoPriority = ServoPriority
            except Exception as exc:
                self.log(f"Модуль ServoCamera недоступен в конфигурации SDK: {exc}")

            self.drone = Pioneer(tcp=tcp, wait_callback=True, safety_command=True, logger=False)
            if self._ServoCamera is not None:
                try:
                    self.servo = self._ServoCamera()
                except Exception as exc:
                    self.servo = None
                    self.log(f"Предупреждение инициализации подвеса: {exc}")

            if not self._apply_servo_angle(self.gimbal_deg):
                self.log("Предупреждение подвеса: ожидание ответа сервопривода...")

            for ev in (Event.LOW_VOLTAGE1, Event.LOW_VOLTAGE2, Event.LOW_CHARGE, Event.SHOCK):
                self.drone.subscribe(self._on_autopilot_event, ev)

            try:
                self.camera = Camera(CameraType.MAIN)
                try:
                    from pioneer_sdk2 import ImageViewer

                    self.viewer = ImageViewer()
                except Exception as exc:
                    self.viewer = None
                    self.log(f"ImageViewer недоступен (HTTP/MJPEG продолжат работу): {exc}")
                self.camera_ok = True
                self.log(f"Камера MAIN запущена -> rtsp://10.42.0.1:8554/{stream_name}")
            except Exception as exc:
                self.camera = None
                self.camera_ok = False
                self.log(f"Ошибка запуска камеры MAIN (автоповтор каждые 2.0 с): {exc}")

        if _start_threads:
            self._cam_thread = threading.Thread(target=self._camera_loop, name="main-cam", daemon=True)
            self._cam_thread.start()
            self._opt_cam_thread = threading.Thread(target=self._opt_camera_loop, name="opt-cam", daemon=True)
            self._opt_cam_thread.start()
            self._servo_thread = threading.Thread(target=self._servo_hold_loop, name="servo-hold", daemon=True)
            self._servo_thread.start()
            self._tele_thread = threading.Thread(target=self._telemetry_loop, name="telemetry", daemon=True)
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

    def _send_nowait(self, fn: Any) -> Any:
        with self._cmd_lock:
            prev = self.drone.wait_callback
            self.drone.wait_callback = False
            try:
                return fn()
            finally:
                self.drone.wait_callback = prev

    def _reset_camera(self, which: str) -> None:
        if which == "main":
            cam, self.camera = self.camera, None
            self.camera_ok = False
            self.camera_fps = 0.0
        else:
            cam, self.opt_camera = self.opt_camera, None
            self.opt_camera_ok = False
            self.opt_camera_fps = 0.0
        if cam is not None:
            try:
                cam.stop()
            except Exception:
                pass

    def _camera_loop(self) -> None:
        cv2 = self._cv2
        if cv2 is None:
            import cv2 as _cv2

            cv2 = _cv2
            self._cv2 = cv2
        frames = 0
        fail_streak = 0
        fps_t0 = time.monotonic()
        while self._running:
            if self.camera is None:
                try:
                    from pioneer_sdk2 import Camera, CameraType

                    self.camera = Camera(CameraType.MAIN)
                    if self.viewer is None:
                        try:
                            from pioneer_sdk2 import ImageViewer

                            self.viewer = ImageViewer()
                        except Exception:
                            self.viewer = None
                    self.camera_ok = True
                    fail_streak = 0
                    self.log(f"Камера MAIN подключена -> rtsp://10.42.0.1:8554/{self.stream_name}")
                except Exception:
                    self.camera = None
                    self.camera_ok = False
                    self.camera_fps = 0.0
                    time.sleep(2.0)
                    continue
            try:
                frame = self.camera.get_cv_frame(timeout=2.0)
                if frame is None:
                    continue
                fail_streak = 0
                self.camera_ok = True
                if self.viewer is not None:
                    self.viewer.imshow(self.stream_name, frame, fps=self.target_fps)
                ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
                if ok:
                    data = jpg.tobytes()
                    with self._main_frame_cond:
                        self._latest_main_jpeg = data
                        self._latest_jpeg = data
                        self._main_frame_time = time.monotonic()
                        self._main_frame_seq += 1
                        self._main_frame_cond.notify_all()
                frames += 1
                now = time.monotonic()
                if now - fps_t0 >= 2.0:
                    self.camera_fps = round(frames / (now - fps_t0), 1)
                    frames = 0
                    fps_t0 = now
            except TimeoutError:
                self.camera_ok = False
                self.camera_fps = 0.0
                fail_streak += 1
                if fail_streak >= 4:
                    self._reset_camera("main")
                    fail_streak = 0
                    time.sleep(2.0)
            except Exception as exc:
                self.camera_ok = False
                self.camera_fps = 0.0
                fail_streak += 1
                self.log(f"Камера MAIN ошибка: {exc}")
                if fail_streak >= 4:
                    self._reset_camera("main")
                    fail_streak = 0
                    time.sleep(2.0)
                else:
                    time.sleep(0.5)

    def _opt_camera_loop(self) -> None:
        """
        Независимый поток захвата нижней камеры CameraType.OPT (1280x800 OV9281 -90°, /tmp/optcamera).
        НЕ вызывает ImageViewer().imshow(), чтобы не создавать конкуренцию за H.264-энкодер RK3576.
        Самовосстанавливается каждые 2.5 с и никогда не блокирует MAIN или автопилот.
        """
        cv2 = self._cv2
        if cv2 is None:
            import cv2 as _cv2

            cv2 = _cv2
            self._cv2 = cv2
        frames = 0
        fail_streak = 0
        warned = False
        fps_t0 = time.monotonic()
        while self._running:
            if self.opt_camera is None:
                try:
                    from pioneer_sdk2 import Camera, CameraType

                    opt_type = getattr(CameraType, "OPT", None)
                    if opt_type is None:
                        raise RuntimeError("CameraType.OPT отсутствует в конфигурации SDK")
                    self.opt_camera = Camera(opt_type)
                    self.opt_camera_ok = True
                    fail_streak = 0
                    warned = False
                    self.log("Камера OPT (1280x800 нижняя -90°) подключена")
                except Exception as exc:
                    self.opt_camera = None
                    self.opt_camera_ok = False
                    self.opt_camera_fps = 0.0
                    if not warned:
                        self.log(f"Камера OPT недоступна ({exc}); автоповтор каждые 2.5 с")
                        warned = True
                    time.sleep(2.5)
                    continue
            try:
                frame = self.opt_camera.get_cv_frame(timeout=2.0)
                if frame is None:
                    continue
                fail_streak = 0
                self.opt_camera_ok = True
                ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
                if ok:
                    data = jpg.tobytes()
                    with self._opt_frame_cond:
                        self._latest_opt_jpeg = data
                        self._opt_frame_time = time.monotonic()
                        self._opt_frame_seq += 1
                        self._opt_frame_cond.notify_all()
                frames += 1
                now = time.monotonic()
                if now - fps_t0 >= 2.0:
                    self.opt_camera_fps = round(frames / (now - fps_t0), 1)
                    frames = 0
                    fps_t0 = now
            except TimeoutError:
                self.opt_camera_ok = False
                self.opt_camera_fps = 0.0
                fail_streak += 1
                if fail_streak >= 3:
                    self._reset_camera("opt")
                    fail_streak = 0
                    time.sleep(2.5)
            except Exception as exc:
                self.opt_camera_ok = False
                self.opt_camera_fps = 0.0
                fail_streak += 1
                if not warned:
                    self.log(f"Камера OPT ошибка: {exc}")
                    warned = True
                if fail_streak >= 3:
                    self._reset_camera("opt")
                    fail_streak = 0
                    time.sleep(2.5)
                else:
                    time.sleep(0.5)

    def _instantiate_servo(self) -> Any:
        cls = self._ServoCamera
        if cls is None:
            from pioneer_sdk2 import ServoCamera

            cls = ServoCamera
            self._ServoCamera = cls
        return cls()

    def _call_servo_hw(self, servo_obj: Any, clamped: float) -> bool:
        # ВАЖНО: Си-демон /usr/bin/pwm-servo на PioneerOS парсит только целые числа (%d %d)
        # и отвергает float вида "-80.0 0" с ошибкой Invalid numbers! Всегда передаём int.
        int_ang = int(round(clamped))
        if self._ServoPriority is not None:
            try:
                res = servo_obj.set_angle(int_ang, priority=self._ServoPriority.HIGH)
            except TypeError:
                res = servo_obj.set_angle(int_ang)
        else:
            res = servo_obj.set_angle(int_ang)
        return True if res is None else bool(res)

    def _apply_servo_angle(self, angle: float) -> bool:
        """
        Применяет угол сервоподвеса [-80.0, 30.0]° с fallback по сигнатуре set_angle
        и однократным пересозданием ServoCamera() при потере соединения.
        """
        clamped = clamp(angle, GIMBAL_MIN_DEG, GIMBAL_MAX_DEG)
        with self._servo_lock:
            reinstantiated = False
            if self.servo is None:
                reinstantiated = True
                try:
                    self.servo = self._instantiate_servo()
                except Exception:
                    self.servo = None
                    self.servo_ok = False
                    return False

            for _ in range(2):
                try:
                    ok = self._call_servo_hw(self.servo, clamped)
                    self.servo_ok = ok
                    if ok:
                        self.servo_holds += 1
                    return ok
                except Exception:
                    self.servo = None
                    if reinstantiated:
                        break
                    reinstantiated = True
                    try:
                        self.servo = self._instantiate_servo()
                    except Exception:
                        self.servo = None
                        break

            self.servo_ok = False
            return False

    def _servo_hold_loop(self) -> None:
        """
        Постоянно удерживает угол сервоподвеса каждые 0.40 с, предотвращая перехват
        управления со стороны pm2-ctrl-server / RC-канала по истечении lease-таймаута.
        Приостанавливается только на время активного шага sweep-теста.
        """
        while self._running:
            if not self._servo_sweeping.is_set():
                try:
                    self._apply_servo_angle(self.gimbal_deg)
                except Exception:
                    self.servo_ok = False
            time.sleep(SERVO_HOLD_INTERVAL_S)

    def set_gimbal(self, angle: float) -> bool:
        clamped = clamp(angle, GIMBAL_MIN_DEG, GIMBAL_MAX_DEG)
        self.gimbal_deg = clamped
        ok = self._apply_servo_angle(clamped)
        if ok:
            self.log(f"Подвес камеры -> {clamped:.0f}°")
        else:
            self.log(f"Подвес камеры -> {clamped:.0f}° (серво не подтвердил, удержание активно)")
        return ok

    def sweep_gimbal(self, step_duration_s: float = 0.75) -> Dict[str, Any]:
        """
        Запускает фоновый прогон сервоподвеса [10°, -45°, -80°, prev_angle]
        для визуальной наземной проверки физического вращения камеры.
        """
        if self._servo_sweeping.is_set():
            return {"ok": True, "sweeping": True}
        prev_angle = self.gimbal_deg
        self._servo_sweeping.set()

        def _worker() -> None:
            try:
                self.log("Тест сервопривода: старт прогона [10°, -45°, -80°]...")
                half_dt = max(0.05, float(step_duration_s) * 0.5)
                for target_ang in (10.0, -45.0, -80.0, prev_angle):
                    if not self._running:
                        break
                    self.gimbal_deg = clamp(target_ang, GIMBAL_MIN_DEG, GIMBAL_MAX_DEG)
                    ok = self._apply_servo_angle(self.gimbal_deg)
                    self.log(f"Тест сервопривода -> {self.gimbal_deg:.0f}° ({'OK' if ok else 'ERR'})")
                    time.sleep(half_dt)
                    if not self._running:
                        break
                    self._apply_servo_angle(self.gimbal_deg)
                    time.sleep(half_dt)
                self.log(f"Тест сервопривода завершён (угол {self.gimbal_deg:.0f}°).")
            finally:
                self._servo_sweeping.clear()

        threading.Thread(target=_worker, name="servo-sweep", daemon=True).start()
        return {"ok": True, "sweeping": True}

    def _safe_get_nav_system(self) -> str:
        for upd in (True, True, False):
            try:
                val = self.drone.get_nav_system(update=upd)
                if val is not None:
                    return enum_name(val)
            except Exception:
                time.sleep(0.08)
        with self._tele_lock:
            cached = str(self.telemetry.get("nav_system") or "UNKNOWN")
        return cached

    def _telemetry_loop(self) -> None:
        nav_refresh_t = 0.0
        nav_sys = "UNKNOWN"
        while self._running:
            try:
                now = time.monotonic()
                if now - nav_refresh_t > 5.0:
                    got_nav = self._safe_get_nav_system()
                    if got_nav != "UNKNOWN":
                        nav_sys = got_nav
                    nav_refresh_t = now
                batt = self.drone.get_battery_status()
                bv = round(float(batt[0]), 3) if batt and batt[0] and math.isfinite(batt[0]) else None
                bt = (
                    round(float(batt[1]), 1)
                    if batt and len(batt) > 1 and batt[1] is not None and math.isfinite(batt[1])
                    else None
                )
                pos = finite_tuple(self.drone.get_local_position_lps(), 3)
                yaw = self.drone.get_local_yaw_lps()
                dist = self.drone.get_dist_sensor_data()
                st = enum_name(self.drone.get_fly_state())
                nav = enum_name(self.drone.get_nav_status_lps())

                ori = None
                if hasattr(self.drone, "get_orientation"):
                    try:
                        ori = finite_tuple(self.drone.get_orientation(), 3)
                    except Exception:
                        ori = None

                vel = None
                if hasattr(self.drone, "get_local_velocity_lps"):
                    try:
                        vel = finite_tuple(self.drone.get_local_velocity_lps(), 3)
                    except Exception:
                        vel = None

                rel = None
                nose_pos = None
                home = self.home
                yaw0 = self.yaw0
                if pos is not None and home is not None:
                    dx = pos[0] - home[0]
                    dy = pos[1] - home[1]
                    dz = round(pos[2] - home[2], 3)
                    rel = [round(dx, 3), round(dy, 3), dz]
                    fwd_m, right_m = sdk_offset_to_nose(dx, dy, yaw0)
                    nose_pos = [fwd_m, right_m, dz]

                with self._tele_lock:
                    self.telemetry = {
                        "fly_state": st,
                        "battery_v": bv,
                        "battery_temp_c": bt,
                        "nav_system": nav_sys,
                        "nav_status": nav,
                        "position": [round(v, 3) for v in pos] if pos else None,
                        "rel_position": rel,
                        "nose_position": nose_pos,
                        "orientation": [round(v, 2) for v in ori] if ori else None,
                        "velocity": [round(v, 3) for v in vel] if vel else None,
                        "yaw_deg": round(float(yaw), 1) if yaw is not None and math.isfinite(float(yaw)) else 0.0,
                        "dist_m": round(float(dist), 3) if dist is not None and math.isfinite(float(dist)) else None,
                        "time": time.time(),
                    }
            except Exception:
                pass
            time.sleep(0.20)

    def get_snapshot(self) -> Optional[bytes]:
        return self.get_main_snapshot()

    def get_main_snapshot(self) -> Optional[bytes]:
        with self._frame_lock:
            if self._main_frame_time is not None and time.monotonic() - self._main_frame_time > 1.0:
                return None
            return self._latest_main_jpeg

    def get_opt_snapshot(self) -> Optional[bytes]:
        with self._opt_frame_lock:
            if self._opt_frame_time is not None and time.monotonic() - self._opt_frame_time > 1.0:
                return None
            return self._latest_opt_jpeg

    def wait_next_frame(self, stream: str, last_seq: int, timeout: float = 0.25) -> Tuple[Optional[bytes], int]:
        cond = self._main_frame_cond if stream == "main" else self._opt_frame_cond
        with cond:
            cur_seq = self._main_frame_seq if stream == "main" else self._opt_frame_seq
            if cur_seq == last_seq and self._running:
                cond.wait(timeout=timeout)
            if stream == "main":
                return self._latest_main_jpeg, self._main_frame_seq
            return self._latest_opt_jpeg, self._opt_frame_seq

    def set_led(self, r: float, g: float, b: float) -> None:
        self.drone.led_control(
            255,
            clamp(r, 0.0, 1.0),
            clamp(g, 0.0, 1.0),
            clamp(b, 0.0, 1.0),
        )

    def get_status(self) -> Dict[str, Any]:
        with self._tele_lock:
            tele = dict(self.telemetry)

        pos = tele.get("position")
        home = self.home
        yaw0 = self.yaw0
        if pos is not None and home is not None and len(pos) == 3:
            dx = float(pos[0]) - home[0]
            dy = float(pos[1]) - home[1]
            dz = round(float(pos[2]) - home[2], 3)
            tele["rel_position"] = [round(dx, 3), round(dy, 3), dz]
            fwd_m, right_m = sdk_offset_to_nose(dx, dy, yaw0)
            tele["nose_position"] = [fwd_m, right_m, dz]
        else:
            tele["rel_position"] = None
            tele["nose_position"] = None

        idle_rem = (
            round(max(0.0, self.manual_hover_timeout_s - (time.monotonic() - self._last_manual_cmd_ts)), 1)
            if self.manual_hover_active
            else None
        )

        return {
            **tele,
            "home": [round(v, 3) for v in home] if home else None,
            "yaw0_deg": round(yaw0, 1),
            "gimbal_deg": self.gimbal_deg,
            "servo_ok": self.servo_ok,
            "servo_holds": self.servo_holds,
            "camera_ok": self.camera_ok,
            "camera_fps": self.camera_fps,
            "opt_camera_ok": self.opt_camera_ok,
            "opt_camera_fps": self.opt_camera_fps,
            "stream_rtsp": f"rtsp://10.42.0.1:8554/{self.stream_name}",
            "stream_webrtc": f"http://10.42.0.1:8889/{self.stream_name}/",
            "stream_main_mjpeg": "/stream/main.mjpeg",
            "stream_opt_mjpeg": "/stream/opt.mjpeg",
            "mission_active": self.mission_active,
            "manual_hover_active": self.manual_hover_active,
            "manual_idle_remaining_s": idle_rem,
            "mission_stage": self.mission_stage,
            "current_zone": self.current_zone,
            "zones_done": self.zones_done,
            "zones_total": self.zones_total,
            "last_error": self.last_error,
            "last_run_id": self.last_run_id,
            "soft_land": True,
            "servo_int_fix": True,
            "flight_revision": 2,
            "agent_version": AGENT_VERSION,
            "logs": list(self.logs),
        }

    def _soft_land(self, reason: str = "Штатная посадка") -> str:
        """
        Двухступенчатая мягкая посадка (НИКОГДА не вызывает disarm() в воздухе!):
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
                current_yaw = self.drone.get_local_yaw_lps()
                landing_yaw = current_yaw if current_yaw is not None and math.isfinite(current_yaw) else self.yaw0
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
                        # Сначала гасим инерцию по XY на текущей высоте (0.65 с)
                        self.drone.go_to_local_point(cur_x, cur_y, cur_z, yaw=landing_yaw, time=1)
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
                        self.log(
                            f"Ступень 1: плавное снижение с {height_m:.2f} м до {SOFT_LAND_STAGE_Z_M:.2f} м ({desc_s} с)..."
                        )
                        self.drone.go_to_local_point(pos2[0], pos2[1], target_z, yaw=landing_yaw, time=int(desc_s))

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
            except Exception as exc:
                self.log(f"Ошибка при снижении ({exc}), вызываю штатную посадку.")
                self._send_nowait(self.drone.land)
                return "LAND sent after descent error"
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
        if self.mission_active or self.manual_hover_active:
            # Фоновый воркер немедленно выйдет из цикла (<=0.15 с) и вызовет _soft_land()
            return "Soft landing triggered"
        if st == "IN_SKY":
            threading.Thread(target=self._soft_land, args=("Ручной СТОП",), name="manual-stop-land", daemon=True).start()
            return "Soft landing started"
        if st == "ARMED":
            self.drone.disarm()
            return "DISARM sent"
        return f"Already {st}"

    def manual_takeoff(self, altitude_m: float = 1.2) -> Dict[str, Any]:
        """
        POST /flight/takeoff {"altitude_m": 1.2}:
        Предполётная проверка (OPT/LPS, АКБ >= 7.50 В, ON_LAND), взлёт в фоне,
        фиксация home и yaw0 после стабилизации, выход на высоту [0.85, 1.90] м
        и переход в режим manual_hover с 75-секундным watchdog-таймером автопосадки.
        """
        alt = clamp(altitude_m, MANUAL_TAKEOFF_ALT_MIN_M, MANUAL_TAKEOFF_ALT_MAX_M)
        with self.mission_lock:
            if self.mission_active or self.manual_hover_active or self._landing_active:
                raise RuntimeError("Полёт уже выполняется! Сначала дождитесь посадки или нажмите СТОП.")
            st = enum_name(self.drone.get_fly_state())
            if st != "ON_LAND":
                raise RuntimeError(f"Дрон уже не на земле ({st})")
            nav_sys = self._safe_get_nav_system()
            if nav_sys not in ("OPT", "LPS"):
                raise RuntimeError(f"Неверная навигация: {nav_sys} (нужна OPT или LPS)")
            nav_st = enum_name(self.drone.get_nav_status_lps())
            pos0 = finite_tuple(self.drone.get_local_position_lps(), 3)
            if nav_st != "OK" or pos0 is None:
                raise RuntimeError(f"Навигация не готова: {nav_st}")
            batt = self.drone.get_battery_status()
            if not batt or batt[0] is None or not math.isfinite(batt[0]) or batt[0] < MIN_TAKEOFF_BATTERY_V:
                raise RuntimeError(
                    f"Низкий заряд АКБ: {batt[0] if batt else 'нет данных'} V (< {MIN_TAKEOFF_BATTERY_V} V)"
                )

            self.emergency.clear()
            self.stop_event.clear()
            self._shock_event.clear()
            self._force_immediate_land.clear()
            self._manual_nudge_event.clear()
            self.last_error = ""
            self.home = None
            self._manual_yaw_target = None
            self.manual_hover_active = True
            self.mission_stage = "manual_takeoff"
            self.current_zone = "Ручной взлёт"
            self._last_manual_cmd_ts = time.monotonic()

            self._manual_thread = threading.Thread(
                target=self._run_manual_hover_worker,
                args=(alt,),
                name="manual-hover",
                daemon=True,
            )
            self._manual_thread.start()
            return {"started": True, "mode": "manual_hover", "altitude_m": alt}

    def _run_manual_hover_worker(self, altitude_m: float) -> None:
        took_off = False
        land_reason = "Завершение ручного зависания"
        try:
            samples = []
            for _ in range(5):
                samples.append(self._check_safe(airborne=False))
                time.sleep(0.08)
            ground_z = median(p[2] for p in samples)

            batt = self.drone.get_battery_status()
            bv = float(batt[0]) if batt and batt[0] else 0.0
            self.set_led(0.0, 0.8, 1.0)
            self.log(f"Ручной взлёт на {altitude_m:.2f} м (АКБ {bv:.2f} V)...")

            self._check_safe(airborne=False)
            if not self.drone.arm(timeout=5, retries=1):
                raise RuntimeError("ARM отклонён (проверьте SwB / Copter_flyWithoutRc)")
            if self.stop_event.wait(0.4) or self.emergency.is_set():
                raise InterruptedError("Взлёт отменён после ARM")
            took_off = True
            if not self._send_nowait(self.drone.takeoff):
                raise RuntimeError("TAKEOFF отклонён")

            tk_end = time.monotonic() + 10.0
            while time.monotonic() < tk_end:
                if self.stop_event.is_set() or self.emergency.is_set():
                    raise InterruptedError("Стоп во время взлёта")
                if enum_name(self.drone.get_fly_state()) == "IN_SKY":
                    break
                time.sleep(0.12)
            else:
                raise TimeoutError("Таймаут подтверждения IN_SKY")

            time.sleep(0.8)
            air_pos = self._check_safe(airborne=True)
            self.home = (air_pos[0], air_pos[1], ground_z)
            raw_yaw = self.drone.get_local_yaw_lps()
            self.yaw0 = float(raw_yaw) if (raw_yaw is not None and math.isfinite(float(raw_yaw))) else 0.0
            self.log(
                f"В воздухе! Ноль зафиксирован: ({self.home[0]:.2f}, {self.home[1]:.2f}), yaw0={self.yaw0:.1f}°"
            )

            tz = self.home[2] + altitude_m
            dz_dist = abs(air_pos[2] - tz)
            if dz_dist > 0.08 and not self._manual_nudge_event.is_set():
                climb_s = max(2, min(6, math.ceil(dz_dist / CRUISE_SPEED_MPS)))
                self.mission_stage = "manual_climb"
                self.drone.go_to_local_point(self.home[0], self.home[1], tz, yaw=self.yaw0, time=int(climb_s))
                t_start = time.monotonic()
                t_end = t_start + climb_s + 2.0
                while time.monotonic() < t_end and not self._manual_nudge_event.is_set():
                    p = self._check_safe(airborne=True)
                    if time.monotonic() >= t_start + climb_s * 0.7 and abs(p[2] - tz) <= 0.12:
                        break
                    time.sleep(0.10)

            self.mission_stage = "manual_hover"
            self.current_zone = "Ручное зависание"
            self.set_led(0.0, 1.0, 0.4)
            self._last_manual_cmd_ts = time.monotonic()
            self.log(
                f"Режим manual_hover на {altitude_m:.2f} м активен (таймаут бездействия {self.manual_hover_timeout_s:.0f} с)."
            )

            self._manual_watchdog_loop()
            land_reason = "Таймаут ручного зависания"

        except InterruptedError as exc:
            self.last_error = str(exc)
            self.mission_stage = "stopped"
            land_reason = "Ручной СТОП"
            self.log(f"Останов ручного режима: {exc}")
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            self.mission_stage = "error"
            land_reason = f"Защита ({type(exc).__name__})"
            self.log(f"Ошибка ручного режима: {self.last_error}")
        finally:
            try:
                if took_off:
                    self._soft_land(reason=land_reason)
                elif enum_name(self.drone.get_fly_state()) == "ARMED":
                    self.drone.disarm()
            finally:
                self.set_led(0.0, 1.0, 0.0)
                self.manual_hover_active = False
                self.current_zone = ""
                if self.mission_stage in ("manual_hover", "manual_climb", "manual_takeoff", "landing", "soft_landing"):
                    self.mission_stage = "idle"

    def _manual_watchdog_loop(self) -> None:
        while self._running:
            self._check_safe(airborne=True)
            idle_s = time.monotonic() - self._last_manual_cmd_ts
            if idle_s >= self.manual_hover_timeout_s:
                self.log(f"Таймаут ручного зависания ({idle_s:.0f} с без команд) -> автопосадка!")
                return
            time.sleep(0.15)

    def _start_external_hover_watchdog(self) -> None:
        """Если дрон уже был в воздухе без manual_takeoff, активирует 75-секундный watchdog."""
        with self.mission_lock:
            if self.mission_active or self.manual_hover_active or self._landing_active:
                return
            self.stop_event.clear()
            self.emergency.clear()
            self.manual_hover_active = True
            self.mission_stage = "manual_hover"
            self.current_zone = "Ручное зависание"

            def _external_worker() -> None:
                land_reason = "Таймаут ручного зависания"
                try:
                    self._manual_watchdog_loop()
                except InterruptedError:
                    land_reason = "Ручной СТОП"
                except Exception as exc:
                    self.last_error = f"{type(exc).__name__}: {exc}"
                    land_reason = f"Защита ({type(exc).__name__})"
                finally:
                    try:
                        if enum_name(self.drone.get_fly_state()) == "IN_SKY":
                            self._soft_land(reason=land_reason)
                    finally:
                        self.manual_hover_active = False
                        self.current_zone = ""
                        if self.mission_stage in ("manual_hover", "soft_landing"):
                            self.mission_stage = "idle"

            self._manual_thread = threading.Thread(target=_external_worker, name="ext-hover-wd", daemon=True)
            self._manual_thread.start()

    def nudge(
        self,
        fwd_m: float = 0.0,
        right_m: float = 0.0,
        up_m: float = 0.0,
        yaw_deg: float = 0.0,
    ) -> Dict[str, Any]:
        """
        POST /flight/nudge {"fwd_m": 0.0, "right_m": 0.0, "up_m": 0.0, "yaw_deg": 0.0}:
        Выполняет безопасный микро-сдвиг относительно текущего положения и текущего курса (get_local_yaw_lps)
        внутри клетки [-0.70, 0.70] м XY и [0.65, 2.00] м Z, обновляет целевой курс и сбрасывает watchdog.
        """
        if self.stop_event.is_set() or self.emergency.is_set():
            raise RuntimeError("Останов полёта — ручной сдвиг отклонён.")
        if self.mission_active:
            raise RuntimeError("Ручной сдвиг недоступен во время автономной миссии по зонам.")
        if self._landing_active:
            raise RuntimeError("Идёт посадка — ручной сдвиг отклонён.")
        if self.mission_stage == "manual_takeoff":
            raise RuntimeError("Взлёт ещё не завершил фиксацию нуля — подождите секунду.")

        with self._nudge_lock:
            st = enum_name(self.drone.get_fly_state())
            if st != "IN_SKY":
                raise RuntimeError(f"Дрон не в воздухе ({st}). Сначала выполните взлёт.")
            nav = enum_name(self.drone.get_nav_status_lps())
            cur_pos = finite_tuple(self.drone.get_local_position_lps(), 3)
            if nav != "OK" or cur_pos is None:
                raise RuntimeError(f"Нет надёжной навигации для сдвига: {nav}")

            raw_yaw = self.drone.get_local_yaw_lps()
            cur_yaw = float(raw_yaw) if (raw_yaw is not None and math.isfinite(float(raw_yaw))) else self.yaw0

            if self.home is None:
                dist = self.drone.get_dist_sensor_data()
                ground_z = (
                    cur_pos[2] - float(dist)
                    if (dist is not None and math.isfinite(float(dist)) and 0.05 < float(dist) < 3.5)
                    else 0.03
                )
                self.home = (cur_pos[0], cur_pos[1], ground_z)
                self.yaw0 = cur_yaw
                self._manual_yaw_target = cur_yaw

            plan = compute_nudge_target(
                cur_pos=(cur_pos[0], cur_pos[1], cur_pos[2]),
                home=self.home,
                cur_yaw_deg=cur_yaw,
                yaw0_deg=self.yaw0 if self._manual_yaw_target is None else self._manual_yaw_target,
                fwd_m=fwd_m,
                right_m=right_m,
                up_m=up_m,
                yaw_deg=yaw_deg,
            )
            tx, ty, tz = plan["target"]
            self._last_manual_cmd_ts = time.monotonic()
            self._manual_nudge_event.set()

            res = self.drone.go_to_local_point(tx, ty, tz, yaw=plan["yaw0_deg"], time=2)
            if res is False:
                raise RuntimeError("Автопилот отклонил команду go_to_local_point")

            self._manual_yaw_target = plan["yaw0_deg"]
            step = plan["step"]
            rel_t = plan["rel_target"]
            self.log(
                f"Сдвиг: fwd={step['fwd_m']:+.2f}, right={step['right_m']:+.2f}, "
                f"up={step['up_m']:+.2f}, yaw={step['yaw_deg']:+.1f}° -> "
                f"rel=({rel_t[0]:+.2f}, {rel_t[1]:+.2f}, {rel_t[2]:.2f}), курс={self._manual_yaw_target:.1f}°"
            )

        if not self.manual_hover_active and not self.mission_active:
            self._start_external_hover_watchdog()

        return {
            "target": [round(tx, 3), round(ty, 3), round(tz, 3)],
            "rel_target": [round(v, 3) for v in rel_t],
            "nose_target": [*sdk_offset_to_nose(rel_t[0], rel_t[1], self.yaw0), round(rel_t[2], 3)],
            "yaw0_deg": round(plan["yaw0_deg"], 1),  # legacy nudge response: commanded heading
            "yaw_target_deg": round(plan["yaw0_deg"], 1),
            "step": {
                "fwd_m": round(step["fwd_m"], 3),
                "right_m": round(step["right_m"], 3),
                "up_m": round(step["up_m"], 3),
                "yaw_deg": round(step["yaw_deg"], 1),
            },
        }

    def start_mission(
        self,
        zones: List[Dict[str, Any]],
        altitude_m: float = 1.6,
        hover_s: float = 2.0,
        gimbal_deg: float = -80.0,
    ) -> Dict[str, Any]:
        with self.mission_lock:
            if self.mission_active or self.manual_hover_active or self._landing_active:
                raise RuntimeError("Полёт уже выполняется! Сначала нажмите СТОП и дождитесь посадки.")
            if enum_name(self.drone.get_fly_state()) != "ON_LAND":
                raise RuntimeError("Начните облёт после посадки (ON_LAND).")
            clean_zones = normalize_zones(zones, max_offset_m=ZONE_MAX_OFFSET_M)
            alt = clamp(altitude_m, 0.85, 2.05)
            hover = clamp(hover_s, 0.8, 6.0)
            gimbal_clamped = clamp(gimbal_deg, GIMBAL_MIN_DEG, GIMBAL_MAX_DEG)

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
                args=(clean_zones, alt, hover, gimbal_clamped),
                name="zone-mission",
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
        return (pos[0], pos[1], pos[2])

    def _run_mission_worker(
        self,
        zones: List[Dict[str, Any]],
        altitude_m: float,
        hover_s: float,
        gimbal_deg: float,
    ) -> None:
        took_off = False
        run_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
        run_dir = OUTBOX / run_id
        frames_meta: List[Dict[str, Any]] = []
        try:
            OUTBOX.mkdir(parents=True, exist_ok=True)
            run_dir.mkdir(parents=True, exist_ok=True)
            self.last_run_id = run_id

            self.mission_stage = "preflight"
            nav_sys = self._safe_get_nav_system()
            batt = self.drone.get_battery_status()
            if nav_sys not in ("OPT", "LPS"):
                raise RuntimeError(f"Неверная навигация: {nav_sys} (нужна OPT или LPS)")
            if not batt or batt[0] is None or not math.isfinite(batt[0]) or batt[0] < MIN_TAKEOFF_BATTERY_V:
                raise RuntimeError(
                    f"Низкий заряд АКБ: {batt[0] if batt else 'нет данных'} V (< {MIN_TAKEOFF_BATTERY_V} V)"
                )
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
            self._check_safe(airborne=False)
            if not self.drone.arm(timeout=5, retries=1):
                raise RuntimeError("ARM отклонён (проверьте SwB / Copter_flyWithoutRc)")
            if self.stop_event.wait(0.4) or self.emergency.is_set():
                raise InterruptedError("Взлёт отменён после ARM")
            took_off = True
            if not self._send_nowait(self.drone.takeoff):
                raise RuntimeError("TAKEOFF отклонён")

            tk_end = time.monotonic() + 10.0
            while time.monotonic() < tk_end:
                if self.stop_event.is_set() or self.emergency.is_set():
                    raise InterruptedError("Стоп во время взлёта")
                if enum_name(self.drone.get_fly_state()) == "IN_SKY":
                    break
                time.sleep(0.12)
            else:
                raise TimeoutError("Таймаут подтверждения IN_SKY")

            time.sleep(0.8)
            # ВАЖНО: фиксируем home XY и yaw0 ПОСЛЕ взлёта (OPT обнуляет локальные XY при взлёте!)
            air_pos = self._check_safe(airborne=True)
            self.home = (air_pos[0], air_pos[1], ground_z)
            raw_yaw = self.drone.get_local_yaw_lps()
            self.yaw0 = float(raw_yaw) if (raw_yaw is not None and math.isfinite(float(raw_yaw))) else 0.0
            self.log(f"В воздухе! Ноль зафиксирован: ({self.home[0]:.2f}, {self.home[1]:.2f}), yaw0={self.yaw0:.1f}°")

            # Облёт по выбранным зонам в системе координат НОСА дрона (строго постоянный yaw = yaw0!)
            for idx, zone in enumerate(zones, start=1):
                fwd = float(zone["fwd"])
                right = float(zone["right"])
                zname = str(zone["name"])
                dx, dy = nose_to_sdk_offset(fwd, right, self.yaw0)

                self.mission_stage = f"zone_{idx:02d}"
                self.current_zone = zname
                tx, ty, tz = self.home[0] + dx, self.home[1] + dy, self.home[2] + altitude_m
                cur = self._check_safe(airborne=True)
                dist = math.dist(cur, (tx, ty, tz))
                travel_s = max(3, min(7, math.ceil(dist / CRUISE_SPEED_MPS)))
                self.set_led(0.2, 0.5, 1.0)
                self.log(
                    f"Зона {idx}/{len(zones)} [{zname}] нос=({fwd:+.2f}, {right:+.2f}) -> "
                    f"SDK=({dx:+.2f}, {dy:+.2f}, {altitude_m:.2f}) [{travel_s}s]"
                )
                if self.drone.go_to_local_point(tx, ty, tz, yaw=self.yaw0, time=int(travel_s)) is False:
                    raise RuntimeError(f"Автопилот отклонил точку {zname}")

                t_start = time.monotonic()
                t_deadline = t_start + travel_s + 3.5
                while time.monotonic() < t_deadline:
                    p = self._check_safe(airborne=True)
                    if time.monotonic() >= t_start + max(1.0, travel_s * 0.7) and math.dist(p, (tx, ty, tz)) <= 0.18:
                        break
                    time.sleep(0.10)

                else:
                    raise TimeoutError(f"Зона {zname} не достигнута")

                # Зависание и синхронная съёмка с двух камер (MAIN + OPT)
                self.set_led(0.0, 1.0, 0.3)
                hover_end = time.monotonic() + hover_s
                while time.monotonic() < hover_end:
                    self._check_safe(airborne=True)
                    time.sleep(0.10)

                main_jpg = self.get_main_snapshot()
                opt_jpg = self.get_opt_snapshot()
                opt_fname: Optional[str] = None
                if opt_jpg:
                    opt_fname = f"opt_{idx:03d}.jpg"
                    (run_dir / opt_fname).write_bytes(opt_jpg)

                if main_jpg:
                    fname = f"frame_{idx:03d}.jpg"
                    (run_dir / fname).write_bytes(main_jpg)
                elif opt_fname:
                    fname = opt_fname
                else:
                    raise RuntimeError(f"В зоне {zname} нет кадра ни с одной камеры")

                jpg = main_jpg or opt_jpg
                p_now = self._check_safe(airborne=True)
                pos_fwd, pos_right = sdk_offset_to_nose(
                    p_now[0] - self.home[0], p_now[1] - self.home[1], self.yaw0
                )
                yaw_now = self.drone.get_local_yaw_lps()
                relative_yaw = float(yaw_now) - self.yaw0 if yaw_now is not None and math.isfinite(yaw_now) else None
                frames_meta.append({
                    "file": fname, "opt_file": opt_fname, "camera": "main" if main_jpg else "opt",
                    "bytes": len(jpg), "opt_bytes": len(opt_jpg) if opt_jpg else 0,
                    "sha256": hashlib.sha256(jpg).hexdigest(),
                    "zone": zname,
                    "nose_target_m": [round(fwd, 3), round(right, 3), round(altitude_m, 3)],
                    "target_room_m": [round(right, 3), round(fwd, 3), round(altitude_m, 3)],
                    "position_room_m": [pos_right, pos_fwd, round(p_now[2] - self.home[2], 3)],
                    "position_m": [round(v, 3) for v in p_now],
                    "yaw0_deg": round(self.yaw0, 1),
                    "yaw_relative_deg": round(relative_yaw, 1) if relative_yaw is not None else None,
                    "gimbal_deg": self.gimbal_deg if main_jpg else -90.0,
                    "time": time.time(),
                })
                self.log(f"Съёмка в зоне [{zname}] завершена: {fname}")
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
                temp_manifest = run_dir / ".run.json.tmp"
                temp_manifest.write_text(
                    json.dumps(
                        {
                            "mode": "survey",
                            "agent_version": AGENT_VERSION,
                            "stage": self.mission_stage,
                            "finished": True,
                            "capture_complete": self.mission_stage == "complete" and len(frames_meta) == len(zones),
                            "latest": self.get_status(),
                            "frames": frames_meta,
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                temp_manifest.replace(run_dir / "run.json")
            except Exception as exc:
                self.log(f"Ошибка сохранения run.json: {exc}")
            try:
                if took_off:
                    self._soft_land(reason=self.mission_stage or "Завершение миссии")
                elif enum_name(self.drone.get_fly_state()) == "ARMED":
                    self.drone.disarm()
            finally:
                self.set_led(0.0, 1.0, 0.0)
                self.mission_active = False
                self.current_zone = ""
                if self.mission_stage in ("landing", "soft_landing"):
                    self.mission_stage = "idle"

    def close(self) -> None:
        self.stop_event.set()
        for worker in (self.mission_thread, self._manual_thread):
            if worker and worker.is_alive() and worker is not threading.current_thread():
                worker.join()
        self._running = False
        with self._main_frame_cond:
            self._main_frame_cond.notify_all()
        with self._opt_frame_cond:
            self._opt_frame_cond.notify_all()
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
        if self.opt_camera is not None:
            try:
                self.opt_camera.stop()
            except Exception:
                pass
        try:
            self.drone.close_connection()
        except Exception:
            pass


def make_handler(agent: DroneAgent):
    class Handler(BaseHTTPRequestHandler):
        def _send_cors(self) -> None:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")

        def _send_json(self, data: Dict[str, Any], status: int = 200) -> None:
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self._send_cors()
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _send_jpeg(self, jpg: Optional[bytes], label: str) -> None:
            if not jpg:
                self.send_error(503, f"No {label} frame yet")
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
            self._send_cors()
            self.send_header("Content-Length", str(len(jpg)))
            self.end_headers()
            self.wfile.write(jpg)

        def _serve_mjpeg(self, stream: str) -> None:
            jpg, seq = agent.wait_next_frame(stream, -1, timeout=0.35)
            if not jpg:
                self.send_error(503, f"No {stream} stream frame available")
                return
            try:
                self.send_response(200)
                self.send_header("Age", "0")
                self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
                self.send_header("Pragma", "no-cache")
                self._send_cors()
                self.send_header("Connection", "close")
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.end_headers()

                min_frame_dt = 0.052  # ~19 FPS max
                while agent._running:
                    t0 = time.monotonic()
                    if jpg:
                        header = (
                            b"--frame\r\n"
                            b"Content-Type: image/jpeg\r\n"
                            + f"Content-Length: {len(jpg)}\r\n\r\n".encode("ascii")
                        )
                        self.wfile.write(header)
                        self.wfile.write(jpg)
                        self.wfile.write(b"\r\n")
                        self.wfile.flush()
                    elapsed = time.monotonic() - t0
                    if elapsed < min_frame_dt:
                        time.sleep(min_frame_dt - elapsed)
                    jpg, seq = agent.wait_next_frame(stream, seq, timeout=0.25)
            except (BrokenPipeError, ConnectionResetError, OSError):
                return

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self._send_cors()
            self.end_headers()

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path == "/status":
                self._send_json(agent.get_status())
            elif path in ("/snapshot.jpg", "/snapshot/main.jpg"):
                self._send_jpeg(agent.get_main_snapshot(), "MAIN")
            elif path == "/snapshot/opt.jpg":
                self._send_jpeg(agent.get_opt_snapshot(), "OPT")
            elif path == "/stream/main.mjpeg":
                self._serve_mjpeg("main")
            elif path == "/stream/opt.mjpeg":
                self._serve_mjpeg("opt")
            elif path == "/runs":
                runs = []
                if OUTBOX.is_dir():
                    for d in sorted(OUTBOX.iterdir(), reverse=True):
                        if d.is_dir() and (d / "run.json").is_file():
                            runs.append({
                                "run": d.name,
                                "files": sorted(p.name for p in d.iterdir()
                                                if p.is_file() and p.suffix in (".jpg", ".json", ".csv")),
                            })
                self._send_json({"ok": True, "runs": runs[:30]})
            elif path.startswith("/runs/"):
                parts = path[len("/runs/"):].split("/")
                if len(parts) != 2 or any(not p or p.startswith(".") or "\\" in p for p in parts):
                    self.send_error(400)
                    return
                target = (OUTBOX / parts[0] / parts[1]).resolve()
                if OUTBOX.resolve() not in target.parents or not target.is_file():
                    self.send_error(404)
                    return
                raw = target.read_bytes()
                ctype = "image/jpeg" if target.suffix == ".jpg" else (
                    "application/json" if target.suffix == ".json" else "text/csv")
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self._send_cors()
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            else:
                self.send_error(404)

        def do_POST(self) -> None:
            path = self.path.split("?", 1)[0]
            try:
                length = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(length) if length > 0 else b"{}"
                body = json.loads(raw_body or b"{}")
                if not isinstance(body, dict):
                    raise ValueError("Ожидался JSON-объект")

                if path == "/gimbal":
                    ok = agent.set_gimbal(float(body.get("angle", -80.0)))
                    self._send_json({"ok": ok, "angle": agent.gimbal_deg, "servo_ok": agent.servo_ok})
                elif path == "/gimbal/sweep":
                    res = agent.sweep_gimbal()
                    self._send_json(res)
                elif path == "/led":
                    agent.set_led(float(body.get("r", 0)), float(body.get("g", 0)), float(body.get("b", 0)))
                    self._send_json({"ok": True})
                elif path == "/mission/start":
                    res = agent.start_mission(
                        zones=body.get("zones", []),
                        altitude_m=float(body.get("altitude_m", 1.6)),
                        hover_s=float(body.get("hover_s", 2.0)),
                        gimbal_deg=float(body.get("gimbal_deg", agent.gimbal_deg)),
                    )
                    self._send_json({"ok": True, **res})
                elif path in ("/mission/stop", "/land"):
                    msg = agent.stop_and_land()
                    self._send_json({"ok": True, "message": msg})
                elif path == "/flight/takeoff":
                    res = agent.manual_takeoff(altitude_m=float(body.get("altitude_m", 1.2)))
                    self._send_json({"ok": True, **res})
                elif path == "/flight/nudge":
                    res = agent.nudge(
                        fwd_m=float(body.get("fwd_m", 0.0)),
                        right_m=float(body.get("right_m", 0.0)),
                        up_m=float(body.get("up_m", 0.0)),
                        yaw_deg=float(body.get("yaw_deg", 0.0)),
                    )
                    self._send_json({"ok": True, **res})
                else:
                    self.send_error(404)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)

        def log_message(self, fmt: str, *args: Any) -> None:
            return

    return Handler


class ReusableHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Бортовой агент Pioneer Mini 2 v3 (2 камеры + подвес + FLU-полёт + мягкая посадка)"
    )
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8866)
    parser.add_argument("--stream", default="MAIN")
    parser.add_argument("--fps", type=int, default=20)
    args = parser.parse_args()

    Path("/tmp/drone_agent.pid").write_text(str(os.getpid()), encoding="utf-8")
    agent = DroneAgent(stream_name=args.stream, fps=args.fps)
    srv = ReusableHTTPServer((args.host, args.port), make_handler(agent))
    print(f"[drone_agent] Ready ({AGENT_VERSION}) on http://{args.host}:{args.port} (RTSP: {args.stream})", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        agent.close()


if __name__ == "__main__":
    main()
