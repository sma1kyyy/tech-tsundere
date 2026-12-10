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
            time.sleep(dt)

    def set_gimbal(self, angle: float) -> Dict[str, Any]:
        clamped = max(-80.0, min(30.0, float(angle)))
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
        alt = max(0.85, min(1.95, float(altitude_m)))
        with self._lock:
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
            nf = max(-0.75, min(0.75, self._target_pos[0] + max(-0.35, min(0.35, float(fwd_m)))))
            nr = max(-0.75, min(0.75, self._target_pos[1] + max(-0.35, min(0.35, float(right_m)))))
            nz = max(0.60, min(2.00, self._target_pos[2] + max(-0.30, min(0.30, float(up_m)))))
            ny = self._target_pos[3] + max(-25.0, min(25.0, float(yaw_deg)))
            self._target_pos = [nf, nr, nz, ny]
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
            self._target_pos[2] = min(self.z_m, 0.55)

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
        self._stop_ev.set()
        threading.Thread(target=self._soft_land_sim, args=("Команда СТОП",), daemon=True).start()
        return {"ok": True, "message": "Soft landing started"}

    def start_mission(self, zones: List[Dict[str, Any]], altitude_m: float = 1.35,
                      hover_s: float = 2.0, gimbal_deg: float = -80.0) -> Dict[str, Any]:
        if self.mission_active:
            return {"ok": False, "error": "Миссия уже выполняется"}
        if not zones:
            return {"ok": False, "error": "Выберите хотя бы одну зону"}
        clean = []
        for z in zones:
            fwd = float(z["fwd"]) if "fwd" in z else float(z.get("y", 0.0))
            right = float(z["right"]) if "right" in z else float(z.get("x", 0.0))
            clean.append({"name": str(z.get("name", "Зона")), "fwd": max(-0.6, min(0.6, fwd)), "right": max(-0.6, min(0.6, right))})

        alt = max(0.85, min(2.0, float(altitude_m)))
        hover = max(0.8, min(5.0, float(hover_s)))
        self.set_gimbal(gimbal_deg)

        def _worker() -> None:
            self._stop_ev.clear()
            with self._lock:
                self.mission_active = True
                self.mission_stage = "takeoff"
                self.zones_done = 0
                self.zones_total = len(clean)
                self.fly_state = "IN_SKY"
                self._target_pos = [0.0, 0.0, alt, self.yaw0_deg]
            self.log(f"Взлёт на {alt:.2f} м, зон в маршруте: {len(clean)}")
            t_tk = time.monotonic() + 3.0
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
                t_reach = time.monotonic() + 4.5
                while time.monotonic() < t_reach and not self._stop_ev.is_set():
                    if math.hypot(self.fwd_m - z["fwd"], self.right_m - z["right"]) < 0.08:
                        break
                    time.sleep(0.1)
                t_hov = time.monotonic() + hover
                while time.monotonic() < t_hov and not self._stop_ev.is_set():
                    time.sleep(0.1)
                with self._lock:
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

    def render_opt_frame(self) -> Tuple[Any, List[Dict[str, Any]]]:
        """Рендерит нижнюю фиксированную камеру OPT (1280×800, -90° надир, global shutter)."""
        import cv2
        import numpy as np

        tex = self._ensure_floor_texture()
        st = self.get_status()
        fwd, right, z = st["nose_position"]
        eff_z = max(0.32, z)
        # Поле зрения нижней камеры OV9281 ~84° по горизонтали
        span_w_m = 2.0 * eff_z * math.tan(math.radians(42.0))
        span_h_m = span_w_m * (800.0 / 1280.0)
        ppm = 400.0
        cx = 600.0 + right * ppm
        cy = 600.0 - fwd * ppm
        half_w = span_w_m * ppm / 2.0
        half_h = span_h_m * ppm / 2.0

        src = np.float32([
            [cx - half_w, cy - half_h],
            [cx + half_w, cy - half_h],
            [cx + half_w, cy + half_h],
            [cx - half_w, cy + half_h],
        ])
        dst = np.float32([[0, 0], [640, 0], [640, 400], [0, 400]])
        M = cv2.getPerspectiveTransform(src, dst)
        warped = cv2.warpPerspective(tex, M, (640, 400), borderValue=(25, 25, 28))
        # Имитация монохромного global-shutter сенсора OV9281
        gray = cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY)
        opt_bgr = cv2.merge([gray, gray, (gray * 0.94).astype(np.uint8)])
        opt_bgr = cv2.resize(opt_bgr, (1280, 800), interpolation=cv2.INTER_LINEAR)

        # Синтетические боксы видимого мусора в OPT-кадре
        dets = []
        for obj in SIM_TRASH_OBJECTS:
            px = np.array([[[600.0 + obj["right"] * ppm, 600.0 - obj["fwd"] * ppm]]], dtype=np.float32)
            uv = cv2.perspectiveTransform(px, M)[0, 0] * 2.0
            u, v = float(uv[0]), float(uv[1])
            if 40 <= u <= 1240 and 40 <= v <= 760:
                bw = int(max(36, (obj["size"][0] / span_w_m) * 1280))
                bh = int(max(36, (obj["size"][1] / span_h_m) * 800))
                dets.append({
                    "class": obj["class"],
                    "conf": 0.89,
                    "bbox": [max(0, int(u - bw / 2)), max(0, int(v - bh / 2)), min(1279, int(u + bw / 2)), min(799, int(v + bh / 2))],
                    "camera": "opt",
                })
        return opt_bgr, dets

    def render_main_frame(self) -> Tuple[Any, List[Dict[str, Any]]]:
        """Рендерит основную камеру MAIN (1080×720, цветная OV13B10 на сервоподвесе -80°..+30°)."""
        import cv2
        import numpy as np

        tex = self._ensure_floor_texture()
        st = self.get_status()
        fwd, right, z = st["nose_position"]
        gimbal = st["gimbal_deg"]  # -80 = вниз, +10 = горизонт, +30 = вверх
        # Переводим угол Геоскан (-80..+30) в физический наклон вниз от горизонта:
        # по документации Геоскан: +10 -> 0° (горизонт), 0 -> 10° вниз, -80 -> 90° вниз!
        depression_deg = 10.0 - gimbal  # +90° (строго вниз) ... -20° (вверх)
        W, H = 540, 360
        img = np.zeros((H, W, 3), dtype=np.uint8)

        fov_v = 48.0
        # Строка горизонта на кадре
        horizon_y = int(round(H / 2.0 - (depression_deg / (fov_v / 2.0)) * (H / 2.0)))

        # Верхняя часть (потолок/сетка клетки 3x3x3 м)
        top_end = max(0, min(H, horizon_y + 18))
        if top_end > 0:
            img[:top_end] = (34, 24, 18)
            # Рисуем ромбовидную защитную сетку клетки впереди!
            dist_to_wall = max(0.25, 1.50 - fwd)
            grid_step = max(14, min(70, int(28.0 / dist_to_wall)))
            net_col = (70, 95, 125) if dist_to_wall > 0.75 else (70, 85, 225)
            for k in range(-H, W + H, grid_step):
                cv2.line(img, (k, 0), (k + top_end, top_end), net_col, 1, cv2.LINE_AA)
                cv2.line(img, (k, top_end), (k + top_end, 0), net_col, 1, cv2.LINE_AA)
            cv2.putText(img, f"CAGE NET AHEAD: {dist_to_wall:.2f} m", (16, max(24, min(top_end - 12, 46))),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (140, 210, 255), 1, cv2.LINE_AA)

        # Проекция пола клетки в нижнюю часть кадра
        dets = []
        floor_y0 = max(0, horizon_y + 4)
        if floor_y0 < H - 15 and depression_deg > -15.0:
            eff_z = max(0.28, z)
            dep_rad = math.radians(max(12.0, min(89.0, depression_deg)))
            half_v = math.radians(fov_v / 2.0)
            half_h = math.radians(35.0)
            near_ang = min(math.radians(89.2), dep_rad + half_v)
            far_ang = max(math.radians(8.0), dep_rad - half_v)
            d_near = eff_z / math.tan(near_ang)
            d_far = min(3.2, eff_z / math.tan(far_ang))
            w_near = max(0.25, math.hypot(eff_z, d_near) * math.tan(half_h))
            w_far = max(0.35, math.hypot(eff_z, d_far) * math.tan(half_h))

            ppm = 400.0
            def m2px_f(f_m: float, r_m: float) -> List[float]:
                return [600.0 + r_m * ppm, 600.0 - f_m * ppm]

            src = np.float32([
                m2px_f(fwd + d_far, right - w_far),
                m2px_f(fwd + d_far, right + w_far),
                m2px_f(fwd + d_near, right + w_near),
                m2px_f(fwd + d_near, right - w_near),
            ])
            dst = np.float32([[0, floor_y0], [W, floor_y0], [W, H], [0, H]])
            M = cv2.getPerspectiveTransform(src, dst)
            warped_floor = cv2.warpPerspective(tex, M, (W, H), borderValue=(26, 24, 24))
            img[floor_y0:] = warped_floor[floor_y0:]

            for obj in SIM_TRASH_OBJECTS:
                pt = np.array([[m2px_f(obj["fwd"], obj["right"])]], dtype=np.float32)
                uv = cv2.perspectiveTransform(pt, M)[0, 0] * 2.0
                u, v = float(uv[0]), float(uv[1])
                if 30 <= u <= 1050 and floor_y0 * 2 + 10 <= v <= 700:
                    slant = max(0.4, math.hypot(eff_z, obj["fwd"] - fwd, obj["right"] - right))
                    bw = int(max(38, min(220, (obj["size"][0] / slant) * 520)))
                    bh = int(max(34, min(200, (obj["size"][1] / slant) * 520)))
                    dets.append({
                        "class": obj["class"],
                        "conf": 0.93,
                        "bbox": [max(0, int(u - bw / 2)), max(0, int(v - bh / 2)), min(1079, int(u + bw / 2)), min(719, int(v + bh / 2))],
                        "camera": "main",
                    })

        out = cv2.resize(img, (1080, 720), interpolation=cv2.INTER_LINEAR)
        return out, dets
