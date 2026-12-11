"""
Бортовой HTTP-агент для Геоскан Пионер Мини 2 (PioneerOS / pioneer_sdk2 0.16.1).
Версия: v3-dualcam-softland — Команда «Цундере» (tech-tsundere).

Объединяет в одном отказоустойчивом процессе без конфликтов за камеры, серво и автопилот:
1. Одновременную работу двух камер (CameraType.MAIN + CameraType.OPT) БЕЗ ImageViewer(),
   чтобы полностью исключить конкуренцию за аппаратный H.264-энкодер mpph264enc RK3576
   с системным сервисом оптического потока motion-opt.service:
   - MAIN (1080x720 цветная OV13B10 на 1-осевом подвесе, /tmp/maincamera) -> JPEG (q=82)
     + GET /snapshot.jpg, GET /snapshot/main.jpg, GET /stream/main.mjpeg.
   - OPT (1280x800 нижняя -90° OV9281, /tmp/optcamera) в независимом потоке -> JPEG (q=80)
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
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
from statistics import median
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

AGENT_VERSION = "v3-dualcam-softland"

MAX_XY_GUARD_M = 1.15
MAX_Z_GUARD_M = 2.45
ZONE_MAX_OFFSET_M = 0.60
START_MAX_OFFSET_M = 0.85
MIN_TAKEOFF_BATTERY_V = 7.42
SOFT_LAND_STAGE_Z_M = 0.55
SOFT_LAND_SPEED_MPS = 0.25
CRUISE_SPEED_MPS = 0.25

GIMBAL_MIN_DEG = -80.0
GIMBAL_MAX_DEG = 30.0
GIMBAL_FORWARD_DEG = 10.0  # +10° серво = 0° строго прямо по горизонту (курс / контроль сетки)
SERVO_HOLD_INTERVAL_S = 0.40
TURN_RATE_DEG_PER_S = 65.0
MIN_TURN_IN_PLACE_DEG = 10.0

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


def wrap_angle_deg(deg: float) -> float:
    """Нормализует угол курса в диапазон (-180.0, +180.0] градусов."""
    d = ((float(deg) + 180.0) % 360.0) - 180.0
    return 180.0 if d == -180.0 else d


def angle_diff_deg(target_deg: float, current_deg: float) -> float:
    """Кратчайшая угловая разница target - current в диапазоне (-180.0, +180.0] градусов."""
    return wrap_angle_deg(float(target_deg) - float(current_deg))


def compute_heading_to_point_deg(cx: float, cy: float, tx: float, ty: float, fallback_yaw_deg: float) -> float:
    """
    Вычисляет курс автопилота FLU (CCW, градусы), чтобы НОС дрона (+X body) и передняя камера MAIN
    смотрели строго на целевую точку (tx, ty) из текущей точки (cx, cy).
    """
    vx = float(tx) - float(cx)
    vy = float(ty) - float(cy)
    if math.hypot(vx, vy) < 0.06:
        return wrap_angle_deg(fallback_yaw_deg)
    return wrap_angle_deg(math.degrees(math.atan2(vy, vx)))


def compute_cage_net_ahead_m(
    fwd_m: float,
    right_m: float,
    rel_heading_deg: float,
    half_cage_m: float = 1.50,
) -> float:
    """
    Расстояние по лучу зрения передней камеры MAIN (вдоль текущего носа дрона)
    до ближайшей защитной сетки клетки 3.0 x 3.0 м (±1.50 м).
    rel_heading_deg = yaw_deg - cage_yaw0_deg (CCW: +90° = влево, -90° = вправо).
    """
    rad = math.radians(float(rel_heading_deg))
    uf = math.cos(rad)
    ur = -math.sin(rad)
    t_best = 9.99
    if uf > 1e-4:
        t_best = min(t_best, (half_cage_m - float(fwd_m)) / uf)
    elif uf < -1e-4:
        t_best = min(t_best, (-half_cage_m - float(fwd_m)) / uf)
    if ur > 1e-4:
        t_best = min(t_best, (half_cage_m - float(right_m)) / ur)
    elif ur < -1e-4:
        t_best = min(t_best, (-half_cage_m - float(right_m)) / ur)
    return round(max(0.05, min(4.50, t_best)), 3)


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


def normalize_start_pos(
    start_pos: Any,
    default: Tuple[float, float] = (0.0, 0.0),
    max_offset_m: float = START_MAX_OFFSET_M,
) -> Tuple[float, float]:
    """
    Валидирует и зажимает произвольную точку старта дрона внутри безопасного квадрата клетки
    [-max_offset_m, +max_offset_m] м относительно физического центра клетки (0, 0).
    Координата +fwd направлена вперёд (куда смотрит передняя камера дрона на старте), +right — вправо.
    """
    if start_pos is None:
        return (round(float(default[0]), 3), round(float(default[1]), 3))
    if isinstance(start_pos, dict):
        raw_fwd = float(start_pos["fwd"]) if "fwd" in start_pos else float(start_pos.get("y", default[0]))
        raw_right = float(start_pos["right"]) if "right" in start_pos else float(start_pos.get("x", default[1]))
    elif isinstance(start_pos, (list, tuple)) and len(start_pos) >= 2:
        raw_fwd = float(start_pos[0])
        raw_right = float(start_pos[1])
    else:
        raise ValueError("start_pos должен быть объектом {'fwd': ..., 'right': ...} или списком [fwd, right]")
    return (
        round(clamp(raw_fwd, -max_offset_m, max_offset_m), 3) + 0.0,
        round(clamp(raw_right, -max_offset_m, max_offset_m), 3) + 0.0,
    )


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
    *,
    cage_center: Optional[Tuple[float, float, float]] = None,
    cage_yaw0_deg: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Рассчитывает безопасную целевую точку микро-сдвига относительно текущего положения и курса,
    ограничивая единичный шаг и суммарное отклонение от центра клетки (или home) внутри клетки 3x3x3 м.
    """
    step_fwd = clamp(fwd_m, -NUDGE_STEP_XY_MAX_M, NUDGE_STEP_XY_MAX_M)
    step_right = clamp(right_m, -NUDGE_STEP_XY_MAX_M, NUDGE_STEP_XY_MAX_M)
    step_up = clamp(up_m, -NUDGE_STEP_Z_MAX_M, NUDGE_STEP_Z_MAX_M)
    step_yaw = clamp(yaw_deg, -NUDGE_STEP_YAW_MAX_DEG, NUDGE_STEP_YAW_MAX_DEG)

    step_dx, step_dy = nose_to_sdk_offset(step_fwd, step_right, cur_yaw_deg)

    if cage_center is not None:
        cyaw = float(yaw0_deg if cage_yaw0_deg is None else cage_yaw0_deg)
        cand_dx = (cur_pos[0] + step_dx) - cage_center[0]
        cand_dy = (cur_pos[1] + step_dy) - cage_center[1]
        cfwd, cright = sdk_offset_to_nose(cand_dx, cand_dy, cyaw)
        cfwd_c = clamp(cfwd, -NUDGE_HOME_XY_MAX_M, NUDGE_HOME_XY_MAX_M)
        cright_c = clamp(cright, -NUDGE_HOME_XY_MAX_M, NUDGE_HOME_XY_MAX_M)
        rel_x, rel_y = nose_to_sdk_offset(cfwd_c, cright_c, cyaw)
        rel_z = clamp((cur_pos[2] + step_up) - cage_center[2], NUDGE_HOME_Z_MIN_M, NUDGE_HOME_Z_MAX_M)
        tx = cage_center[0] + rel_x
        ty = cage_center[1] + rel_y
        tz = cage_center[2] + rel_z
    else:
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
        control_token: Optional[str] = None,
        vision_weights: Optional[str] = None,
        outbox_dir: Optional[Path] = None,
    ) -> None:
        self.stream_name = stream_name
        self.target_fps = max(1, min(30, int(fps)))
        self.opt_target_fps = max(1, min(10, self.target_fps))
        self.control_token = str(control_token).strip() if control_token else None
        self.vision_weights = str(vision_weights).strip() if vision_weights else ""
        self._custom_outbox_dir: Optional[Path] = Path(outbox_dir) if outbox_dir is not None else None
        self._running = True

        self._last_ground_alert_ts = 0.0
        self.logs: deque[str] = deque(maxlen=50)
        self.log(f"Инициализация бортового агента ({AGENT_VERSION})...")

        self._cv2: Any = None
        self._Event: Any = None
        self._ServoCamera: Any = _servo_cls
        self._ServoPriority: Any = _servo_priority

        self._servo_lock = threading.Lock()
        self._servo_sweeping = threading.Event()
        self.gimbal_deg = GIMBAL_FORWARD_DEG  # По умолчанию +10°: MAIN всегда смотрит прямо по курсу!
        self.nose_first_mode = True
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
        self._main_frame_seq = 0
        self._frame_lock = threading.Lock()
        self._main_frame_cond = threading.Condition(self._frame_lock)

        # Камера 2: OPT (нижняя 1280x800 OV9281 -90°, без ImageViewer!)
        self.opt_camera: Any = None
        self.opt_camera_ok = False
        self.opt_camera_fps = 0.0
        self._latest_opt_jpeg: Optional[bytes] = None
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
        self._obstacle_brake_event = threading.Event()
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

        # Бортовой автономный исследователь по зрению (работает 100% без Wi-Fi!)
        self.explore_active = False
        self.explore_stage = "idle"
        self.explore_detail = ""
        self.explore_legs_done = 0
        self.explore_max_legs = 5
        self.explore_turns_done = 0
        self.explore_last_scan: Dict[str, Any] = {}
        self.explore_last_export: Optional[Dict[str, Any]] = None
        self.explore_mapper: Any = None
        self.explore_thread: Optional[threading.Thread] = None
        self._onboard_yolo_model: Any = None
        self._explore_logs: deque[str] = deque(maxlen=80)

        self.home: Optional[Tuple[float, float, float]] = None
        self.cage_center: Optional[Tuple[float, float, float]] = None
        self.start_nose: Tuple[float, float] = (0.0, 0.0)
        self.yaw0 = 0.0
        self.cage_yaw0: Optional[float] = None
        self._est_yaw_deg: float = 0.0
        self._rotating_opt = threading.Event()
        self._last_tele_gyro_ts: float = time.monotonic()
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

            if self._is_camera_socket_ready("main"):
                try:
                    self.camera = Camera(CameraType.MAIN)
                    self.camera_ok = True
                    self.log("Камера MAIN подключена -> HTTP /snapshot/main.jpg")
                except Exception as exc:
                    self.camera = None
                    self.camera_ok = False
                    self.log(f"Ошибка запуска камеры MAIN (автоповтор каждые 2.0 с): {exc}")
            else:
                self.camera = None
                self.camera_ok = False
                self.log("Камера MAIN: ожидание готовности сокета /tmp/maincamera...")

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
        with self._tele_lock:
            cur_st = str(self.telemetry.get("fly_state") or "UNKNOWN")
        if cur_st == "ON_LAND":
            now = time.monotonic()
            if now - self._last_ground_alert_ts >= 15.0:
                self._last_ground_alert_ts = now
                self.log(f"Предупреждение автопилота на земле: {ev_str or 'alert'} (проверьте заряд АКБ)")
            return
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

    @property
    def outbox_dir(self) -> Path:
        return self._custom_outbox_dir if self._custom_outbox_dir is not None else OUTBOX

    @property
    def _mission_active(self) -> bool:
        return bool(self.mission_active or self.explore_active or self.manual_hover_active or self._landing_active)

    @_mission_active.setter
    def _mission_active(self, val: bool) -> None:
        self.mission_active = bool(val)

    def _is_camera_socket_ready(self, cam_kind: str) -> bool:
        """
        Проверяет наличие shm-сокета камеры (/tmp/maincamera или /tmp/optcamera) на Linux (PioneerOS),
        чтобы не вызывать Camera(...) раньше времени и не плодить зависшие GStreamer shmsrc пайплайны.
        """
        if not sys.platform.startswith("linux"):
            return True
        kind = str(cam_kind).strip().lower()
        if kind == "main":
            return os.path.exists("/tmp/maincamera")
        if kind == "opt":
            return os.path.exists("/tmp/optcamera")
        return False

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
        warned = False
        shm_warned = False
        fps_t0 = time.monotonic()
        next_frame_at = 0.0
        while self._running:
            if self.camera is None:
                if not self._is_camera_socket_ready("main"):
                    self.camera_ok = False
                    self.camera_fps = 0.0
                    if not shm_warned:
                        self.log("Камера MAIN: сокет /tmp/maincamera отсутствует (автоповтор через 1.5 с)")
                        shm_warned = True
                    time.sleep(1.5)
                    continue
                shm_warned = False
                try:
                    from pioneer_sdk2 import Camera, CameraType

                    self.camera = Camera(CameraType.MAIN)
                    self.camera_ok = True
                    fail_streak = 0
                    warned = False
                    self.log("Камера MAIN подключена -> HTTP /snapshot/main.jpg")
                except Exception as exc:
                    self.camera = None
                    self.camera_ok = False
                    self.camera_fps = 0.0
                    if not warned:
                        self.log(f"Камера MAIN недоступна ({exc}); автоповтор каждые 2.0 с")
                        warned = True
                    time.sleep(2.0)
                    continue
            try:
                wait_s = next_frame_at - time.monotonic()
                if wait_s > 0:
                    time.sleep(wait_s)
                frame = self.camera.get_cv_frame(timeout=2.0)
                next_frame_at = time.monotonic() + (1.0 / max(1, self.target_fps))
                if frame is None:
                    continue
                fail_streak = 0
                warned = False
                self.camera_ok = True
                ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
                if ok:
                    data = jpg.tobytes()
                    with self._main_frame_cond:
                        self._latest_main_jpeg = data
                        self._latest_jpeg = data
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
        shm_warned = False
        fps_t0 = time.monotonic()
        next_frame_at = 0.0
        while self._running:
            if self.opt_camera is None:
                if not self._is_camera_socket_ready("opt"):
                    self.opt_camera_ok = False
                    self.opt_camera_fps = 0.0
                    if not shm_warned:
                        self.log("Камера OPT: сокет /tmp/optcamera отсутствует (автоповтор через 1.5 с)")
                        shm_warned = True
                    time.sleep(1.5)
                    continue
                shm_warned = False
                try:
                    from pioneer_sdk2 import Camera, CameraType

                    opt_type = getattr(CameraType, "OPT", None)
                    if opt_type is None:
                        raise RuntimeError("CameraType.OPT отсутствует в конфигурации SDK")
                    self.opt_camera = Camera(opt_type)
                    self.opt_camera_ok = True
                    fail_streak = 0
                    warned = False
                    self.log("Камера OPT (1280x800 нижняя -90°) подключена -> HTTP /snapshot/opt.jpg")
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
                wait_s = next_frame_at - time.monotonic()
                if wait_s > 0:
                    time.sleep(wait_s)
                frame = self.opt_camera.get_cv_frame(timeout=2.0)
                next_frame_at = time.monotonic() + (1.0 / max(1, self.opt_target_fps))
                if frame is None:
                    continue
                fail_streak = 0
                warned = False
                self.opt_camera_ok = True
                ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
                if ok:
                    data = jpg.tobytes()
                    with self._opt_frame_cond:
                        self._latest_opt_jpeg = data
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

    def _read_gyro_z_rad_s(self) -> Optional[float]:
        if not hasattr(self.drone, "get_gyro"):
            return None
        try:
            g = finite_tuple(self.drone.get_gyro(), 3)
            if g is not None:
                return float(g[2])
        except Exception:
            pass
        return None

    def _effective_yaw_deg(self, nav_sys: Optional[str] = None) -> float:
        raw_yaw = self.drone.get_local_yaw_lps()
        lps_yaw = float(raw_yaw) if (raw_yaw is not None and math.isfinite(float(raw_yaw))) else None
        ns = nav_sys or str(self.telemetry.get("nav_system") or "UNKNOWN")
        if ns == "OPT" and (lps_yaw is None or abs(lps_yaw) < 0.05):
            return wrap_angle_deg(self._est_yaw_deg)
        if lps_yaw is not None:
            return wrap_angle_deg(lps_yaw)
        return wrap_angle_deg(self.yaw0)

    def _rotate_in_place_opt(self, delta_deg: float) -> float:
        """
        Физический разворот дрона на месте в режиме OPT через set_manual_speed_body_fixed(yaw_rate=...)
        с замкнутым интегрированием гироскопа get_gyro()[2], ранним торможением (78%) и фиксацией точки.
        """
        delta = clamp(delta_deg, -NUDGE_STEP_YAW_MAX_DEG, NUDGE_STEP_YAW_MAX_DEG)
        if abs(delta) < 1.0:
            return 0.0
        # Эмпирический масштаб гироскоп -> визуальный поворот OPT (проверено на Pioneer Mini 2)
        gyro_scale = 1.22
        rate_mag = 0.60  # рад/с (~34°/с, плавно и безопасно в пределах SDK <= 1.82 рад/с)
        yaw_rate = math.copysign(rate_mag, delta)
        stop_threshold = abs(delta) * 0.78
        max_dur_s = max(0.30, min(2.2, abs(delta) / 18.0 + 0.35))

        turned_deg = 0.0
        start_yaw = self._est_yaw_deg
        t0 = time.monotonic()
        last_t = t0
        self._rotating_opt.set()
        try:
            while time.monotonic() - t0 < max_dur_s:
                self._check_safe(airborne=True)
                now = time.monotonic()
                dt = max(0.0, min(0.15, now - last_t))
                last_t = now
                gz = self._read_gyro_z_rad_s()
                if gz is not None:
                    turned_deg += math.degrees(gz) * dt * gyro_scale
                    self._est_yaw_deg = wrap_angle_deg(start_yaw + turned_deg)
                else:
                    turned_deg += math.degrees(yaw_rate) * dt
                    self._est_yaw_deg = wrap_angle_deg(start_yaw + turned_deg)
                if abs(turned_deg) >= stop_threshold:
                    break
                self.drone.set_manual_speed_body_fixed(0.0, 0.0, 0.0, yaw_rate, interval=0.18)
                self._last_manual_cmd_ts = now
                time.sleep(0.04)
        finally:
            # Активное торможение нулевой скоростью + учёт выбега по гироскопу
            for _ in range(5):
                try:
                    self.drone.set_manual_speed_body_fixed(0.0, 0.0, 0.0, 0.0, interval=0.15)
                except Exception:
                    pass
                time.sleep(0.04)
                now = time.monotonic()
                dt = max(0.0, min(0.15, now - last_t))
                last_t = now
                gz = self._read_gyro_z_rad_s()
                if gz is not None and abs(gz) > 0.02:
                    turned_deg += math.degrees(gz) * dt * gyro_scale
                    self._est_yaw_deg = wrap_angle_deg(start_yaw + turned_deg)
            # Возвращаем удержание позиции в текущей точке, чтобы не было дрейфа после поворота
            try:
                p_hold = finite_tuple(self.drone.get_local_position_lps(), 3)
                if p_hold is not None and enum_name(self.drone.get_fly_state()) == "IN_SKY":
                    cy = self.cage_yaw0 if self.cage_yaw0 is not None else 0.0
                    self.drone.go_to_local_point(p_hold[0], p_hold[1], p_hold[2], yaw=cy, time=1)
            except Exception:
                pass
            self._rotating_opt.clear()
        return turned_deg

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

                # Интегрируем реальный гироскоп по оси Z в режиме OPT, когда get_local_yaw_lps() залип на 0.0°
                dt_g = max(0.0, min(0.6, now - self._last_tele_gyro_ts))
                self._last_tele_gyro_ts = now
                if st == "ON_LAND" and not self.mission_active and not self.explore_active and not self.manual_hover_active:
                    self._est_yaw_deg = 0.0
                elif nav_sys == "OPT" and st == "IN_SKY" and not self._rotating_opt.is_set():
                    gz = self._read_gyro_z_rad_s()
                    if gz is not None and abs(gz) > 0.025:
                        self._est_yaw_deg = wrap_angle_deg(self._est_yaw_deg + math.degrees(gz) * dt_g * 1.22)

                eff_yaw = (
                    self._est_yaw_deg
                    if (nav_sys == "OPT" and (yaw is None or abs(float(yaw)) < 0.05))
                    else (float(yaw) if yaw is not None and math.isfinite(float(yaw)) else 0.0)
                )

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
                ref = self.cage_center if self.cage_center is not None else self.home
                cyaw = self.cage_yaw0 if self.cage_yaw0 is not None else self.yaw0
                if pos is not None and ref is not None:
                    dx = pos[0] - ref[0]
                    dy = pos[1] - ref[1]
                    dz = round(pos[2] - ref[2], 3)
                    rel = [round(dx, 3), round(dy, 3), dz]
                    fwd_m, right_m = sdk_offset_to_nose(dx, dy, cyaw)
                    nose_pos = [fwd_m, right_m, dz]
                elif st == "ON_LAND":
                    sf, sr = self.start_nose
                    nose_pos = [round(sf, 3), round(sr, 3), 0.03]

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
                        "yaw_deg": round(float(eff_yaw), 1),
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
            return self._latest_main_jpeg

    def get_opt_snapshot(self) -> Optional[bytes]:
        with self._opt_frame_lock:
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

    def set_start_point(self, fwd_m: float = 0.0, right_m: float = 0.0) -> Tuple[float, float]:
        """
        Устанавливает произвольную стартовую точку дрона внутри клетки 3.0 x 3.0 м
        (в метрах относительно физического центра клетки: +fwd вперёд по носу, +right вправо).
        """
        self.start_nose = normalize_start_pos((fwd_m, right_m))
        if not self.mission_active and not self.manual_hover_active and not self._landing_active:
            # На земле сбрасываем предыдущую привязку, чтобы радар сразу показал новую точку старта
            self.home = None
            self.cage_center = None
        self.log(f"Точка старта в клетке -> fwd={self.start_nose[0]:+.2f} м, right={self.start_nose[1]:+.2f} м")
        return self.start_nose

    def _compute_preflight_diagnostics(self, tele: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """
        Формирует детальную предполётную диагностику и понятный список причин блокировки взлёта.
        """
        blockers: List[str] = []
        raw_bv = tele.get("battery_v")
        bv: Optional[float] = None
        if raw_bv is not None:
            try:
                f_bv = float(raw_bv)
                if math.isfinite(f_bv):
                    bv = f_bv
            except (TypeError, ValueError):
                bv = None
        nav_sys = str(tele.get("nav_system") or "UNKNOWN")
        nav_status = str(tele.get("nav_status") or "UNKNOWN")

        if self._mission_active:
            blockers.append("Выполняется активная миссия")
        if bv is not None and bv < MIN_TAKEOFF_BATTERY_V:
            blockers.append(f"Низкий заряд АКБ ({bv:.2f} В < {MIN_TAKEOFF_BATTERY_V:.2f} В)")
        if nav_status != "OK":
            blockers.append(
                f"Оптический поток {nav_sys}: {nav_status} (нужен текстурный/освещённый пол под нижней камерой)"
            )
        if not self.camera_ok and not self.opt_camera_ok:
            blockers.append("Обе камеры (MAIN и OPT) ещё не отдают кадры")
        return (len(blockers) == 0, blockers)

    def _check_preflight_nav_ready(self) -> Optional[Dict[str, Any]]:
        """
        Проверяет nav_status из телеметрии (и живого опроса автопилота) до arm():
        возвращает понятный JSON-ответ об отказе вместо немого таймаута arm() при OPT: NO_DATA.
        """
        with self._tele_lock:
            tele_snap = dict(self.telemetry)
        tele_nav_sys = str(tele_snap.get("nav_system") or "").strip()
        tele_nav_st = str(tele_snap.get("nav_status") or "").strip()

        nav_sys = tele_nav_sys if tele_nav_sys not in ("", "UNKNOWN") else self._safe_get_nav_system()
        nav_status = tele_nav_st
        if nav_status in ("", "UNKNOWN", "OK"):
            try:
                live_nav = self.drone.get_nav_status_lps()
                if live_nav is not None:
                    live_st = enum_name(live_nav).strip()
                    if live_st not in ("", "UNKNOWN"):
                        nav_status = live_st
            except Exception:
                pass

        if nav_status and nav_status not in ("OK", "UNKNOWN", ""):
            err_msg = (
                f"Автопилот не готов к взлёту ({nav_sys}: {nav_status}). "
                "Осветите текстуру пола под нижней камерой OPT и проверьте /tmp/optcamera."
            )
            self.last_error = err_msg
            self.log(f"Взлёт отклонён до ARM: {err_msg}")
            return {"ok": False, "error": err_msg}
        return None

    def get_status(self) -> Dict[str, Any]:
        with self._tele_lock:
            tele = dict(self.telemetry)

        pos = tele.get("position")
        home = self.home
        ref = self.cage_center if self.cage_center is not None else home
        yaw0 = self.yaw0
        cyaw = self.cage_yaw0 if self.cage_yaw0 is not None else yaw0
        cur_yaw = float(tele.get("yaw_deg") or yaw0)
        rel_heading = round(angle_diff_deg(cur_yaw, cyaw), 1)
        if pos is not None and ref is not None and len(pos) == 3:
            dx = float(pos[0]) - ref[0]
            dy = float(pos[1]) - ref[1]
            dz = round(float(pos[2]) - ref[2], 3)
            tele["rel_position"] = [round(dx, 3), round(dy, 3), dz]
            fwd_m, right_m = sdk_offset_to_nose(dx, dy, cyaw)
            tele["nose_position"] = [fwd_m, right_m, dz]
            net_ahead = compute_cage_net_ahead_m(fwd_m, right_m, rel_heading)
        else:
            tele["rel_position"] = None
            if tele.get("fly_state") in ("ON_LAND", "UNKNOWN") and not self.mission_active and not self.manual_hover_active:
                sf0, sr0 = round(self.start_nose[0], 3), round(self.start_nose[1], 3)
                tele["nose_position"] = [sf0, sr0, 0.03]
                net_ahead = compute_cage_net_ahead_m(sf0, sr0, 0.0)
            else:
                tele["nose_position"] = None
                net_ahead = None

        idle_rem = (
            round(max(0.0, self.manual_hover_timeout_s - (time.monotonic() - self._last_manual_cmd_ts)), 1)
            if self.manual_hover_active
            else None
        )
        preflight_ok, preflight_blockers = self._compute_preflight_diagnostics(tele)

        return {
            **tele,
            "home": [round(v, 3) for v in home] if home else None,
            "cage_center": [round(v, 3) for v in self.cage_center] if self.cage_center else None,
            "start_nose": [round(self.start_nose[0], 3), round(self.start_nose[1], 3)],
            "yaw0_deg": round(yaw0, 1),
            "cage_yaw0_deg": round(cyaw, 1),
            "rel_heading_deg": rel_heading,
            "net_ahead_m": net_ahead,
            "nose_first_mode": self.nose_first_mode,
            "gimbal_deg": self.gimbal_deg,
            "servo_ok": self.servo_ok,
            "servo_holds": self.servo_holds,
            "camera_ok": self.camera_ok,
            "camera_fps": self.camera_fps,
            "opt_camera_ok": self.opt_camera_ok,
            "opt_camera_fps": self.opt_camera_fps,
            "no_mpph264_conflict": True,
            "main_shm_ready": self._is_camera_socket_ready("main"),
            "opt_shm_ready": self._is_camera_socket_ready("opt"),
            "preflight_ready": preflight_ok,
            "preflight_blockers": preflight_blockers,
            "stream_rtsp": f"rtsp://10.42.0.1:8554/{self.stream_name}",
            "stream_webrtc": f"http://10.42.0.1:8889/{self.stream_name}/",
            "stream_main_mjpeg": "/stream/main.mjpeg",
            "stream_opt_mjpeg": "/stream/opt.mjpeg",
            "mission_active": bool(self.mission_active or self.explore_active),
            "explore_active": self.explore_active,
            "explore_stage": self.explore_stage,
            "onboard_vision_explore": True,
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
            "arbitrary_start_fix": True,
            "nose_first_fix": True,
            "opt_yaw_control_fix": True,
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
                        self.log(
                            f"Ступень 1: плавное снижение с {height_m:.2f} м до {SOFT_LAND_STAGE_Z_M:.2f} м ({desc_s} с)..."
                        )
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
        if self.mission_active or self.explore_active or self.manual_hover_active:
            # Фоновый воркер немедленно выйдет из цикла (<=0.15 с) и вызовет _soft_land()
            return "Soft landing triggered"
        if st == "IN_SKY":
            threading.Thread(target=self._soft_land, args=("Ручной СТОП",), name="manual-stop-land", daemon=True).start()
            return "Soft landing started"
        if st == "ARMED":
            self.drone.disarm()
            return "DISARM sent"
        return f"Already {st}"

    def manual_takeoff(
        self,
        altitude_m: float = 1.2,
        start_pos: Any = None,
    ) -> Dict[str, Any]:
        """
        POST /flight/takeoff {"altitude_m": 1.2, "start_pos": {"fwd": 0.0, "right": 0.0}}:
        Предполётная проверка (OPT/LPS, АКБ >= 7.42 В, ON_LAND), взлёт в фоне,
        фиксация home, cage_center и yaw0 после стабилизации, выход на высоту [0.85, 1.90] м
        и переход в режим manual_hover с 75-секундным watchdog-таймером автопосадки.
        """
        alt = clamp(altitude_m, MANUAL_TAKEOFF_ALT_MIN_M, MANUAL_TAKEOFF_ALT_MAX_M)
        with self.mission_lock:
            if self.mission_active or self.manual_hover_active or self._landing_active:
                raise RuntimeError("Полёт уже выполняется! Сначала дождитесь посадки или нажмите СТОП.")
            if start_pos is not None:
                self.start_nose = normalize_start_pos(start_pos, default=self.start_nose)
            nav_err = self._check_preflight_nav_ready()
            if nav_err is not None:
                return nav_err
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
            self._obstacle_brake_event.clear()
            self.last_error = ""
            self.home = None
            self.cage_center = None
            self.cage_yaw0 = None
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

            if not self.drone.arm(timeout=5, retries=1):
                raise RuntimeError("ARM отклонён (проверьте SwB / Copter_flyWithoutRc)")
            time.sleep(0.4)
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
            self.cage_yaw0 = self.yaw0
            self._est_yaw_deg = self.yaw0
            sf, sr = self.start_nose
            sdx, sdy = nose_to_sdk_offset(sf, sr, self.cage_yaw0)
            self.cage_center = (self.home[0] - sdx, self.home[1] - sdy, ground_z)
            self.log(
                f"В воздухе! Старт=({sf:+.2f}, {sr:+.2f}) м, home=({self.home[0]:.2f}, {self.home[1]:.2f}), yaw0={self.yaw0:.1f}°"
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
                st = enum_name(self.drone.get_fly_state())
                if took_off or st == "IN_SKY":
                    self._soft_land(reason=land_reason)
                elif st == "ARMED":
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
        внутри клетки [-0.70, 0.70] м XY и [0.65, 2.00] м Z, обновляет yaw0 и сбрасывает watchdog.
        """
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

            nav_sys = self._safe_get_nav_system()
            use_opt_yaw_rate = (
                nav_sys == "OPT"
                and hasattr(self.drone, "set_manual_speed_body_fixed")
            )
            cur_yaw = self._effective_yaw_deg(nav_sys) if use_opt_yaw_rate else (
                float(self.drone.get_local_yaw_lps())
                if (self.drone.get_local_yaw_lps() is not None and math.isfinite(float(self.drone.get_local_yaw_lps())))
                else self.yaw0
            )

            if self.home is None:
                dist = self.drone.get_dist_sensor_data()
                ground_z = (
                    cur_pos[2] - float(dist)
                    if (dist is not None and math.isfinite(float(dist)) and 0.05 < float(dist) < 3.5)
                    else 0.03
                )
                self.home = (cur_pos[0], cur_pos[1], ground_z)
                self.yaw0 = cur_yaw
                self.cage_yaw0 = cur_yaw
                self._est_yaw_deg = cur_yaw
                sf, sr = self.start_nose
                sdx, sdy = nose_to_sdk_offset(sf, sr, self.cage_yaw0)
                self.cage_center = (self.home[0] - sdx, self.home[1] - sdy, ground_z)

            cyaw = self.cage_yaw0 if self.cage_yaw0 is not None else self.yaw0
            plan = compute_nudge_target(
                cur_pos=(cur_pos[0], cur_pos[1], cur_pos[2]),
                home=self.home,
                cur_yaw_deg=cur_yaw,
                yaw0_deg=cur_yaw if use_opt_yaw_rate else self.yaw0,
                fwd_m=fwd_m,
                right_m=right_m,
                up_m=up_m,
                yaw_deg=yaw_deg,
                cage_center=self.cage_center,
                cage_yaw0_deg=cyaw,
            )
            tx, ty, tz = plan["target"]
            step = plan["step"]
            self._last_manual_cmd_ts = time.monotonic()
            self._manual_nudge_event.set()
            self._obstacle_brake_event.clear()

            turned_real = 0.0
            has_trans = (abs(step["fwd_m"]) > 1e-3 or abs(step["right_m"]) > 1e-3 or abs(step["up_m"]) > 1e-3)
            has_yaw = abs(step["yaw_deg"]) >= 1.0

            if use_opt_yaw_rate and has_yaw:
                turned_real = self._rotate_in_place_opt(step["yaw_deg"])
                self.yaw0 = self._est_yaw_deg
                if has_trans:
                    p_after = finite_tuple(self.drone.get_local_position_lps(), 3) or cur_pos
                    plan = compute_nudge_target(
                        cur_pos=(p_after[0], p_after[1], p_after[2]),
                        home=self.home,
                        cur_yaw_deg=self._est_yaw_deg,
                        yaw0_deg=self._est_yaw_deg,
                        fwd_m=fwd_m,
                        right_m=right_m,
                        up_m=up_m,
                        yaw_deg=0.0,
                        cage_center=self.cage_center,
                        cage_yaw0_deg=cyaw,
                    )
                    tx, ty, tz = plan["target"]
                    res = self.drone.go_to_local_point(tx, ty, tz, yaw=cyaw, time=1)
                    if res is False:
                        raise RuntimeError("Автопилот отклонил команду go_to_local_point")
            else:
                self.yaw0 = plan["yaw0_deg"]
                cmd_yaw = cyaw if use_opt_yaw_rate else self.yaw0
                cmd_time = 1 if use_opt_yaw_rate else 2
                res = self.drone.go_to_local_point(tx, ty, tz, yaw=cmd_yaw, time=cmd_time)
                if res is False:
                    raise RuntimeError("Автопилот отклонил команду go_to_local_point")

            rel_t = plan["rel_target"]
            extra_turn = f", fact_turn={turned_real:+.1f}°" if use_opt_yaw_rate and has_yaw else ""
            self.log(
                f"Сдвиг: fwd={step['fwd_m']:+.2f}, right={step['right_m']:+.2f}, "
                f"up={step['up_m']:+.2f}, yaw={step['yaw_deg']:+.1f}°{extra_turn} -> "
                f"rel=({rel_t[0]:+.2f}, {rel_t[1]:+.2f}, {rel_t[2]:.2f}), yaw0={self.yaw0:.1f}°"
            )

        if not self.manual_hover_active and not self.mission_active:
            self._start_external_hover_watchdog()

        return {
            "target": [round(tx, 3), round(ty, 3), round(tz, 3)],
            "rel_target": [round(v, 3) for v in rel_t],
            "nose_target": [*sdk_offset_to_nose(rel_t[0], rel_t[1], cyaw), round(rel_t[2], 3)],
            "yaw0_deg": round(self.yaw0, 1),
            "step": {
                "fwd_m": round(step["fwd_m"], 3),
                "right_m": round(step["right_m"], 3),
                "up_m": round(step["up_m"], 3),
                "yaw_deg": round(step["yaw_deg"], 1),
            },
        }

    def trigger_obstacle_brake(self, reason: str = "Препятствие/сетка по камере MAIN") -> Dict[str, Any]:
        """Экстренное торможение в текущей точке без отключения моторов при обнаружении сетки/препятствия спереди."""
        reason = str(reason or "Препятствие/сетка по камере MAIN")
        self._obstacle_brake_event.set()
        self._last_manual_cmd_ts = time.monotonic()
        st = enum_name(self.drone.get_fly_state())
        if st == "IN_SKY":
            pos = finite_tuple(self.drone.get_local_position_lps(), 3)
            if pos is not None:
                self.drone.go_to_local_point(pos[0], pos[1], pos[2], yaw=self.yaw0, time=1)
            self.log(f"🛑 ТОРМОЖЕНИЕ ПО КАМЕРЕ MAIN: {reason}")
            if not self.mission_active and not self.manual_hover_active and not self._landing_active:
                self._start_external_hover_watchdog()
        return {"ok": True, "braked": True, "fly_state": st, "reason": reason}

    def start_mission(
        self,
        zones: List[Dict[str, Any]],
        altitude_m: float = 1.35,
        hover_s: float = 2.0,
        gimbal_deg: float = GIMBAL_FORWARD_DEG,
        start_pos: Any = None,
        nose_first: bool = True,
    ) -> Dict[str, Any]:
        with self.mission_lock:
            if self.mission_active or self.manual_hover_active or self._landing_active:
                raise RuntimeError("Полёт уже выполняется! Сначала нажмите СТОП и дождитесь посадки.")
            clean_zones = normalize_zones(zones, max_offset_m=ZONE_MAX_OFFSET_M)
            if start_pos is not None:
                self.start_nose = normalize_start_pos(start_pos, default=self.start_nose)
            nav_err = self._check_preflight_nav_ready()
            if nav_err is not None:
                return nav_err
            self.nose_first_mode = bool(nose_first)
            alt = clamp(altitude_m, 0.85, 2.05)
            hover = clamp(hover_s, 0.8, 6.0)
            gimbal_clamped = clamp(gimbal_deg, GIMBAL_MIN_DEG, GIMBAL_MAX_DEG)

            self.emergency.clear()
            self.stop_event.clear()
            self._shock_event.clear()
            self._force_immediate_land.clear()
            self._obstacle_brake_event.clear()
            self.last_error = ""
            self.home = None
            self.cage_center = None
            self.cage_yaw0 = None
            self.mission_active = True
            self.mission_stage = "starting"
            self.zones_done = 0
            self.zones_total = len(clean_zones)
            self.current_zone = ""
            self.mission_thread = threading.Thread(
                target=self._run_mission_worker,
                args=(clean_zones, alt, hover, gimbal_clamped, self.nose_first_mode),
                name="zone-mission",
                daemon=True,
            )
            self.mission_thread.start()
            return {
                "started": True,
                "zones": len(clean_zones),
                "altitude_m": alt,
                "gimbal_deg": gimbal_clamped,
                "nose_first": self.nose_first_mode,
                "start_nose": list(self.start_nose),
            }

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
        ref = self.cage_center if self.cage_center is not None else self.home
        if ref is not None:
            dx, dy, dz = pos[0] - ref[0], pos[1] - ref[1], pos[2] - ref[2]
            cyaw = self.cage_yaw0 if self.cage_yaw0 is not None else self.yaw0
            cfwd, cright = sdk_offset_to_nose(dx, dy, cyaw)
            if abs(cfwd) > MAX_XY_GUARD_M or abs(cright) > MAX_XY_GUARD_M:
                raise RuntimeError(f"Выход за геофенсинг клетки XY: (fwd={cfwd:+.2f}, right={cright:+.2f}) м")
            if dz > MAX_Z_GUARD_M or dz < -0.35:
                raise RuntimeError(f"Выход за геофенсинг Z: {dz:.2f} м")
        return (pos[0], pos[1], pos[2])

    def _turn_and_fly_to(
        self,
        tx: float,
        ty: float,
        tz: float,
        label: str,
        stage_name: str,
        nose_first: bool = True,
    ) -> None:
        """
        Безопасный перелёт в точку (tx, ty, tz) СТРОГО ПЕРЕДОМ (Turn-Then-Fly):
        1) Если требуется вертикальный добор высоты после взлёта — сначала выходит на высоту tz.
        2) Если nose_first=True и горизонтальный шаг >= 0.08 м — РАЗВОРАЧИВАЕТСЯ НА МЕСТЕ лицом (камерой MAIN)
           на точку (tx, ty), исключая полёт боком или задом в слепую зону сетки.
        3) Летит вперёд по курсу с контролем геофенсинга и сигнала торможения от камеры MAIN.
        """
        cur = self._check_safe(airborne=True)
        if self._obstacle_brake_event.is_set():
            return

        # 1. Выход на рабочую высоту на месте перед горизонтальным движением
        dz_only = abs(cur[2] - tz)
        horiz_dist = math.hypot(tx - cur[0], ty - cur[1])
        if dz_only > 0.22 and horiz_dist > 0.10:
            climb_s = max(2, min(5, math.ceil(dz_only / CRUISE_SPEED_MPS)))
            self.drone.go_to_local_point(cur[0], cur[1], tz, yaw=self.yaw0, time=int(climb_s))
            t_c0 = time.monotonic()
            while time.monotonic() < t_c0 + climb_s + 1.8:
                p = self._check_safe(airborne=True)
                if self._obstacle_brake_event.is_set():
                    self.drone.go_to_local_point(p[0], p[1], p[2], yaw=self.yaw0, time=1)
                    self.log(f"Остановка набора высоты перед [{label}] по сигналу торможения камеры MAIN.")
                    return
                if time.monotonic() >= t_c0 + climb_s * 0.7 and abs(p[2] - tz) <= 0.14:
                    break
                time.sleep(0.10)
            cur = self._check_safe(airborne=True)
            horiz_dist = math.hypot(tx - cur[0], ty - cur[1])

        if self._obstacle_brake_event.is_set():
            return

        # 2. Разворот на месте носом (передней камерой MAIN) строго на целевую точку
        if nose_first and horiz_dist >= 0.08:
            raw_yaw = self.drone.get_local_yaw_lps()
            cur_yaw = float(raw_yaw) if (raw_yaw is not None and math.isfinite(float(raw_yaw))) else self.yaw0
            desired_yaw = compute_heading_to_point_deg(cur[0], cur[1], tx, ty, cur_yaw)
            turn_err = abs(angle_diff_deg(desired_yaw, cur_yaw))
            self.yaw0 = desired_yaw
            if turn_err >= MIN_TURN_IN_PLACE_DEG:
                turn_s = max(2, min(4, math.ceil(turn_err / TURN_RATE_DEG_PER_S)))
                self.mission_stage = f"turn_{stage_name}"
                self.set_led(1.0, 0.75, 0.0)
                self.log(
                    f"Разворот на месте -> курс {desired_yaw:+.0f}° (поворот {turn_err:.0f}°) лицом к [{label}] [{turn_s}s]"
                )
                self.drone.go_to_local_point(cur[0], cur[1], tz, yaw=self.yaw0, time=int(turn_s))
                t_t0 = time.monotonic()
                while time.monotonic() < t_t0 + turn_s + 1.8:
                    p_turn = self._check_safe(airborne=True)
                    ry = self.drone.get_local_yaw_lps()
                    cy_now = float(ry) if (ry is not None and math.isfinite(float(ry))) else self.yaw0
                    if self._obstacle_brake_event.is_set():
                        self.yaw0 = cy_now
                        self.drone.go_to_local_point(p_turn[0], p_turn[1], p_turn[2], yaw=self.yaw0, time=1)
                        self.log(f"Остановка разворота к [{label}] по торможению камеры MAIN — точка зафиксирована.")
                        return
                    if time.monotonic() >= t_t0 + turn_s * 0.65 and abs(angle_diff_deg(self.yaw0, cy_now)) <= 10.0:
                        break
                    time.sleep(0.10)
                cur = self._check_safe(airborne=True)

        if self._obstacle_brake_event.is_set():
            return

        # 3. Прямой перелёт передом в точку (tx, ty, tz)
        self.mission_stage = stage_name
        dist = math.dist(cur, (tx, ty, tz))
        if dist <= 0.06:
            return
        # Вертикальный набор высоты (например 0.4 -> 2.0 м) у Pioneer Mini 2 идёт ~0.16 м/с:
        # даём достаточный запас времени, чтобы первый кадр снимался уже на заданной высоте.
        vert_s = math.ceil(abs(tz - cur[2]) / 0.16)
        horiz_s = math.ceil(math.hypot(tx - cur[0], ty - cur[1]) / CRUISE_SPEED_MPS)
        travel_s = max(3, min(14, max(vert_s, horiz_s)))
        self.set_led(0.2, 0.5, 1.0)
        self.log(
            f"Полёт ПЕРЕДОМ -> [{label}] курс={self.yaw0:+.0f}°, SDK=({tx:+.2f}, {ty:+.2f}, {tz:.2f}) [{travel_s}s]"
        )
        self.drone.go_to_local_point(tx, ty, tz, yaw=self.yaw0, time=int(travel_s))

        t_start = time.monotonic()
        t_deadline = t_start + travel_s + 3.5
        while time.monotonic() < t_deadline:
            p = self._check_safe(airborne=True)
            if self._obstacle_brake_event.is_set():
                self.drone.go_to_local_point(p[0], p[1], p[2], yaw=self.yaw0, time=1)
                self.log(f"Остановка перед сеткой/препятствием на пути к [{label}] — точка зафиксирована безопасно.")
                return
            if time.monotonic() >= t_start + max(1.0, travel_s * 0.7) and math.dist(p, (tx, ty, tz)) <= 0.18:
                break
            time.sleep(0.10)

    def _run_mission_worker(
        self,
        zones: List[Dict[str, Any]],
        altitude_m: float,
        hover_s: float,
        gimbal_deg: float,
        nose_first: bool = True,
    ) -> None:
        took_off = False
        handed_off_to_hover = False
        run_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
        run_dir = self.outbox_dir / run_id
        frames_meta: List[Dict[str, Any]] = []
        try:
            self.outbox_dir.mkdir(parents=True, exist_ok=True)
            run_dir.mkdir(parents=True, exist_ok=True)
            self.last_run_id = run_id

            self.mission_stage = "preflight"
            nav_sys = self._safe_get_nav_system()
            batt = self.drone.get_battery_status()
            if nav_sys not in ("OPT", "LPS"):
                raise RuntimeError(f"Неверная навигация: {nav_sys} (нужна OPT или LPS)")
            if not batt or batt[0] < MIN_TAKEOFF_BATTERY_V:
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
            if not self.drone.arm(timeout=5, retries=1):
                raise RuntimeError("ARM отклонён (проверьте SwB / Copter_flyWithoutRc)")
            time.sleep(0.4)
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
            # ВАЖНО: фиксируем home XY (точку старта) и cage_center (истинный центр клетки 0,0) ПОСЛЕ взлёта!
            air_pos = self._check_safe(airborne=True)
            self.home = (air_pos[0], air_pos[1], ground_z)
            raw_yaw = self.drone.get_local_yaw_lps()
            self.yaw0 = float(raw_yaw) if (raw_yaw is not None and math.isfinite(float(raw_yaw))) else 0.0
            self.cage_yaw0 = self.yaw0
            self._est_yaw_deg = self.yaw0
            sf, sr = self.start_nose
            sdx, sdy = nose_to_sdk_offset(sf, sr, self.cage_yaw0)
            self.cage_center = (self.home[0] - sdx, self.home[1] - sdy, ground_z)
            self.log(
                f"В воздухе! Старт=({sf:+.2f}, {sr:+.2f}) м -> центр клетки SDK=({self.cage_center[0]:+.2f}, {self.cage_center[1]:+.2f}), yaw0={self.yaw0:.1f}°"
            )

            # Облёт по выбранным зонам относительно физического ЦЕНТРА клетки (0,0):
            # при nose_first=True дрон всегда разворачивается на месте камерой MAIN (+10°) к цели и летит ТОЛЬКО ПЕРЕДОМ,
            # а нижняя камера OPT (-90°) сканирует пол и мусор под дроном!
            for idx, zone in enumerate(zones, start=1):
                if self._obstacle_brake_event.is_set():
                    break
                fwd = float(zone["fwd"])
                right = float(zone["right"])
                zname = str(zone["name"])
                dx, dy = nose_to_sdk_offset(fwd, right, self.cage_yaw0)

                self.current_zone = zname
                tx, ty, tz = self.cage_center[0] + dx, self.cage_center[1] + dy, self.cage_center[2] + altitude_m
                self.log(
                    f"Зона {idx}/{len(zones)} [{zname}] клетка=({fwd:+.2f}, {right:+.2f}) м"
                )
                self._turn_and_fly_to(tx, ty, tz, label=zname, stage_name=f"zone_{idx:02d}", nose_first=nose_first)
                if self._obstacle_brake_event.is_set():
                    break

                # Зависание и синхронная съёмка с двух камер (MAIN по курсу + OPT -90° пол)
                self.set_led(0.0, 1.0, 0.3)
                hover_end = time.monotonic() + hover_s
                while time.monotonic() < hover_end:
                    self._check_safe(airborne=True)
                    if self._obstacle_brake_event.is_set():
                        break
                    time.sleep(0.10)
                if self._obstacle_brake_event.is_set():
                    break

                main_jpg = self.get_main_snapshot()
                opt_jpg = self.get_opt_snapshot()
                opt_fname: Optional[str] = None
                if opt_jpg:
                    opt_fname = f"opt_{idx:03d}.jpg"
                    (run_dir / opt_fname).write_bytes(opt_jpg)

                # Для ортофотоплана пола: если MAIN смотрит прямо по горизонту (>= -25°), основным кадром пола в архиве
                # выступает нижняя камера OPT (-90°), а обзорный кадр MAIN сохраняется как main_XXX.jpg / frame_XXX.jpg
                if main_jpg:
                    fname = f"frame_{idx:03d}.jpg"
                    (run_dir / fname).write_bytes(main_jpg)
                    p_now = self._check_safe(airborne=True)
                    frames_meta.append({
                        "file": opt_fname if (opt_fname and self.gimbal_deg >= -25.0) else fname,
                        "main_file": fname,
                        "opt_file": opt_fname,
                        "bytes": len(main_jpg),
                        "opt_bytes": len(opt_jpg) if opt_jpg else 0,
                        "sha256": hashlib.sha256(main_jpg).hexdigest(),
                        "zone": zname,
                        "gimbal_deg": round(self.gimbal_deg, 1),
                        "nose_target_m": [round(fwd, 3), round(right, 3), round(altitude_m, 3)],
                        "target_room_m": [round(right, 3), round(fwd, 3), round(altitude_m, 3)],
                        "sdk_offset_m": [round(dx, 3), round(dy, 3), round(altitude_m, 3)],
                        "start_nose_m": [round(sf, 3), round(sr, 3)],
                        "position_m": [round(v, 3) for v in p_now],
                        "drone_yaw_deg": round(self.yaw0, 1),
                        "yaw0_deg": round(self.cage_yaw0, 1),
                        "time": time.time(),
                    })
                    extra_opt = f" + {opt_fname}" if opt_fname else ""
                    self.log(f"Снимок {fname}{extra_opt} в зоне [{zname}] сохранён")
                elif opt_fname and opt_jpg:
                    p_now = self._check_safe(airborne=True)
                    frames_meta.append({
                        "file": opt_fname,
                        "opt_file": opt_fname,
                        "bytes": len(opt_jpg),
                        "opt_bytes": len(opt_jpg),
                        "sha256": hashlib.sha256(opt_jpg).hexdigest(),
                        "zone": zname,
                        "gimbal_deg": round(self.gimbal_deg, 1),
                        "nose_target_m": [round(fwd, 3), round(right, 3), round(altitude_m, 3)],
                        "target_room_m": [round(right, 3), round(fwd, 3), round(altitude_m, 3)],
                        "sdk_offset_m": [round(dx, 3), round(dy, 3), round(altitude_m, 3)],
                        "start_nose_m": [round(sf, 3), round(sr, 3)],
                        "position_m": [round(v, 3) for v in p_now],
                        "drone_yaw_deg": round(self.yaw0, 1),
                        "yaw0_deg": round(self.cage_yaw0, 1),
                        "time": time.time(),
                    })
                    self.log(f"Снимок OPT {opt_fname} в зоне [{zname}] сохранён (MAIN недоступна)")
                self.zones_done = idx

            if self._obstacle_brake_event.is_set():
                if not self.stop_event.is_set() and not self.emergency.is_set():
                    self._last_manual_cmd_ts = time.monotonic()
                    self.mission_active = False
                    self.set_led(0.0, 1.0, 0.4)
                    self._start_external_hover_watchdog()
                    handed_off_to_hover = self.manual_hover_active
                    self.log(
                        "Маршрут миссии прерван по торможению камеры MAIN -> переход в manual_hover без автопосадки."
                    )
            else:
                # Плавный возврат на исходную точку старта (self.home) ТОЖЕ СТРОГО ПЕРЕДОМ (с разворотом на месте)
                if math.hypot(sf, sr) < 0.05:
                    ret_label = "Возврат в центр"
                else:
                    ret_label = f"Возврат на старт ({sf:+.2f}, {sr:+.2f})"
                self.current_zone = ret_label
                tx, ty, tz = self.home[0], self.home[1], self.home[2] + min(altitude_m, 1.15)
                self._turn_and_fly_to(tx, ty, tz, label=ret_label, stage_name="return_start", nose_first=nose_first)

                if self._obstacle_brake_event.is_set():
                    if not self.stop_event.is_set() and not self.emergency.is_set():
                        self._last_manual_cmd_ts = time.monotonic()
                        self.mission_active = False
                        self.set_led(0.0, 1.0, 0.4)
                        self._start_external_hover_watchdog()
                        handed_off_to_hover = self.manual_hover_active
                        self.log(
                            "Возврат на старт прерван по торможению камеры MAIN -> переход в manual_hover без автопосадки."
                        )
                else:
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
                (run_dir / "run.json").write_text(
                    json.dumps(
                        {
                            "mode": "survey",
                            "agent_version": AGENT_VERSION,
                            "stage": self.mission_stage,
                            "finished": True,
                            "capture_complete": bool(frames_meta),
                            "latest": self.get_status(),
                            "frames": frames_meta,
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )
            except Exception:
                pass
            try:
                st = enum_name(self.drone.get_fly_state())
                if handed_off_to_hover and self.manual_hover_active:
                    pass
                elif took_off or st == "IN_SKY":
                    self._soft_land(reason=self.mission_stage or "Завершение миссии")
                elif st == "ARMED":
                    self.drone.disarm()
            finally:
                self.mission_active = False
                if not (handed_off_to_hover and self.manual_hover_active):
                    self.set_led(0.0, 1.0, 0.0)
                    self.current_zone = ""
                    if self.mission_stage in ("landing", "soft_landing"):
                        self.mission_stage = "idle"

    # ------------------------------------------------------------------ Onboard Autonomous Vision Exploration (Zero-Wi-Fi)
    def _explore_log(self, msg: str) -> None:
        line = f"[{time.strftime('%H:%M:%S')}] [ONBOARD-VISION] {msg}"
        self._explore_logs.append(line)
        self.log(f"[VISION] {msg}")

    def _decode_jpeg(self, raw: Optional[bytes]) -> Any:
        if not raw:
            return None
        cv2 = self._cv2
        if cv2 is None:
            import cv2 as _cv2
            cv2 = _cv2
            self._cv2 = cv2
        import numpy as np
        arr = np.frombuffer(raw, dtype=np.uint8)
        return cv2.imdecode(arr, cv2.IMREAD_COLOR) if arr.size else None

    def _make_onboard_scanner(self, stop_dist_m: float, fx_px: float, cell_pitch_m: float) -> Any:
        try:
            root_guess = Path(__file__).resolve().parents[1]
            if str(root_guess) not in sys.path:
                sys.path.insert(0, str(root_guess))
            from ground_station.vision.forward_net_scanner import ForwardNetScanner
            return ForwardNetScanner(
                fx_px=fx_px,
                fy_px=fx_px,
                cell_pitch_m=cell_pitch_m,
                stop_dist_m=stop_dist_m,
                turn_zone_m=stop_dist_m + 0.26,
            )
        except Exception:
            pass

        # Автономный встроенный фолбэк (если drone_agent.py залит одним файлом на ~/drone_agent.py)
        class _EmbeddedNetScanner:
            def __init__(self) -> None:
                self.stop_dist_m = stop_dist_m
                self.fx_px = fx_px
                self.cell_pitch_m = cell_pitch_m
                self._ema: Optional[float] = None

            def reset_filter(self) -> None:
                self._ema = None

            def analyze(
                self,
                bgr: Any,
                *,
                altitude_m: float = 1.5,
                gimbal_deg: float = 10.0,
                yolo_dets: Any = (),
                is_simulator: bool = False,
                telemetry_net_hint_m: Optional[float] = None,
            ) -> Dict[str, Any]:
                if bgr is None or getattr(bgr, "size", 0) == 0:
                    return {
                        "ok": False, "net_detected": False, "net_confidence": 0.0,
                        "visual_wall_dist_m": None, "wall_reached": False,
                        "obstacle_ahead": False, "recommended_action": "ADVANCE",
                        "sector_clearance": {"left": 0.5, "center": 0.5, "right": 0.5},
                        "wall_profile_local_m": [], "obstacles": [],
                    }
                import cv2 as _cv2
                import numpy as np
                h, w = bgr.shape[:2]
                gray = _cv2.cvtColor(bgr, _cv2.COLOR_BGR2GRAY)
                roi = gray[int(h * 0.05) : int(h * 0.48), :]
                k_v = _cv2.getStructuringElement(_cv2.MORPH_RECT, (9, 1))
                bh = _cv2.morphologyEx(roi, _cv2.MORPH_BLACKHAT, k_v)
                sig = bh.mean(axis=0).astype(np.float64)
                sig -= float(np.mean(sig))
                en = float(np.dot(sig, sig))
                dist_m: Optional[float] = None
                conf = 0.0
                if en > 1e-6 and float(np.percentile(bh, 95)) >= 14.0:
                    ac = np.correlate(sig, sig, mode="full")[len(sig) - 1 :] / en
                    lo, hi = max(16, int(w * 0.022)), min(240, int(w * 0.30))
                    pks = [(i, float(ac[i])) for i in range(lo + 1, min(hi, len(ac) - 1))
                           if ac[i] > ac[i - 1] and ac[i] >= ac[i + 1] and ac[i] > 0.14]
                    if pks:
                        mx = max(v for _, v in pks)
                        lag, conf = [p for p in pks if p[1] >= mx * 0.82][0]
                        raw_d = (self.fx_px * (w / 1080.0) * self.cell_pitch_m) / float(lag)
                        if 0.22 <= raw_d <= 4.2:
                            self._ema = raw_d if self._ema is None else (0.55 * raw_d + 0.45 * self._ema)
                            dist_m = round(float(self._ema), 3)
                obs = False
                obs_names = []
                for d in yolo_dets:
                    bb = d.get("bbox")
                    if bb and len(bb) == 4:
                        af = max(0.0, (bb[2] - bb[0]) * (bb[3] - bb[1])) / max(1.0, float(w * h))
                        cx = 0.5 * (bb[0] + bb[2]) / max(1.0, float(w))
                        obs_names.append(str(d.get("class") or "obj"))
                        if af >= 0.14 and 0.22 <= cx <= 0.78:
                            obs = True
                reached = bool(obs or (dist_m is not None and dist_m <= self.stop_dist_m))
                prof = [[dist_m, s] for s in (-0.35, 0.0, 0.35)] if dist_m is not None else []
                return {
                    "ok": True, "net_detected": dist_m is not None, "net_confidence": round(conf, 3),
                    "visual_wall_dist_m": dist_m, "wall_reached": reached, "obstacle_ahead": obs,
                    "status": "brake" if reached else "clear",
                    "recommended_action": "TURN_LEFT" if reached else "ADVANCE",
                    "sector_clearance": {"left": 0.7, "center": 0.2 if reached else 0.9, "right": 0.65},
                    "wall_profile_local_m": prof, "obstacles": obs_names[:5],
                }

        return _EmbeddedNetScanner()

    def _make_onboard_mapper(self) -> Any:
        try:
            root_guess = Path(__file__).resolve().parents[1]
            if str(root_guess) not in sys.path:
                sys.path.insert(0, str(root_guess))
            from ground_station.mapping.cage_3d_builder import Cage3DMapper
            return Cage3DMapper(ppm=220.0)
        except Exception:
            pass

        # Автономный компактный 3D-маппер для standalone-деплоя на борт
        class _EmbeddedCage3D:
            def __init__(self) -> None:
                self.wall_points: List[Dict[str, Any]] = []
                self._bins: Dict[str, List[float]] = {"north": [], "south": [], "east": [], "west": []}
                self.trajectory: List[Dict[str, Any]] = []
                self.trash_items: List[Dict[str, Any]] = []
                self.last_pose = (0.0, 0.0, 0.03, 0.0)
                self._visited: set[Tuple[int, int]] = set()
                self._walls_jpg: Dict[str, bytes] = {}

            def record_pose(self, fwd_m: float, right_m: float, z_m: float, yaw_deg: float,
                            stage: str = "", roll_deg: float = 0.0, pitch_deg: float = 0.0) -> None:
                x, y, z = round(float(right_m), 3), round(float(fwd_m), 3), round(float(z_m), 3)
                self.last_pose = (x, y, z, round(float(yaw_deg), 1))
                self.trajectory.append({"x": x, "y": y, "z": z, "yaw": round(float(yaw_deg), 1),
                                        "roll": round(float(roll_deg), 2), "pitch": round(float(pitch_deg), 2),
                                        "stage": stage, "t": round(time.time(), 2)})
                if z >= 0.35:
                    for ix in range(int(math.floor((x - z * 0.7) / 0.25)), int(math.floor((x + z * 0.7) / 0.25)) + 1):
                        for iy in range(int(math.floor((y - z * 0.45) / 0.25)), int(math.floor((y + z * 0.45) / 0.25)) + 1):
                            self._visited.add((ix, iy))

            def add_wall_observation(self, fwd_m: float, right_m: float, z_m: float, yaw_deg: float,
                                     scan: Dict[str, Any], main_bgr: Any = None) -> None:
                d = scan.get("visual_wall_dist_m")
                if d is None or not math.isfinite(float(d)):
                    return
                rad = math.radians(float(yaw_deg))
                ux, uy = -math.sin(rad), math.cos(rad)
                wx, wy = round(right_m + float(d) * ux, 3), round(fwd_m + float(d) * uy, 3)
                ang = wrap_angle_deg(yaw_deg)
                wn = "north" if -45 <= ang <= 45 else ("east" if -135 <= ang < -45 else ("west" if 45 < ang <= 135 else "south"))
                self.wall_points.append({"x": wx, "y": wy, "z": round(float(z_m), 3), "wall": wn, "conf": float(scan.get("net_confidence") or 0.5)})
                self._bins[wn].append(wy if wn in ("north", "south") else wx)
                if main_bgr is not None and wn not in self._walls_jpg:
                    import cv2 as _cv2
                    ok, enc = _cv2.imencode(".jpg", main_bgr, [_cv2.IMWRITE_JPEG_QUALITY, 82])
                    if ok:
                        self._walls_jpg[wn] = enc.tobytes()

            def add_opt_frame(self, *args: Any, **kwargs: Any) -> bool:
                return False

            def add_trash_observation(self, *, cls_name: str, x_m: float, y_m: float, conf: float, **kwargs: Any) -> Dict[str, Any]:
                for it in self.trash_items:
                    if math.hypot(it["x_m"] - x_m, it["y_m"] - y_m) <= 0.28:
                        it["observations"] += 1
                        return it
                it = {"id": len(self.trash_items) + 1, "class_name": cls_name, "x_m": round(x_m, 3),
                      "y_m": round(y_m, 3), "confidence": round(conf, 3), "observations": 1}
                self.trash_items.append(it)
                return it

            def find_next_unexplored_target(self, min_wall_clearance_m: float = 0.55) -> Optional[Tuple[float, float]]:
                return None

            def get_cage_estimate(self) -> Dict[str, Any]:
                x_max = round(median(self._bins["east"]), 3) if self._bins["east"] else 1.5
                x_min = round(median(self._bins["west"]), 3) if self._bins["west"] else -1.5
                y_max = round(median(self._bins["north"]), 3) if self._bins["north"] else 1.5
                y_min = round(median(self._bins["south"]), 3) if self._bins["south"] else -1.5
                cx, cy = round(0.5 * (x_min + x_max), 3), round(0.5 * (y_min + y_max), 3)
                dx, dy, dz, yaw = self.last_pose
                disc = {k: len(v) >= 2 for k, v in self._bins.items()}
                return {
                    "cage_bounds_m": {"x_min": x_min, "x_max": x_max, "y_min": y_min, "y_max": y_max, "z_min": 0.0, "z_max": 2.8},
                    "cage_size_m": [round(x_max - x_min, 3), round(y_max - y_min, 3), 2.8],
                    "cage_center_m": [cx, cy], "drone_world_m": [dx, dy, dz],
                    "drone_in_cage_m": [round(dx - cx, 3), round(dy - cy, 3), dz], "drone_yaw_deg": yaw,
                    "walls_discovered": disc, "walls_discovered_count": sum(1 for v in disc.values() if v),
                    "wall_points_count": len(self.wall_points), "trajectory_points": len(self.trajectory),
                    "trash_count": len(self.trash_items), "coverage_pct": min(100.0, round(len(self._visited) * 0.8, 1)),
                }

            def get_scene3d_payload(self, run_id: str = "ONBOARD_LIVE") -> Dict[str, Any]:
                return {"ok": True, "run_id": run_id, **self.get_cage_estimate(),
                        "wall_points": self.wall_points[-400:], "trajectory": self.trajectory[-400:],
                        "trash_items": self.trash_items, "wall_textures": sorted(self._walls_jpg.keys())}

            def export_run(self, out_dir: Path, run_id: Optional[str] = None, extra_meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
                out_dir.mkdir(parents=True, exist_ok=True)
                rid = run_id or out_dir.name
                for wn, raw in self._walls_jpg.items():
                    (out_dir / f"wall_{wn}.jpg").write_bytes(raw)
                sc = self.get_scene3d_payload(rid)
                if extra_meta:
                    sc["meta"] = extra_meta
                (out_dir / "cage_3d.json").write_text(json.dumps(sc, ensure_ascii=False, indent=2), encoding="utf-8")
                (out_dir / "detections.json").write_text(json.dumps({"run": rid, "items": self.trash_items}, ensure_ascii=False, indent=2), encoding="utf-8")
                (out_dir / "run.json").write_text(json.dumps({"mode": "vision_explore_3d", "stage": "complete", "finished": True, "capture_complete": True, "frames": []}, ensure_ascii=False, indent=2), encoding="utf-8")
                checks = {p.relative_to(out_dir).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in sorted(out_dir.rglob("*")) if p.is_file()}
                (out_dir / "manifest_sha256.json").write_text(json.dumps({"run_id": rid, "files": checks}, ensure_ascii=False, indent=2), encoding="utf-8")
                return sc

        return _EmbeddedCage3D()

    def _run_onboard_yolo_opt(self, opt_bgr: Any, conf: float = 0.30) -> List[Dict[str, Any]]:
        """Опциональный локальный оффлайн YOLO-инференс на борту (если заданы локальные веса)."""
        if opt_bgr is None or not self.vision_weights:
            return []
        wpath = Path(self.vision_weights).expanduser()
        if not wpath.exists():
            return []
        try:
            if self._onboard_yolo_model is None:
                from ultralytics import YOLO
                self._onboard_yolo_model = YOLO(str(wpath), task="detect")
            res = self._onboard_yolo_model.predict(source=opt_bgr, conf=conf, imgsz=640, verbose=False)[0]
            out: List[Dict[str, Any]] = []
            for b in res.boxes:
                cid = int(b.cls[0].item())
                out.append({
                    "class": str(res.names.get(cid, cid)),
                    "conf": round(float(b.conf[0].item()), 3),
                    "bbox": [int(round(v)) for v in b.xyxy[0].tolist()],
                })
            return out
        except Exception:
            return []

    def get_explore_status(self) -> Dict[str, Any]:
        cage = self.explore_mapper.get_cage_estimate() if self.explore_mapper is not None else {}
        return {
            "ok": True,
            "autonomous_onboard": True,
            "active": self.explore_active,
            "stage": self.explore_stage,
            "phase_detail": self.explore_detail,
            "legs_done": self.explore_legs_done,
            "max_legs": self.explore_max_legs,
            "turns_done": self.explore_turns_done,
            "last_error": self.last_error,
            "last_run_id": self.last_run_id,
            "last_scan": dict(self.explore_last_scan),
            "cage": cage,
            "has_3d_export": self.explore_last_export is not None,
            "export_files": (self.explore_last_export or {}).get("files", {}),
            "logs": list(self._explore_logs)[-30:],
        }

    def get_explore_scene3d(self) -> Dict[str, Any]:
        if self.explore_mapper is None:
            return {"ok": True, "run_id": self.last_run_id or "ONBOARD_IDLE", "explorer_active": False, "explorer_stage": "idle"}
        sc = self.explore_mapper.get_scene3d_payload(run_id=self.last_run_id or "ONBOARD_LIVE")
        sc["explorer_active"] = self.explore_active
        sc["explorer_stage"] = self.explore_stage
        sc["autonomous_onboard"] = True
        if self.explore_last_export and "files" in self.explore_last_export:
            sc["files"] = self.explore_last_export["files"]
        return sc

    def start_vision_explore(self, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        POST /explore/start: запускает 100% автономный бортовой полёт по зрению (MAIN + OPT).
        После запуска Wi-Fi больше не нужен: дрон сам облетает все стены, поворачивается у сеток,
        сканирует пол и мусор, строит 3D-модель и сохраняет её в outbox с SHA-256!
        """
        raw = dict(config or {})
        with self.mission_lock:
            if self.mission_active or self.explore_active or self.manual_hover_active or self._landing_active:
                raise RuntimeError("Полёт уже выполняется! Сначала завершите или остановите текущую миссию.")
            nav_err = self._check_preflight_nav_ready()
            if nav_err is not None:
                return nav_err
            st = enum_name(self.drone.get_fly_state())
            if st != "ON_LAND":
                raise RuntimeError(f"Дрон не на земле ({st})")
            batt = self.drone.get_battery_status()
            if not batt or batt[0] is None or not math.isfinite(batt[0]) or batt[0] < MIN_TAKEOFF_BATTERY_V:
                raise RuntimeError(f"Низкий заряд АКБ: {batt[0] if batt else 'нет данных'} V (< {MIN_TAKEOFF_BATTERY_V} V)")

            if raw.get("vision_weights"):
                self.vision_weights = str(raw["vision_weights"]).strip()

            cfg = {
                "altitude_m": clamp(float(raw.get("altitude_m", 1.50)), 0.90, 2.15),
                "stop_dist_m": clamp(float(raw.get("stop_dist_m", 0.82)), 0.55, 1.35),
                "step_m": clamp(float(raw.get("step_m", 0.28)), 0.18, 0.35),
                "max_legs": max(1, min(12, int(raw.get("max_legs", 5)))),
                "target_coverage_pct": clamp(float(raw.get("target_coverage_pct", 88.0)), 30.0, 100.0),
                "min_battery_v": clamp(float(raw.get("min_battery_v", 7.46)), 7.35, 7.90),
                "turn_direction": str(raw.get("turn_direction", "auto")).lower(),
                "return_to_center": bool(raw.get("return_to_center", True)),
                "gimbal_deg": clamp(float(raw.get("gimbal_deg", GIMBAL_FORWARD_DEG)), -80.0, 20.0),
                "fx_px": clamp(float(raw.get("fx_px", 1160.0)), 400.0, 2200.0),
                "cell_pitch_m": clamp(float(raw.get("cell_pitch_m", 0.075)), 0.03, 0.20),
                "yolo_conf": clamp(float(raw.get("yolo_conf", 0.30)), 0.10, 0.90),
                "is_simulator": bool(raw.get("is_simulator", False)),
                "step_pause_s": clamp(float(raw.get("step_pause_s", 0.35)), 0.05, 2.0),
                "sweep_mode": str(raw.get("sweep_mode", "auto")).strip().lower(),
                "grid_span_m": clamp(float(raw.get("grid_span_m", 0.78)), 0.45, 0.90),
                "record_video": bool(raw.get("record_video", True)),
                "hover_s": clamp(float(raw.get("hover_s", 0.90)), 0.20, 3.0),
            }

            self.emergency.clear()
            self.stop_event.clear()
            self._shock_event.clear()
            self._force_immediate_land.clear()
            self._obstacle_brake_event.clear()
            self.last_error = ""
            self.home = None
            self.cage_center = None
            self.cage_yaw0 = None
            self.explore_active = True
            self.explore_stage = "starting"
            self.explore_detail = "Запуск автономного бортового контура (Zero-Wi-Fi)"
            self.explore_legs_done = 0
            self.explore_max_legs = cfg["max_legs"]
            self.explore_turns_done = 0
            self.explore_last_scan = {}
            self.explore_last_export = None
            self._explore_logs.clear()
            self.explore_mapper = self._make_onboard_mapper()

            self.explore_thread = threading.Thread(
                target=self._run_vision_explore_worker,
                args=(cfg,),
                name="onboard-vision-explore",
                daemon=True,
            )
            self.explore_thread.start()
            return {"ok": True, "started": True, "autonomous_onboard": True, "config": cfg}

    def _run_vision_explore_worker(self, cfg: Dict[str, Any]) -> None:
        took_off = False
        run_id = "explore_" + datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")[:20]
        run_dir = self.outbox_dir / run_id
        scanner = self._make_onboard_scanner(cfg["stop_dist_m"], cfg["fx_px"], cfg["cell_pitch_m"])
        mapper = self.explore_mapper
        keyframes_meta: List[Dict[str, Any]] = []
        keyframe_idx = 0
        main_key_idx = 0
        video_stop = threading.Event()
        video_thread: Optional[threading.Thread] = None
        recorded_videos: Dict[str, Any] = {}

        def _start_video_recorder() -> None:
            nonlocal video_thread
            if not cfg.get("record_video", True) or cfg.get("is_simulator", False):
                return

            def _rec_loop() -> None:
                try:
                    import cv2 as _cv2
                    import numpy as _np
                except Exception:
                    return
                writers: Dict[str, Any] = {}
                files_used: Dict[str, str] = {}
                counts: Dict[str, int] = {"main": 0, "opt": 0}
                fps_rec = 10.0

                def _open_writer(tag: str, w: int, h: int) -> Any:
                    for ext, fourcc_str in ((".mp4", "mp4v"), (".avi", "MJPG")):
                        path = run_dir / f"flight_{tag}{ext}"
                        wr = _cv2.VideoWriter(str(path), _cv2.VideoWriter_fourcc(*fourcc_str), fps_rec, (w, h))
                        if wr is not None and wr.isOpened():
                            files_used[tag] = path.name
                            return wr
                        if wr is not None:
                            wr.release()
                    return None

                try:
                    while not video_stop.is_set() and self._running:
                        t0 = time.monotonic()
                        for tag, raw_jpg in (("main", self.get_main_snapshot()), ("opt", self.get_opt_snapshot())):
                            if not raw_jpg:
                                continue
                            arr = _np.frombuffer(raw_jpg, dtype=_np.uint8)
                            img = _cv2.imdecode(arr, _cv2.IMREAD_COLOR) if arr.size else None
                            if img is None or img.size == 0:
                                continue
                            h, w = img.shape[:2]
                            if tag not in writers:
                                writers[tag] = _open_writer(tag, w, h)
                            wr = writers.get(tag)
                            if wr is not None:
                                wr.write(img)
                                counts[tag] += 1
                        dt_s = time.monotonic() - t0
                        if dt_s < 1.0 / fps_rec:
                            video_stop.wait(1.0 / fps_rec - dt_s)
                finally:
                    for tag, wr in writers.items():
                        if wr is not None:
                            try:
                                wr.release()
                            except Exception:
                                pass
                    for tag, fname in files_used.items():
                        p = run_dir / fname
                        if p.is_file() and p.stat().st_size > 1024:
                            recorded_videos[tag] = {"file": fname, "frames": counts[tag], "bytes": p.stat().st_size}

            video_thread = threading.Thread(target=_rec_loop, name="onboard-video-rec", daemon=True)
            video_thread.start()

        def _stop_video_recorder() -> None:
            video_stop.set()
            if video_thread is not None and video_thread.is_alive():
                video_thread.join(timeout=4.0)

        try:
            self.outbox_dir.mkdir(parents=True, exist_ok=True)
            run_dir.mkdir(parents=True, exist_ok=True)
            self.last_run_id = run_id

            # 1. Предполёт и установка подвеса MAIN прямо (+10°) для контроля сетки на взлёте
            self.explore_stage = "preflight"
            self.mission_stage = "explore_preflight"
            self.set_gimbal(GIMBAL_FORWARD_DEG)
            samples = []
            for _ in range(4):
                samples.append(self._check_safe(airborne=False))
                time.sleep(0.06)
            ground_z = median(p[2] for p in samples)
            nav_sys = self._safe_get_nav_system()

            # Запуск непрерывной бортовой видеозаписи (MAIN + OPT, работает без Wi-Fi)
            _start_video_recorder()

            # 2. Взлёт и плавный выход на заданную высоту (например 2.00 м)
            self.explore_stage = "takeoff"
            self.mission_stage = "explore_takeoff"
            self.set_led(0.0, 0.85, 1.0)
            self._explore_log(f"Взлёт на {cfg['altitude_m']:.2f} м (автономно на борту, запись видео MAIN+OPT активна)...")
            if not self.drone.arm(timeout=5, retries=1):
                raise RuntimeError("ARM отклонён")
            time.sleep(0.35)
            took_off = True
            if not self._send_nowait(self.drone.takeoff):
                raise RuntimeError("TAKEOFF отклонён")

            tk_end = time.monotonic() + 10.0
            while time.monotonic() < tk_end:
                if self.stop_event.is_set() or self.emergency.is_set():
                    raise InterruptedError("Стоп во время взлёта")
                if enum_name(self.drone.get_fly_state()) == "IN_SKY":
                    break
                time.sleep(0.10)
            else:
                raise TimeoutError("Таймаут подтверждения IN_SKY")

            time.sleep(0.5)
            air_pos = self._check_safe(airborne=True)
            self.home = (air_pos[0], air_pos[1], ground_z)
            raw_yaw = self.drone.get_local_yaw_lps()
            self.yaw0 = float(raw_yaw) if (raw_yaw is not None and math.isfinite(float(raw_yaw))) else 0.0
            self.cage_yaw0 = self.yaw0
            self._est_yaw_deg = self.yaw0
            self.cage_center = self.home

            tz = self.home[2] + cfg["altitude_m"]
            dz_climb = abs(air_pos[2] - tz)
            if dz_climb > 0.12:
                climb_s = max(2, min(14, math.ceil(dz_climb / 0.16)))
                self._explore_log(f"Набор высоты до {cfg['altitude_m']:.2f} м ({climb_s} с)...")
                self.drone.go_to_local_point(self.home[0], self.home[1], tz, yaw=self.yaw0, time=int(climb_s))
                t_c = time.monotonic() + climb_s + 2.0
                while time.monotonic() < t_c:
                    p = self._check_safe(airborne=True)
                    d_tof = self.drone.get_dist_sensor_data()
                    h_now = (
                        float(d_tof)
                        if (d_tof is not None and math.isfinite(float(d_tof)) and 0.10 < float(d_tof) < 3.5)
                        else (p[2] - ground_z)
                    )
                    if abs(h_now - cfg["altitude_m"]) <= 0.12:
                        break
                    time.sleep(0.10)

            def _cur_pose() -> Tuple[float, float, float, float, float, float, Tuple[float, float, float]]:
                p = self._check_safe(airborne=True)
                dx, dy = p[0] - self.cage_center[0], p[1] - self.cage_center[1]
                fwd_m, right_m = sdk_offset_to_nose(dx, dy, self.cage_yaw0)
                d_tof = self.drone.get_dist_sensor_data()
                z_m = float(d_tof) if (d_tof is not None and math.isfinite(float(d_tof)) and 0.08 < float(d_tof) < 3.5) else max(0.05, p[2] - self.cage_center[2])
                ry = self.drone.get_local_yaw_lps()
                cyaw = float(ry) if (ry is not None and math.isfinite(float(ry))) else self.yaw0
                rel_yaw = angle_diff_deg(cyaw, self.cage_yaw0)
                roll_d, pitch_d = 0.0, 0.0
                if hasattr(self.drone, "get_orientation"):
                    try:
                        ori = finite_tuple(self.drone.get_orientation(), 3)
                        if ori:
                            roll_d, pitch_d = float(ori[0]), float(ori[1])
                    except Exception:
                        pass
                return fwd_m, right_m, z_m, rel_yaw, roll_d, pitch_d, p

            def _sense(
                *,
                save_keyframe: bool = False,
                save_main_keyframe: bool = False,
                zone_label: str = "",
                scan_forward: bool = True,
            ) -> Tuple[Dict[str, Any], Tuple[float, float, float, float, float, float, Tuple[float, float, float]]]:
                nonlocal keyframe_idx, main_key_idx
                pose = _cur_pose()
                fwd_m, right_m, z_m, rel_yaw, roll_d, pitch_d, raw_p = pose
                mapper.record_pose(fwd_m, right_m, z_m, rel_yaw, stage=self.explore_stage, roll_deg=roll_d, pitch_deg=pitch_d)

                main_jpg = self.get_main_snapshot()
                opt_jpg = self.get_opt_snapshot()
                main_bgr = self._decode_jpeg(main_jpg) if scan_forward else None
                opt_bgr = self._decode_jpeg(opt_jpg)

                if scan_forward:
                    scan = scanner.analyze(
                        main_bgr,
                        altitude_m=max(0.25, z_m),
                        gimbal_deg=self.gimbal_deg,
                        yolo_dets=(),
                        is_simulator=cfg["is_simulator"],
                    )
                    self.explore_last_scan = scan
                    mapper.add_wall_observation(fwd_m, right_m, z_m, rel_yaw, scan, main_bgr=main_bgr)
                else:
                    scan = dict(self.explore_last_scan or {"ok": True, "wall_reached": False})

                main_fname: Optional[str] = None
                if save_main_keyframe and main_jpg:
                    main_key_idx += 1
                    main_fname = f"main_key_{main_key_idx:03d}.jpg"
                    (run_dir / main_fname).write_bytes(main_jpg)

                if opt_bgr is not None:
                    mapper.add_opt_frame(opt_bgr, fwd_m, right_m, z_m, rel_yaw, roll_deg=roll_d, pitch_deg=pitch_d)
                    dets_opt = self._run_onboard_yolo_opt(opt_bgr, conf=cfg["yolo_conf"])
                    if dets_opt:
                        oh, ow = opt_bgr.shape[:2]
                        fx_opt = (ow * 0.5) / math.tan(math.radians(42.0))
                        rad = math.radians(rel_yaw)
                        ux, uy = -math.sin(rad), math.cos(rad)
                        rx, ry_v = math.cos(rad), math.sin(rad)
                        for d in dets_opt:
                            x1, y1, x2, y2 = d["bbox"]
                            u, v = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
                            p_r = ((u - ow * 0.5) / fx_opt) * z_m
                            p_f = ((oh * 0.5 - v) / fx_opt) * z_m
                            wx = right_m + p_f * ux + p_r * rx
                            wy = fwd_m + p_f * uy + p_r * ry_v
                            crop = opt_bgr[max(0, y1 - 10) : min(oh, y2 + 10), max(0, x1 - 10) : min(ow, x2 + 10)]
                            mapper.add_trash_observation(cls_name=d["class"], x_m=wx, y_m=wy, conf=d["conf"], crop_bgr=crop, source="onboard_yolo")

                    tilt_ok = (abs(roll_d) <= 8.0 and abs(pitch_d) <= 8.0) or save_main_keyframe
                    if (save_keyframe or save_main_keyframe) and opt_jpg and tilt_ok:
                        keyframe_idx += 1
                        kname = f"opt_key_{keyframe_idx:03d}.jpg"
                        (run_dir / kname).write_bytes(opt_jpg)
                        keyframes_meta.append({
                            "file": kname,
                            "main_file": main_fname,
                            "zone": zone_label,
                            "gimbal_deg": round(self.gimbal_deg, 1),
                            "fwd_m": round(fwd_m, 3),
                            "right_m": round(right_m, 3),
                            "z_m": round(z_m, 3),
                            "yaw_deg": round(rel_yaw, 1),
                            "roll_deg": round(roll_d, 2),
                            "pitch_deg": round(pitch_d, 2),
                            "time": time.time(),
                        })

                return scan, pose

            def _turn_to_rel_yaw(target_rel_yaw: float) -> None:
                _, _, _, cur_rel, _, _, p_now = _cur_pose()
                d_ang = angle_diff_deg(target_rel_yaw, cur_rel)
                target_sdk_yaw = wrap_angle_deg(self.cage_yaw0 + target_rel_yaw)
                self.yaw0 = target_sdk_yaw
                turn_s = max(1, min(4, math.ceil(abs(d_ang) / TURN_RATE_DEG_PER_S)))
                self.drone.go_to_local_point(p_now[0], p_now[1], tz, yaw=self.yaw0, time=int(turn_s))
                t_end = time.monotonic() + turn_s + 1.2
                while time.monotonic() < t_end:
                    self._check_safe(airborne=True)
                    ry = self.drone.get_local_yaw_lps()
                    cy = float(ry) if (ry is not None and math.isfinite(float(ry))) else self.yaw0
                    if abs(angle_diff_deg(self.yaw0, cy)) <= 8.0:
                        break
                    time.sleep(0.10)
                self.explore_turns_done += 1
                scanner.reset_filter()
                time.sleep(cfg["step_pause_s"])
                _sense(save_keyframe=True)

            def _battery_low() -> bool:
                b = self.drone.get_battery_status()
                return bool(b and b[0] is not None and math.isfinite(float(b[0])) and float(b[0]) <= cfg["min_battery_v"])

            # Первичное сканирование в центре (MAIN +10° вперёд по сетке)
            scanner.reset_filter()
            scan0, pose0 = _sense(save_keyframe=True, zone_label="CENTER_FWD", scan_forward=True)
            if cfg["turn_direction"] == "left":
                turn_sign = +1.0
            elif cfg["turn_direction"] == "right":
                turn_sign = -1.0
            else:
                sc_c = scan0.get("sector_clearance") or {}
                turn_sign = +1.0 if float(sc_c.get("left", 0.5)) >= float(sc_c.get("right", 0.5)) else -1.0

            # В режиме OPT у Pioneer Mini 2 курс get_local_yaw_lps() фиксирован на 0.0°:
            # вместо холостого кручения на месте выполняем плавный полный 9-точечный облёт всей клетки
            # (центр + весь периметр ±grid_span_m + возврат в центр) с цветным надиром MAIN (-80°) и OPT (-90°)!
            use_full_cage_grid = (
                cfg["sweep_mode"] == "full_cage_grid"
                or (cfg["sweep_mode"] == "auto" and not cfg["is_simulator"] and nav_sys == "OPT")
            )

            if use_full_cage_grid:
                span = cfg["grid_span_m"]
                waypoints = [
                    ("ЦЕНТР", 0.0, 0.0),
                    ("СЕВЕР", +span, 0.0),
                    ("СЕВЕРО-ВОСТОК", +span, +span),
                    ("ВОСТОК", 0.0, +span),
                    ("ЮГО-ВОСТОК", -span, +span),
                    ("ЮГ", -span, 0.0),
                    ("ЮГО-ЗАПАД", -span, -span),
                    ("ЗАПАД", 0.0, -span),
                    ("СЕВЕРО-ЗАПАД", +span, -span),
                ]
                self.explore_max_legs = len(waypoints)
                self._explore_log(
                    f"В воздухе ({pose0[2]:.2f} м)! Режим полного плавного облёта клетки ±{span:.2f} м "
                    f"(9 точек + центр, MAIN -80° цветной надир + OPT -90° + видео, сетка={scan0.get('visual_wall_dist_m')} м)."
                )
                # Переводим подвес MAIN в надир -80° для цветной 2D/3D-карты пола и YOLO по цветным кадрам
                self.set_gimbal(-80.0)
                time.sleep(0.75)

                for wp_idx, (wp_name, wf, wr) in enumerate(waypoints, start=1):
                    if self.stop_event.is_set() or self.emergency.is_set() or _battery_low():
                        break
                    self.explore_stage = "explore_forward"
                    self.mission_stage = f"explore_wp_{wp_idx:02d}"
                    self.explore_detail = f"Точка {wp_idx}/{len(waypoints)} [{wp_name}] ({wf:+.2f}, {wr:+.2f}) м"
                    self.set_led(0.2, 0.65, 1.0)

                    dx_s, dy_s = nose_to_sdk_offset(wf, wr, self.cage_yaw0)
                    tx, ty = self.cage_center[0] + dx_s, self.cage_center[1] + dy_s
                    cur_p = self._check_safe(airborne=True)
                    leg_dist = math.hypot(tx - cur_p[0], ty - cur_p[1])
                    if leg_dist > 0.08:
                        t_mov = max(2, min(6, math.ceil(leg_dist / 0.36)))
                        self._explore_log(f"Перелёт {wp_idx}/{len(waypoints)} -> [{wp_name}] ({wf:+.2f}, {wr:+.2f}) м [{t_mov} с]...")
                        self.drone.go_to_local_point(tx, ty, tz, yaw=self.yaw0, time=int(t_mov))
                        t_start = time.monotonic()
                        t_dl = t_start + t_mov + 2.2
                        last_mid_t = t_start
                        while time.monotonic() < t_dl:
                            p_m = self._check_safe(airborne=True)
                            now_t = time.monotonic()
                            if now_t - last_mid_t >= 0.90:
                                _sense(save_keyframe=True, save_main_keyframe=False, zone_label=f"TRANSIT_{wp_name}", scan_forward=False)
                                last_mid_t = now_t
                            if now_t >= t_start + max(0.8, t_mov * 0.65) and math.hypot(p_m[0] - tx, p_m[1] - ty) <= 0.14:
                                break
                            time.sleep(0.10)

                    # Стабилизация в точке и синхронная съёмка MAIN (-80° цвет) + OPT (-90° моно)
                    self.set_led(0.0, 1.0, 0.35)
                    t_hov = time.monotonic() + cfg["hover_s"]
                    while time.monotonic() < t_hov:
                        self._check_safe(airborne=True)
                        time.sleep(0.10)
                    _, p_cap = _sense(save_keyframe=True, save_main_keyframe=True, zone_label=wp_name, scan_forward=False)
                    self.explore_legs_done = wp_idx
                    self._explore_log(
                        f"Снято [{wp_name}] ({wp_idx}/{len(waypoints)}): pos=({p_cap[0]:+.2f}, {p_cap[1]:+.2f}, z={p_cap[2]:.2f} м)"
                    )

                # Возврат строго в исходный центр (0, 0) при фиксированном курсе yaw0 (без кружения!)
                if cfg["return_to_center"] and not self.stop_event.is_set() and not self.emergency.is_set():
                    self.explore_stage = "return_center"
                    self.explore_detail = "Плавный возврат в центр клетки (0.00, 0.00) м"
                    self.set_led(0.3, 0.9, 0.4)
                    cur_p = self._check_safe(airborne=True)
                    ret_dist = math.hypot(self.home[0] - cur_p[0], self.home[1] - cur_p[1])
                    ret_s = max(2, min(6, math.ceil(ret_dist / 0.34)))
                    self._explore_log(f"Возврат в центр клетки ({ret_dist:.2f} м, {ret_s} с)...")
                    self.drone.go_to_local_point(self.home[0], self.home[1], tz, yaw=self.yaw0, time=int(ret_s))
                    t_r0 = time.monotonic()
                    t_rdl = t_r0 + ret_s + 2.5
                    while time.monotonic() < t_rdl:
                        p_r = self._check_safe(airborne=True)
                        if time.monotonic() >= t_r0 + max(0.8, ret_s * 0.65) and math.hypot(p_r[0] - self.home[0], p_r[1] - self.home[1]) <= 0.14:
                            break
                        time.sleep(0.10)
                    time.sleep(0.6)
                    _sense(save_keyframe=True, save_main_keyframe=True, zone_label="ЦЕНТР_ФИНАЛ", scan_forward=False)
                    # Возвращаем подвес прямо (+10°) для контрольной панорамы и посадки
                    self.set_gimbal(GIMBAL_FORWARD_DEG)
                    time.sleep(0.55)
                    _sense(save_keyframe=False, save_main_keyframe=False, zone_label="CENTER_END_FWD", scan_forward=True)
            else:
                self._explore_log(f"В воздухе! Визуально до сетки: {scan0.get('visual_wall_dist_m')} м, обход: {'+90°' if turn_sign > 0 else '-90°'}")

                # 3. Автономный цикл по зрению с разворотом на сетку (симулятор / LPS с живым yaw)
                safe_xy = MAX_XY_GUARD_M - 0.20
                cmd_rel_yaw = 0.0
                for leg in range(1, cfg["max_legs"] + 1):
                    if self.stop_event.is_set() or self.emergency.is_set() or _battery_low():
                        break
                    self.explore_stage = "explore_forward"
                    self.mission_stage = f"explore_leg_{leg:02d}"
                    self.explore_detail = f"Проход {leg}/{cfg['max_legs']}: полёт прямо по MAIN до сетки"
                    self.set_led(0.2, 0.6, 1.0)

                    for _step in range(14):
                        if self.stop_event.is_set() or self.emergency.is_set() or _battery_low():
                            break
                        scan, (f0, r0, _z0, rel_y, _, _, p0) = _sense(save_keyframe=(_step % 2 == 0))
                        if scan.get("wall_reached"):
                            self._explore_log(f"Проход {leg}: сетка по MAIN на {scan.get('visual_wall_dist_m')} м -> стоп и разворот.")
                            break

                        step_d = cfg["step_m"]
                        vd = scan.get("visual_wall_dist_m")
                        if isinstance(vd, (int, float)):
                            step_d = max(0.16, min(step_d, max(0.0, float(vd) - cfg["stop_dist_m"]) * 0.78))

                        eff_yaw = rel_y if abs(angle_diff_deg(rel_y, cmd_rel_yaw)) <= 35.0 else cmd_rel_yaw
                        rad = math.radians(eff_yaw)
                        nf = f0 + step_d * math.cos(rad)
                        nr = r0 - step_d * math.sin(rad)
                        if abs(nf) > safe_xy or abs(nr) > safe_xy:
                            nf = clamp(nf, -safe_xy, safe_xy)
                            nr = clamp(nr, -safe_xy, safe_xy)
                            if math.hypot(nf - f0, nr - r0) < 0.08:
                                self._explore_log(f"Проход {leg}: достигнут безопасный предел клетки -> разворот.")
                                break

                        dx_s, dy_s = nose_to_sdk_offset(nf, nr, self.cage_yaw0)
                        tx, ty = self.cage_center[0] + dx_s, self.cage_center[1] + dy_s
                        t_mov = max(1, min(3, math.ceil(math.hypot(tx - p0[0], ty - p0[1]) / CRUISE_SPEED_MPS)))
                        self.drone.go_to_local_point(tx, ty, tz, yaw=self.yaw0, time=int(t_mov))

                        t_dl = time.monotonic() + t_mov + 0.8
                        while time.monotonic() < t_dl:
                            p_m = self._check_safe(airborne=True)
                            if math.hypot(p_m[0] - tx, p_m[1] - ty) <= 0.12:
                                break
                            time.sleep(0.10)
                        time.sleep(cfg["step_pause_s"])

                    self.explore_legs_done = leg
                    est_now = mapper.get_cage_estimate()
                    self._explore_log(
                        f"Проход {leg} завершён: стен={est_now['walls_discovered_count']}/4, "
                        f"клетка≈{est_now['cage_size_m'][0]:.2f}×{est_now['cage_size_m'][1]:.2f} м, "
                        f"покрытие={est_now['coverage_pct']:.0f}%"
                    )
                    if leg >= 4 and est_now["walls_discovered_count"] >= 4 and est_now["coverage_pct"] >= cfg["target_coverage_pct"]:
                        break

                    if leg < cfg["max_legs"] and not _battery_low():
                        self.explore_stage = "turn_at_net"
                        self.set_led(1.0, 0.75, 0.0)
                        cmd_rel_yaw = wrap_angle_deg(cmd_rel_yaw + turn_sign * 90.0)
                        self._explore_log(f"Разворот на месте -> курс {cmd_rel_yaw:+.0f}° на следующую сетку...")
                        _turn_to_rel_yaw(cmd_rel_yaw)
                        scan_post, _ = _sense(save_keyframe=False)
                        if scan_post.get("wall_reached"):
                            cmd_rel_yaw = wrap_angle_deg(cmd_rel_yaw + turn_sign * 90.0)
                            self._explore_log(f"Угол занят сеткой -> докручиваем на {cmd_rel_yaw:+.0f}°.")
                            _turn_to_rel_yaw(cmd_rel_yaw)

                # 4. Дообследование неисследованной внутренней зоны (frontier), если осталось покрытие и заряд
                est_pre = mapper.get_cage_estimate()
                if (
                    est_pre["walls_discovered_count"] >= 4
                    and est_pre["coverage_pct"] < cfg["target_coverage_pct"]
                    and not self.stop_event.is_set()
                    and not _battery_low()
                ):
                    frontier = mapper.find_next_unexplored_target(min_wall_clearance_m=0.60)
                    if frontier is not None:
                        self.explore_stage = "interior_sweep"
                        ff, fr = clamp(frontier[0], -safe_xy, safe_xy), clamp(frontier[1], -safe_xy, safe_xy)
                        self._explore_log(f"Дообследование внутренней зоны ({ff:+.2f}, {fr:+.2f}) м...")
                        dx_f, dy_f = nose_to_sdk_offset(ff, fr, self.cage_yaw0)
                        self._turn_and_fly_to(self.cage_center[0] + dx_f, self.cage_center[1] + dy_f, tz, label="Интерьер", stage_name="explore_interior", nose_first=True)
                        time.sleep(cfg["step_pause_s"])
                        _sense(save_keyframe=True)

                # 5. Возврат в вычисленный по зрению ЦЕНТР клетки и мягкая посадка
                if cfg["return_to_center"] and not self.stop_event.is_set() and not self.emergency.is_set():
                    est_c = mapper.get_cage_estimate()
                    cx_r, cy_f = est_c["cage_center_m"]
                    rf_c, rr_c = clamp(cy_f, -safe_xy, safe_xy), clamp(cx_r, -safe_xy, safe_xy)
                    dx_c, dy_c = nose_to_sdk_offset(rf_c, rr_c, self.cage_yaw0)
                    self.explore_stage = "return_center"
                    self._explore_log(f"Возврат в оценённый центр клетки ({rr_c:+.2f}, {rf_c:+.2f}) м...")
                    self._turn_and_fly_to(
                        self.cage_center[0] + dx_c,
                        self.cage_center[1] + dy_c,
                        self.cage_center[2] + min(cfg["altitude_m"], 1.15),
                        label="Центр клетки",
                        stage_name="explore_return",
                        nose_first=True,
                    )
                    _sense(save_keyframe=True)

            self.explore_stage = "soft_landing"
            self._soft_land(reason="Завершение бортового облёта клетки")
            _stop_video_recorder()

            # 6. Экспорт 3D-модели + keyframes + видео + SHA-256 прямо на бортовую eMMC (outbox)
            self.explore_stage = "exporting_3d"
            (run_dir / "frames_telemetry.json").write_text(
                json.dumps(
                    {
                        "run_id": run_id,
                        "sweep_mode": "full_cage_grid" if use_full_cage_grid else "vision_turn",
                        "altitude_m": cfg["altitude_m"],
                        "videos": recorded_videos,
                        "keyframes": keyframes_meta,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            export_res = mapper.export_run(
                run_dir,
                run_id=run_id,
                extra_meta={
                    "autonomous_onboard": True,
                    "sweep_mode": "full_cage_grid" if use_full_cage_grid else "vision_turn",
                    "keyframes": len(keyframes_meta),
                    "main_keyframes": main_key_idx,
                    "videos": recorded_videos,
                },
            )
            self.explore_last_export = export_res
            self.explore_stage = "complete"
            self.mission_stage = "complete"
            self._explore_log(
                f"Бортовой экспорт завершён: {run_id} (OPT={len(keyframes_meta)}, MAIN={main_key_idx}, видео={list(recorded_videos.keys())})"
            )

        except InterruptedError as exc:
            self.last_error = str(exc)
            self.explore_stage = "stopped"
            self._explore_log(f"Останов: {exc}")
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            self.explore_stage = "error"
            self._explore_log(f"Ошибка бортового исследования: {self.last_error}")
        finally:
            _stop_video_recorder()
            try:
                st = enum_name(self.drone.get_fly_state())
                if took_off and st == "IN_SKY":
                    self._soft_land(reason=self.explore_stage or "Завершение исследования")
                elif st == "ARMED":
                    self.drone.disarm()
            finally:
                self.explore_active = False
                self.set_led(0.0, 1.0, 0.0)
                if self.mission_stage.startswith("explore_") or self.mission_stage in ("landing", "soft_landing"):
                    self.mission_stage = "idle"

    def close(self) -> None:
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
            elif path == "/explore/status":
                self._send_json(agent.get_explore_status())
            elif path == "/explore/scene3d":
                self._send_json(agent.get_explore_scene3d())
            elif path == "/runs":
                runs = []
                outbox_root = agent.outbox_dir
                if outbox_root.is_dir():
                    allowed_ext = (".jpg", ".json", ".csv", ".obj", ".mtl", ".ply", ".mp4", ".avi")
                    for d in sorted(outbox_root.iterdir(), reverse=True):
                        if d.is_dir() and (d / "run.json").is_file():
                            files = sorted(
                                p.relative_to(d).as_posix()
                                for p in d.rglob("*")
                                if p.is_file() and p.suffix.lower() in allowed_ext
                            )
                            runs.append({"run": d.name, "files": files})
                self._send_json({"ok": True, "runs": runs[:30]})
            elif path.startswith("/runs/"):
                rel = path[len("/runs/"):].lstrip("/")
                parts = rel.split("/")
                if len(parts) < 2 or len(parts) > 3 or any(not p or p.startswith(".") or "\\" in p for p in parts):
                    self.send_error(400)
                    return
                outbox_root = agent.outbox_dir.resolve()
                target = (outbox_root / rel).resolve()
                if outbox_root not in target.parents or not target.is_file():
                    self.send_error(404)
                    return
                raw = target.read_bytes()
                ext = target.suffix.lower()
                ctype = (
                    "image/jpeg" if ext == ".jpg" else
                    "application/json" if ext == ".json" else
                    "text/csv" if ext == ".csv" else
                    "video/mp4" if ext == ".mp4" else
                    "video/x-msvideo" if ext == ".avi" else
                    "text/plain; charset=utf-8" if ext in (".obj", ".mtl", ".ply") else
                    "application/octet-stream"
                )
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
            if agent.control_token:
                received = self.headers.get("Authorization", "")
                expected = f"Bearer {agent.control_token}"
                if not hmac.compare_digest(received, expected):
                    self._send_json({"ok": False, "error": "Control token required"}, status=401)
                    return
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
                        altitude_m=float(body.get("altitude_m", 1.35)),
                        hover_s=float(body.get("hover_s", 2.0)),
                        gimbal_deg=float(body.get("gimbal_deg", agent.gimbal_deg)),
                        start_pos=body.get("start_pos"),
                        nose_first=bool(body.get("nose_first", True)),
                    )
                    self._send_json(res if "ok" in res else {"ok": True, **res})
                elif path in ("/mission/stop", "/land", "/explore/stop"):
                    msg = agent.stop_and_land()
                    self._send_json({"ok": True, "message": msg})
                elif path == "/explore/start":
                    res = agent.start_vision_explore(body)
                    self._send_json(res if "ok" in res else {"ok": True, **res})
                elif path == "/flight/obstacle_brake":
                    res = agent.trigger_obstacle_brake(
                        str(body.get("reason") or "Препятствие/сетка по камере MAIN")
                    )
                    self._send_json(res)
                elif path == "/flight/start_point":
                    raw_sp = body.get("start_pos") if "start_pos" in body else body
                    sf, sr = normalize_start_pos(raw_sp, default=agent.start_nose)
                    st_pt = agent.set_start_point(sf, sr)
                    self._send_json({"ok": True, "start_nose": list(st_pt)})
                elif path == "/flight/takeoff":
                    res = agent.manual_takeoff(
                        altitude_m=float(body.get("altitude_m", 1.2)),
                        start_pos=body.get("start_pos"),
                    )
                    self._send_json(res if "ok" in res else {"ok": True, **res})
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
    parser.add_argument("--fps", type=int, default=15)
    parser.add_argument("--vision-weights", default="", help="Локальный путь к модели YOLO на борту (без интернета)")
    parser.add_argument("--control-token-file", type=Path, default=None, help="Файл с Bearer-токеном для POST-команд")
    args = parser.parse_args()

    ctrl_token = None
    if args.control_token_file:
        ctrl_token = args.control_token_file.read_text(encoding="utf-8").strip()
        if len(ctrl_token) < 32:
            parser.error("Control token file must contain at least 32 characters")

    Path("/tmp/drone_agent.pid").write_text(str(os.getpid()), encoding="utf-8")
    agent = DroneAgent(
        stream_name=args.stream,
        fps=args.fps,
        control_token=ctrl_token,
        vision_weights=args.vision_weights,
    )
    srv = ReusableHTTPServer((args.host, args.port), make_handler(agent))
    print(
        f"[drone_agent] Ready ({AGENT_VERSION}) on http://{args.host}:{args.port} (HTTP /snapshot/main.jpg & /snapshot/opt.jpg)",
        flush=True,
    )
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        agent.close()


if __name__ == "__main__":
    main()
