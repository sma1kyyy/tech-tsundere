"""
Интерактивный физический и двухкамерный 3D-симулятор Геоскан Пионер Мини 2 в клетке 3.0 × 3.0 × 3.0 м.
Команда «Цундере» — tech-tsundere.

Используется на публичном облачном сервере (Tailscale Funnel) и при демонстрации без физического БПЛА:
- Камера 1 (MAIN, 1080×720, цветная OV13B10 на сервоподвесе -80°..+30°): честная перспективная
  3D-проекция пола клетки, объектов мусора и сетки ограждения (видно сетку при взгляде прямо +10°
  и пол с объектами при наклоне вниз -80°!).
- Камера 2 (OPT, 1280×800, фиксированная нижняя OV9281 -90° надир): всегда смотрит строго вертикально
  вниз на пол клетки независимо от угла сервопривода MAIN.
- Полностью повторяет контракт бортового агента v3-dualcam-softland, включая двухступенчатую мягкую
  посадку (0.55 м -> LAND), полёт по зонам относительно носа (FLU) и ручные шаги nudge.
"""

from __future__ import annotations

from collections import deque
import math
import threading
import time
from typing import Any, Dict, List, Optional, Tuple


from pioneer_kit.drone_agent import (
    MANUAL_HOVER_TIMEOUT_S, MANUAL_TAKEOFF_ALT_MIN_M, MANUAL_TAKEOFF_ALT_MAX_M,
    clamp, compute_nudge_target, normalize_zones,
)

SIM_TRASH_OBJECTS = [
    {"id": 1, "class": "bottle", "label": "ПЭТ Бутылка", "fwd": 0.46, "right": -0.38, "color": (235, 175, 45), "size": (0.20, 0.08)},
    {"id": 2, "class": "cup", "label": "Стакан", "fwd": 0.42, "right": 0.44, "color": (240, 242, 248), "size": (0.11, 0.11)},
    {"id": 3, "class": "backpack", "label": "Пакет / Сумка", "fwd": -0.44, "right": 0.36, "color": (75, 95, 215), "size": (0.26, 0.22)},
    {"id": 4, "class": "bottle", "label": "Банка", "fwd": -0.40, "right": -0.45, "color": (60, 195, 120), "size": (0.14, 0.08)},
    {"id": 5, "class": "book", "label": "Картон / Упаковка", "fwd": 0.06, "right": 0.48, "color": (95, 155, 215), "size": (0.22, 0.16)},
]


class PioneerSimulator:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.logs: deque[str] = deque(maxlen=40)
        self.fly_state = "ON_LAND"
        self.battery_v = 8.32
        self.battery_temp_c = 28.5
        self.fwd_m = 0.0
        self.right_m = 0.0
        self.z_m = 0.03
        self.vx = 0.0
        self.vy = 0.0
        self.vz = 0.0
        self.roll_deg = 0.0
        self.pitch_deg = 0.0
        self.yaw_deg = 0.0
        self.yaw0_deg = 0.0
        self.gimbal_deg = -80.0
        self.target_gimbal_deg = -80.0
        self.servo_holds = 1

        self.mission_active = False
        self.mission_stage = "idle"
        self.current_zone = ""
        self.zones_done = 0
        self.zones_total = 0
        self.last_error = ""
        self._stop_ev = threading.Event()
        self.manual_hover_timeout_s = MANUAL_HOVER_TIMEOUT_S
        self._last_manual_cmd_ts = 0.0

        self._target_pos = [0.0, 0.0, 0.03, 0.0]  # fwd, right, z, yaw
        self._floor_tex = None
        self._running = True
        self.log("3D-симулятор Пионер Мини 2 готов (2 камеры: MAIN + OPT −90°).")
        threading.Thread(target=self._physics_loop, daemon=True).start()

    def log(self, msg: str) -> None:
        self.logs.append(f"[{time.strftime('%H:%M:%S')}] [SIM] {msg}")

    def _physics_loop(self) -> None:
        dt = 0.05
        while self._running:
            with self._lock:
                # Плавно крутим сервопривод (скорость реального серво ~180 град/с)
                g_err = self.target_gimbal_deg - self.gimbal_deg
                self.gimbal_deg += max(-9.0, min(9.0, g_err))
                self.servo_holds += 1

                if self.fly_state == "IN_SKY":
                    self.battery_v = max(7.55, self.battery_v - 0.00015)
                    tf, tr, tz, tyaw = self._target_pos
                    ef, er, ez = tf - self.fwd_m, tr - self.right_m, tz - self.z_m
                    max_xy = 0.28 * dt
                    max_z = 0.26 * dt
                    step_f = max(-max_xy, min(max_xy, ef * 0.22))
                    step_r = max(-max_xy, min(max_xy, er * 0.22))
                    step_z = max(-max_z, min(max_z, ez * 0.22))
                    self.vx = round(step_f / dt, 3)
                    self.vy = round(-step_r / dt, 3)
                    self.vz = round(step_z / dt, 3)
                    self.fwd_m += step_f
                    self.right_m += step_r
                    self.z_m = max(0.03, self.z_m + step_z)
                    self.pitch_deg = round(-self.vx * 11.0, 2)
                    self.roll_deg = round((step_r / dt) * 11.0, 2)
                    eyaw = (tyaw - self.yaw_deg + 180.0) % 360.0 - 180.0
                    self.yaw_deg += max(-2.5, min(2.5, eyaw * 0.25))
                else:
                    self.vx = self.vy = self.vz = 0.0
                    self.roll_deg = self.pitch_deg = 0.0
                    self.z_m = 0.03
                idle_expired = (self.mission_stage == "manual_hover" and
                                time.monotonic() - self._last_manual_cmd_ts >= self.manual_hover_timeout_s)
            if idle_expired:
                self.stop_and_land()
            time.sleep(dt)

    def set_gimbal(self, angle: float) -> Dict[str, Any]:
        clamped = clamp(angle, -80.0, 30.0)
        with self._lock:
            self.target_gimbal_deg = clamped
        self.log(f"Сервоподвес MAIN -> {clamped:.0f}°")
        return {"ok": True, "angle": clamped, "servo_ok": True}

    def sweep_gimbal(self) -> Dict[str, Any]:
        def _run() -> None:
            prev = self.target_gimbal_deg
            self.log("Тест сервопривода: +10° -> -45° -> -80°...")
            for ang in (10.0, -45.0, -80.0, prev):
                self.set_gimbal(ang)
                time.sleep(0.75)

        threading.Thread(target=_run, daemon=True).start()
        return {"ok": True, "sweeping": True}

    def takeoff_hover(self, altitude_m: float = 1.25) -> Dict[str, Any]:
        alt = clamp(altitude_m, MANUAL_TAKEOFF_ALT_MIN_M, MANUAL_TAKEOFF_ALT_MAX_M)
        with self._lock:
            if self.fly_state != "ON_LAND":
                return {"ok": False, "error": "Дождитесь посадки перед новым взлётом"}
            self._last_manual_cmd_ts = time.monotonic()
            self._stop_ev.clear()
            self.fly_state = "IN_SKY"
            self.mission_stage = "manual_hover"
            self._target_pos = [self.fwd_m, self.right_m, alt, self.yaw_deg]
        self.log(f"Взлёт в режим зависания на {alt:.2f} м")
        return {"ok": True, "altitude_m": alt}

    def nudge(self, fwd_m: float = 0.0, right_m: float = 0.0,
              up_m: float = 0.0, yaw_deg: float = 0.0) -> Dict[str, Any]:
        with self._lock:
            if self.fly_state != "IN_SKY":
                return {"ok": False, "error": "Сначала выполните взлёт (Дрон на земле)"}
            if self.mission_stage != "manual_hover" or self._stop_ev.is_set():
                return {"ok": False, "error": "Сдвиг доступен только в ручном режиме"}
            target_fwd, target_right, target_z, target_yaw = self._target_pos
            plan = compute_nudge_target(
                (target_fwd, -target_right, target_z), (0.0, 0.0, 0.0),
                self.yaw_deg, target_yaw, fwd_m, right_m, up_m, yaw_deg,
            )
            nf, left, nz = plan["target"]
            nr = -left
            self._target_pos = [nf, nr, nz, plan["yaw0_deg"]]
            self._last_manual_cmd_ts = time.monotonic()
        self.log(f"Шаг по носу -> fwd={nf:+.2f}, right={nr:+.2f}, z={nz:.2f} м")
        return {"ok": True, "target": [nf, nr, nz]}

    def _soft_land_sim(self, reason: str = "Штатная посадка") -> None:
        self.log(f"Двухступенчатая мягкая посадка ({reason})...")
        with self._lock:
            if self.fly_state != "IN_SKY":
                self.mission_active = False
                self.mission_stage = "idle"
                return
            self.mission_stage = "soft_landing"
            self._target_pos = [self.fwd_m, self.right_m, min(self.z_m, 0.55), self.yaw_deg]

        t0 = time.monotonic()
        while time.monotonic() - t0 < 4.5:
            if self.z_m <= 0.62:
                break
            time.sleep(0.1)
        self.log("Ступень 2: выравнивание на 0.55 м над полом...")
        time.sleep(0.65)
        with self._lock:
            self._target_pos[2] = 0.03
        time.sleep(1.1)
        with self._lock:
            self.fly_state = "ON_LAND"
            self.z_m = 0.03
            self.mission_active = False
            self.mission_stage = "idle"
            self.current_zone = ""
        self.log("Мягкая посадка завершена (ON_LAND) ✓")

    def stop_and_land(self) -> Dict[str, Any]:
        with self._lock:
            if self.fly_state == "ON_LAND" or self._stop_ev.is_set() or self.mission_stage == "soft_landing":
                return {"ok": True, "message": self.mission_stage}
            self._stop_ev.set()
            # A mission worker owns its entire flight including the landing.
            if not self.mission_active:
                self.mission_stage = "soft_landing"
                threading.Thread(target=self._soft_land_sim, args=("Команда СТОП",), daemon=True).start()
        return {"ok": True, "message": "Soft landing started"}

    def start_mission(self, zones: List[Dict[str, Any]], altitude_m: float = 1.35,
                      hover_s: float = 2.0, gimbal_deg: float = -80.0) -> Dict[str, Any]:
        try:
            clean = normalize_zones(zones)
            alt = clamp(altitude_m, 0.85, 2.05)
            hover = clamp(hover_s, 0.8, 6.0)
            angle = clamp(gimbal_deg, -80, 30)
        except (ValueError, TypeError) as exc:
            return {"ok": False, "error": str(exc)}
        with self._lock:
            if self.fly_state != "ON_LAND":
                return {"ok": False, "error": "Дождитесь посадки перед новым облётом"}
            self._stop_ev.clear()
            self.mission_active = True
            self.mission_stage = "takeoff"
            self.zones_done = 0
            self.zones_total = len(clean)
            self.fly_state = "IN_SKY"
            self._target_pos = [self.fwd_m, self.right_m, alt, self.yaw0_deg]
            self.target_gimbal_deg = angle

        def _worker() -> None:
            self.log(f"Взлёт на {alt:.2f} м, зон в маршруте: {len(clean)}")
            t_tk = time.monotonic() + 10.0
            while time.monotonic() < t_tk and not self._stop_ev.is_set():
                if abs(self.z_m - alt) < 0.12:
                    break
                time.sleep(0.1)

            for idx, z in enumerate(clean, 1):
                if self._stop_ev.is_set():
                    break
                with self._lock:
                    self.mission_stage = f"zone_{idx:02d}"
                    self.current_zone = z["name"]
                    self._target_pos = [z["fwd"], z["right"], alt, self.yaw0_deg]
                self.log(f"Зона {idx}/{len(clean)} [{z['name']}] -> fwd={z['fwd']:+.2f}, right={z['right']:+.2f} м")
                t_reach = time.monotonic() + 8.0
                while time.monotonic() < t_reach and not self._stop_ev.is_set():
                    if math.hypot(self.fwd_m - z["fwd"], self.right_m - z["right"]) < 0.08:
                        break
                    time.sleep(0.1)
                t_hov = time.monotonic() + hover
                while time.monotonic() < t_hov and not self._stop_ev.is_set():
                    time.sleep(0.1)
                with self._lock:
                    if not self._stop_ev.is_set():
                        self.zones_done = idx

            if not self._stop_ev.is_set():
                with self._lock:
                    self.mission_stage = "return_center"
                    self.current_zone = "Возврат в центр"
                    self._target_pos = [0.0, 0.0, min(alt, 1.15), self.yaw0_deg]
                t_ret = time.monotonic() + 3.5
                while time.monotonic() < t_ret and not self._stop_ev.is_set():
                    if math.hypot(self.fwd_m, self.right_m) < 0.09:
                        break
                    time.sleep(0.1)
            self._soft_land_sim("Завершение маршрута" if not self._stop_ev.is_set() else "Останов")

        threading.Thread(target=_worker, daemon=True).start()
        return {"ok": True, "started": True, "zones": len(clean), "altitude_m": alt}

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "agent_version": "v3-dualcam-softland",
                "is_simulator": True,
                "soft_land": True,
                "fly_state": self.fly_state,
                "battery_v": round(self.battery_v, 2),
                "battery_temp_c": round(self.battery_temp_c, 1),
                "nav_system": "OPT",
                "nav_status": "OK",
                "position": [round(self.fwd_m, 3), round(-self.right_m, 3), round(self.z_m, 3)],
                "rel_position": [round(self.fwd_m, 3), round(-self.right_m, 3), round(self.z_m, 3)],
                "nose_position": [round(self.fwd_m, 3), round(self.right_m, 3), round(self.z_m, 3)],
                "orientation": [self.roll_deg, self.pitch_deg, round(self.yaw_deg, 1)],
                "velocity": [self.vx, self.vy, self.vz],
                "yaw_deg": round(self.yaw_deg, 1),
                "yaw0_deg": round(self.yaw0_deg, 1),
                "dist_m": round(self.z_m, 3),
                "gimbal_deg": round(self.gimbal_deg, 1),
                "servo_ok": True,
                "servo_holds": self.servo_holds,
                "camera_ok": True,
                "camera_fps": 20.0,
                "opt_camera_ok": True,
                "opt_camera_fps": 20.0,
                "mission_active": self.mission_active,
                "manual_hover_active": self.mission_stage == "manual_hover",
                "manual_idle_remaining_s": round(max(0.0, self.manual_hover_timeout_s - (
                    time.monotonic() - self._last_manual_cmd_ts)), 1) if self.mission_stage == "manual_hover" else None,
                "mission_stage": self.mission_stage,
                "current_zone": self.current_zone,
                "zones_done": self.zones_done,
                "zones_total": self.zones_total,
                "last_error": self.last_error,
                "last_run_id": "SIM_LIVE",
                "logs": list(self.logs),
                "time": time.time(),
            }

    # --- Dual-camera synthetic 3D cage renderer ---
    def _ensure_floor_texture(self):
        if self._floor_tex is not None:
            return self._floor_tex
        import cv2
        import numpy as np

        S = 1200  # 1200 px = 3.0 m => 400 px/m
        ppm = 400.0
        rng = np.random.default_rng(42)
        tex = rng.integers(36, 48, size=(S, S, 3), dtype=np.uint8)
        tex[:, :, 0] += 10  # холодный графитовый оттенок покрытия площадки

        def m2px(fwd: float, right: float) -> Tuple[int, int]:
            x = int(round(S / 2 + right * ppm))
            y = int(round(S / 2 - fwd * ppm))
            return x, y

        # Сетка 0.5 м
        for g in np.arange(-1.5, 1.51, 0.25):
            x0, y0 = m2px(g, -1.5)
            x1, y1 = m2px(g, 1.5)
            col = (72, 64, 56) if abs(g % 0.5) < 1e-6 else (54, 48, 42)
            cv2.line(tex, (x0, y0), (x1, y1), col, 1)
            xa, ya = m2px(-1.5, g)
            xb, yb = m2px(1.5, g)
            cv2.line(tex, (xa, ya), (xb, yb), col, 1)

        # Геофенсинг +-0.85 м и безопасный квадрат зон +-0.50 м
        cv2.rectangle(tex, m2px(0.85, -0.85), m2px(-0.85, 0.85), (65, 70, 175), 2)
        cv2.rectangle(tex, m2px(0.60, -0.60), m2px(-0.60, 0.60), (140, 110, 50), 2)

        # Стартовая площадка H в центре
        cx, cy = m2px(0.0, 0.0)
        cv2.circle(tex, (cx, cy), 56, (75, 145, 220), 2, cv2.LINE_AA)
        cv2.putText(tex, "H", (cx - 15, cy + 15), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (95, 175, 245), 3, cv2.LINE_AA)
        cv2.arrowedLine(tex, (cx, cy - 25), (cx, cy - 95), (90, 220, 140), 3, tipLength=0.25)
        cv2.putText(tex, "NOSE +FWD", (cx - 52, cy - 108), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (110, 230, 155), 1, cv2.LINE_AA)

        # Объекты мусора на полу
        for obj in SIM_TRASH_OBJECTS:
            ox, oy = m2px(obj["fwd"], obj["right"])
            w_px = int(obj["size"][0] * ppm / 2)
            h_px = int(obj["size"][1] * ppm / 2)
            # Тень
            cv2.ellipse(tex, (ox + 6, oy + 6), (w_px + 4, h_px + 4), 20, 0, 360, (22, 22, 24), -1, cv2.LINE_AA)
            if obj["class"] == "cup":
                cv2.circle(tex, (ox, oy), w_px, obj["color"], -1, cv2.LINE_AA)
                cv2.circle(tex, (ox, oy), max(4, w_px - 6), (195, 200, 210), 2, cv2.LINE_AA)
            else:
                cv2.rectangle(tex, (ox - w_px, oy - h_px), (ox + w_px, oy + h_px), obj["color"], -1)
                cv2.rectangle(tex, (ox - w_px, oy - h_px), (ox + w_px, oy + h_px), (245, 245, 250), 2)
            cv2.putText(tex, obj["class"].upper(), (ox - w_px, oy - h_px - 6),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.42, (220, 230, 255), 1, cv2.LINE_AA)

        self._floor_tex = tex
        return tex

    def _render_camera(self, name: str, width: int, height: int, fov: float):
        """Project the metre-calibrated floor texture into a pinhole camera."""
        import cv2
        import numpy as np

        st = self.get_status()
        fwd, right, altitude = st["nose_position"]
        # The texture occupies 1200 px across the 3 m cage, with forward pointing up.
        tex_to_room = np.array([
            [0., -1 / 400., 1.5 - fwd],
            [1 / 400., 0., -1.5 - right],
            [0., 0., 1.],
        ])
        yaw = math.radians(st["yaw_deg"] - st["yaw0_deg"])
        c, s = math.cos(yaw), math.sin(yaw)
        room_to_nose = np.array([[c, -s, 0.], [s, c, 0.], [0., 0., 1.]])
        pitch = math.radians(90 if name == "opt" else 10 - st["gimbal_deg"])
        cp, sp = math.cos(pitch), math.sin(pitch)
        camera = np.array([[0., 1., 0.], [-sp, 0., altitude * cp], [cp, 0., altitude * sp]])
        focal = width / (2 * math.tan(math.radians(fov / 2)))
        intrinsics = np.array([[focal, 0., width / 2], [0., focal, height / 2], [0., 0., 1.]])
        matrix = intrinsics @ camera @ room_to_nose @ tex_to_room
        image = cv2.warpPerspective(self._ensure_floor_texture(), matrix, (width, height),
                                    borderValue=(26, 24, 24))
        if cp > 0.001:
            horizon = min(height, max(0, round(height / 2 - focal * sp / cp)))
            if horizon > 0:
                net = image[:horizon]
                net[:] = (34, 24, 18)
                for k in range(-height, width + height, 34):
                    cv2.line(net, (k, 0), (k + horizon, horizon), (70, 95, 125), 1, cv2.LINE_AA)
                    cv2.line(net, (k, 0), (k - horizon, horizon), (70, 95, 125), 1, cv2.LINE_AA)
        if name == "opt":
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            image = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)

        dets = []
        for obj in SIM_TRASH_OBJECTS:
            pixel = matrix @ [600. + obj["right"] * 400., 600. - obj["fwd"] * 400., 1.]
            depth = pixel[2]
            if depth <= 0.:
                continue
            x, y = pixel[:2] / depth
            bw, bh = (focal * size / depth for size in obj["size"])
            if not (bw / 2 < x < width - bw / 2 and bh / 2 < y < height - bh / 2):
                continue
            dets.append({
                "class": obj["class"], "conf": 0.89 if name == "opt" else 0.93, "camera": name,
                "bbox": [round(2 * x - bw), round(2 * y - bh), round(2 * x + bw), round(2 * y + bh)],
            })
        return cv2.resize(image, (width * 2, height * 2)), dets

    def render_opt_frame(self) -> Tuple[Any, List[Dict[str, Any]]]:
        return self._render_camera("opt", 640, 400, 84.0)

    def render_main_frame(self) -> Tuple[Any, List[Dict[str, Any]]]:
        return self._render_camera("main", 540, 360, 70.0)
