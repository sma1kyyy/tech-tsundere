"""
Высокоточный построитель 2D/3D-карты клетки, самолокализации дрона относительно стен
и экспорта 3D-модели (OBJ / MTL / PLY / JSON / GeoJSON).
Команда «Цундере» — tech-tsundere.

Ключевые алгоритмы высокой точности:
1. Ортогональная фильтрация и робастная оценка 4 стен (1D-RANSAC + Huber-уточнение):
   отсекает косые угловые лучи и выбросы, сводя ошибку геометрии клетки к сантиметрам.
2. Компенсация крена и тангажа (R_yaw · R_pitch · R_roll) при 3D-проекции лучей нижней
   камеры OPT (−90°) на плоскость пола Z = 0: устраняет сдвиг координат мусора при наклоне дрона.
3. Стробирование резкости и горизонтальности при сшивке ортофотоплана пола (floor_mosaic.jpg):
   кадры с сильным креном/тангажом или смазом не портят текстуру карты.
4. Поиск неисследованных внутренних зон (frontier planner) по сетке покрытия 0.25×0.25 м,
   чтобы дрон гарантированно закрывал 100% площади клетки.
5. Фильтрация ложных находок за пределами обнаруженных стен клетки (ноги/стулья за сеткой)
   и целостный экспорт с контрольными суммами SHA-256 для синхронизации после обрыва Wi-Fi.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import threading
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

from ground_station.mapping.mapper import geojson as build_geojson


def _wrap_deg(deg: float) -> float:
    d = ((float(deg) + 180.0) % 360.0) - 180.0
    return 180.0 if d == -180.0 else d


def _dir_bucket_and_dev(yaw_deg: float) -> Tuple[str, float]:
    """
    Определяет ближайшую стену по курсу (0°=north/+Y, -90°=east/+X, ±180°=south/-Y, +90°=west/-X)
    и угловое отклонение от нормали к этой стене (в градусах, 0..45°).
    """
    ang = _wrap_deg(yaw_deg)
    targets = (("north", 0.0), ("east", -90.0), ("west", 90.0), ("south", 180.0))
    best_name = "north"
    best_dev = 180.0
    for name, ref in targets:
        dev = abs(_wrap_deg(ang - ref))
        if dev < best_dev:
            best_dev = dev
            best_name = name
    return best_name, best_dev


def _local_to_room(
    fwd_drone: float,
    right_drone: float,
    yaw_deg: float,
    p_fwd: float,
    p_right: float,
) -> Tuple[float, float]:
    """
    Переводит точку (p_fwd, p_right) в системе корпуса дрона при курсе yaw_deg (CCW: +90°=влево)
    в мировые координаты комнаты (X_right, Y_fwd).
    """
    rad = math.radians(float(yaw_deg))
    ux, uy = -math.sin(rad), math.cos(rad)
    rx, ry = math.cos(rad), math.sin(rad)
    wx = float(right_drone) + float(p_fwd) * ux + float(p_right) * rx
    wy = float(fwd_drone) + float(p_fwd) * uy + float(p_right) * ry
    return round(wx, 3), round(wy, 3)


def project_opt_pixel_to_floor(
    u: float,
    v: float,
    img_w: int,
    img_h: int,
    *,
    fwd_m: float,
    right_m: float,
    z_m: float,
    yaw_deg: float,
    roll_deg: float = 0.0,
    pitch_deg: float = 0.0,
    fov_h_deg: float = 84.0,
) -> Optional[Tuple[float, float]]:
    """
    Точное пересечение луча пикселя (u, v) нижней камеры OPT (−90° надир) с плоскостью пола Z = 0
    с полной 3D-компенсацией крена (roll_deg), тангажа (pitch_deg) и курса (yaw_deg).

    Конвенция осей корпуса (body):
      +xb = вперёд по носу (fwd)
      +yb = вправо по борту (right)
      +zb = вверх (up)
    Для камеры OPT (-90° вниз):
      +u от центра -> +yb (вправо)
      -v от центра -> +xb (вперёд)
      оптическая ось -> -zb (вниз).
    """
    if z_m <= 0.10 or img_w <= 0 or img_h <= 0:
        return None
    fx = (float(img_w) * 0.5) / math.tan(math.radians(float(fov_h_deg) * 0.5))
    fy = fx

    # Луч в системе камеры/корпуса до компенсации крена и тангажа
    rx_b = (float(img_h) * 0.5 - float(v)) / fy   # +fwd
    ry_b = (float(u) - float(img_w) * 0.5) / fx   # +right
    rz_b = -1.0                                    # вниз

    # Компенсация тангажа (pitch > 0 = нос вверх -> вращение вокруг +yb: xb' = xb*c + zb*s, zb' = -xb*s + zb*c)
    pr = math.radians(float(pitch_deg))
    cp, sp = math.cos(pr), math.sin(pr)
    x1 = rx_b * cp + rz_b * sp
    y1 = ry_b
    z1 = -rx_b * sp + rz_b * cp

    # Компенсация крена (roll > 0 = правый борт вниз -> вращение вокруг +xb: yb' = yb*c - zb*s, zb' = yb*s + zb*c)
    rr = math.radians(float(roll_deg))
    cr, sr = math.cos(rr), math.sin(rr)
    x2 = x1
    y2 = y1 * cr - z1 * sr
    z2 = y1 * sr + z1 * cr

    # Луч обязан идти вниз к полу
    if z2 >= -0.15:
        return None
    t = -float(z_m) / z2
    if t <= 0.0 or t > 12.0:
        return None

    p_fwd = x2 * t
    p_right = y2 * t
    return _local_to_room(fwd_m, right_m, yaw_deg, p_fwd, p_right)


def _ransac_1d_wall(samples: Sequence[Tuple[float, float]], inlier_tol: float = 0.14) -> Optional[float]:
    """
    Робастная оценка координаты плоскости стены по списку (coord_m, weight):
    1) Выбирает гипотезу с максимальной взвешенной суммой инлайнеров в окне ±inlier_tol;
    2) Уточняет взвешенной медианой / Huber-средним по инлайнерам.
    """
    if not samples:
        return None
    if len(samples) == 1:
        return round(float(samples[0][0]), 3)

    best_score = -1.0
    best_inliers: List[Tuple[float, float]] = []
    for cand_x, _cw in samples:
        inliers = [(x, w) for x, w in samples if abs(x - cand_x) <= inlier_tol]
        score = sum(w for _, w in inliers)
        if score > best_score:
            best_score = score
            best_inliers = inliers

    if not best_inliers:
        best_inliers = list(samples)

    # Взвешенная медиана, затем 2 итерации Huber-уточнения
    w_sum = sum(w for _, w in best_inliers)
    est = sum(x * w for x, w in best_inliers) / max(1e-9, w_sum)
    delta = 0.06
    for _ in range(2):
        num = 0.0
        den = 0.0
        for x, w in best_inliers:
            err = abs(x - est)
            hw = w if err <= delta else w * (delta / max(1e-6, err))
            num += x * hw
            den += hw
        if den > 1e-9:
            est = num / den
    return round(float(est), 3)


class Cage3DMapper:
    """
    Инкрементальная высокоточная 2D/3D-карта клетки для автономного полёта по зрению.
    Работает как на наземной станции, так и напрямую на борту дрона (без Wi-Fi).

    Система координат комнаты:
      X = вправо (+right от начального курса)
      Y = вперёд (+fwd от начального курса)
      Z = вверх (высота над полом)
    """

    def __init__(
        self,
        *,
        canvas_half_m: float = 2.4,
        ppm: float = 280.0,
        opt_fov_h_deg: float = 84.0,
        default_ceiling_m: float = 2.8,
        enable_floor_canvas: bool = True,
    ) -> None:
        self._lock = threading.Lock()
        self.canvas_half_m = float(canvas_half_m)
        self.ppm = float(ppm)
        self.opt_fov_h_deg = float(opt_fov_h_deg)
        self.default_ceiling_m = float(default_ceiling_m)
        self._enable_floor_canvas = bool(enable_floor_canvas)

        self._size_px = int(round(2.0 * self.canvas_half_m * self.ppm))
        if self._enable_floor_canvas:
            self._floor_acc = np.zeros((self._size_px, self._size_px, 3), dtype=np.float32)
            self._floor_w = np.zeros((self._size_px, self._size_px, 1), dtype=np.float32)
        else:
            self._floor_acc = None
            self._floor_w = None
        self._opt_frames_blended = 0
        self._opt_frames_skipped_tilt = 0

        # Точки стен + взвешенные ортогональные наблюдения (coord, weight) для 1D-RANSAC
        self.wall_points: List[Dict[str, Any]] = []
        self._wall_bins: Dict[str, List[Tuple[float, float]]] = {
            "north": [],  # Y_max
            "south": [],  # Y_min
            "east": [],   # X_max
            "west": [],   # X_min
        }
        self._wall_snapshots: Dict[str, Tuple[float, np.ndarray]] = {}  # wall -> (score, bgr)

        # Покрытие пола нижней камерой OPT (сетка ячеек 0.25 × 0.25 м)
        self._visited_cells: set[Tuple[int, int]] = set()
        self._max_seen_z = 0.0
        self._measured_ceiling_z: Optional[float] = None

        # Полная 3D-траектория и последнее положение дрона
        self.trajectory: List[Dict[str, Any]] = []
        self.last_pose: Tuple[float, float, float, float] = (0.0, 0.0, 0.03, 0.0)
        self.last_attitude: Tuple[float, float] = (0.0, 0.0)  # (roll_deg, pitch_deg)

        # Зафиксированные объекты мусора (Spatial NMS)
        self.trash_items: List[Dict[str, Any]] = []
        self._trash_crops: Dict[int, np.ndarray] = {}

    def record_pose(
        self,
        fwd_m: float,
        right_m: float,
        z_m: float,
        yaw_deg: float,
        stage: str = "",
        roll_deg: float = 0.0,
        pitch_deg: float = 0.0,
    ) -> None:
        with self._lock:
            x = round(float(right_m), 3)
            y = round(float(fwd_m), 3)
            z = round(float(z_m), 3)
            yaw = round(float(yaw_deg), 1)
            self.last_pose = (x, y, z, yaw)
            self.last_attitude = (round(float(roll_deg), 2), round(float(pitch_deg), 2))
            self._max_seen_z = max(self._max_seen_z, z)

            if (
                not self.trajectory
                or math.dist((x, y, z), (self.trajectory[-1]["x"], self.trajectory[-1]["y"], self.trajectory[-1]["z"])) >= 0.035
                or abs(_wrap_deg(yaw - self.trajectory[-1]["yaw"])) >= 7.0
            ):
                self.trajectory.append({
                    "x": x,
                    "y": y,
                    "z": z,
                    "yaw": yaw,
                    "roll": round(float(roll_deg), 2),
                    "pitch": round(float(pitch_deg), 2),
                    "stage": stage,
                    "t": round(time.time(), 2),
                })

            # Помечаем ячейки пола 0.25x0.25 м в зоне надёжного обзора OPT (-90°)
            if z >= 0.35 and abs(roll_deg) <= 10.0 and abs(pitch_deg) <= 10.0:
                half_w = z * math.tan(math.radians(self.opt_fov_h_deg * 0.5)) * 0.80
                half_h = half_w * (800.0 / 1280.0)
                step = 0.25
                ix0 = int(math.floor((x - half_w) / step))
                ix1 = int(math.floor((x + half_w) / step))
                iy0 = int(math.floor((y - half_h) / step))
                iy1 = int(math.floor((y + half_h) / step))
                for ix in range(ix0, ix1 + 1):
                    for iy in range(iy0, iy1 + 1):
                        if abs(ix) <= 12 and abs(iy) <= 12:
                            self._visited_cells.add((ix, iy))

    def record_ceiling_estimate(self, ceiling_z_m: float) -> None:
        if 1.8 <= float(ceiling_z_m) <= 5.0:
            with self._lock:
                self._measured_ceiling_z = round(float(ceiling_z_m), 3)

    def add_wall_observation(
        self,
        fwd_m: float,
        right_m: float,
        z_m: float,
        yaw_deg: float,
        scan: Dict[str, Any],
        main_bgr: Optional[np.ndarray] = None,
    ) -> None:
        """
        Добавляет визуальное наблюдение сетки/стены от передней камеры MAIN.
        В бины плоскостей стен (1D-RANSAC) принимаются только почти ортогональные
        наблюдения (отклонение <= 20° от нормали стены) с косинусной поправкой,
        чтобы косые лучи во время поворота не раздували габариты клетки.
        """
        # Используем мгновенное безлаговое измерение raw_visual_wall_dist_m (если доступно),
        # чтобы EMA-фильтр не вносил запаздывание +v*dt при движении дрона вперёд!
        dist = scan.get("raw_visual_wall_dist_m")
        if dist is None:
            dist = scan.get("visual_wall_dist_m")
        if dist is None or not math.isfinite(float(dist)) or float(dist) < 0.25 or float(dist) > 3.6:
            return
        conf = float(scan.get("net_confidence") or 0.0)
        if not scan.get("net_detected") and scan.get("border_dist_m") is None:
            return

        dist_f = float(dist)
        wall_name, dev_deg = _dir_bucket_and_dev(yaw_deg)
        profile = scan.get("wall_profile_local_m") or [[dist_f, 0.0]]

        with self._lock:
            # В облако точек добавляем весь локальный профиль стены
            for pt in profile:
                if len(pt) < 2:
                    continue
                wx, wy = _local_to_room(fwd_m, right_m, yaw_deg, float(pt[0]), float(pt[1]))
                if abs(wx) > 3.4 or abs(wy) > 3.4:
                    continue
                self.wall_points.append({
                    "x": wx,
                    "y": wy,
                    "z": round(float(z_m), 3),
                    "wall": wall_name,
                    "conf": round(max(0.2, conf), 3),
                })
                if len(self.wall_points) > 1800:
                    self.wall_points = self.wall_points[-1400:]

            # Ортогональный гейт + оптимальное обратно-квадратичное взвешивание (MLE: sigma_d ~ d^2 -> w ~ 1/d^2):
            # дальние замеры (>1.85 м) имеют грубую дискретизацию шага сетки, ближние (0.55..1.45 м) точны до ~1 см.
            if dev_deg <= 18.0 and 0.38 <= dist_f <= 1.85:
                cx_w, cy_w = _local_to_room(fwd_m, right_m, yaw_deg, dist_f, 0.0)
                if abs(cx_w) <= 3.2 and abs(cy_w) <= 3.2:
                    ang_w = math.cos(math.radians(dev_deg * 2.5))
                    dist_w = min(4.0, 1.0 / max(0.30, dist_f * dist_f))
                    weight = max(0.10, (0.35 + conf) * max(0.25, ang_w) * dist_w)
                    coord = cy_w if wall_name in ("north", "south") else cx_w
                    self._wall_bins[wall_name].append((coord, round(weight, 3)))

            # Сохраняем лучший фронтальный панорамный снимок стены (при малом отклонении от нормали)
            if main_bgr is not None and main_bgr.size > 0 and dev_deg <= 22.0:
                ang_pen = dev_deg / 25.0
                dist_score = 1.0 - min(1.0, abs(dist_f - 1.10) / 1.3)
                score = dist_score + conf * 0.6 - ang_pen * 0.5
                prev = self._wall_snapshots.get(wall_name)
                if prev is None or score > prev[0]:
                    self._wall_snapshots[wall_name] = (
                        score,
                        cv2.resize(main_bgr, (640, 426), interpolation=cv2.INTER_AREA),
                    )

    def add_opt_frame(
        self,
        opt_bgr: np.ndarray,
        fwd_m: float,
        right_m: float,
        z_m: float,
        yaw_deg: float,
        *,
        roll_deg: float = 0.0,
        pitch_deg: float = 0.0,
        max_tilt_deg: float = 4.5,
    ) -> bool:
        """
        Проецирует кадр нижней камеры OPT (−90°) на живой ортофотоплан пола.
        Пропускает кадры с чрезмерным креном/тангажом (> max_tilt_deg), чтобы избежать смаза и двоения.
        """
        if not self._enable_floor_canvas or self._floor_acc is None or self._floor_w is None:
            return False
        if opt_bgr is None or opt_bgr.size == 0 or z_m < 0.35:
            return False
        if abs(roll_deg) > max_tilt_deg or abs(pitch_deg) > max_tilt_deg:
            with self._lock:
                self._opt_frames_skipped_tilt += 1
            return False

        h, w = opt_bgr.shape[:2]
        # Лёгкая компенсация сдвига центра кадра при малом крене/тангаже (до 4.5°)
        center_ground = project_opt_pixel_to_floor(
            w * 0.5,
            h * 0.5,
            w,
            h,
            fwd_m=fwd_m,
            right_m=right_m,
            z_m=z_m,
            yaw_deg=yaw_deg,
            roll_deg=roll_deg,
            pitch_deg=pitch_deg,
            fov_h_deg=self.opt_fov_h_deg,
        )
        if center_ground is None:
            return False
        gx, gy = center_ground

        span_w_m = 2.0 * float(z_m) * math.tan(math.radians(self.opt_fov_h_deg * 0.5))
        span_h_m = span_w_m * (float(h) / max(1.0, float(w)))

        out_w = max(24, min(self._size_px, int(round(span_w_m * self.ppm))))
        out_h = max(24, min(self._size_px, int(round(span_h_m * self.ppm))))
        patch = cv2.resize(opt_bgr, (out_w, out_h), interpolation=cv2.INTER_LINEAR)

        if abs(yaw_deg) >= 1.0:
            diag = int(math.ceil(math.hypot(out_w, out_h)))
            pad = np.zeros((diag, diag, 3), dtype=np.uint8)
            ox, oy = (diag - out_w) // 2, (diag - out_h) // 2
            pad[oy : oy + out_h, ox : ox + out_w] = patch
            m_mask = np.zeros((diag, diag), dtype=np.uint8)
            m_mask[oy : oy + out_h, ox : ox + out_w] = 255
            M = cv2.getRotationMatrix2D((diag / 2.0, diag / 2.0), float(yaw_deg), 1.0)
            rot_patch = cv2.warpAffine(pad, M, (diag, diag), flags=cv2.INTER_LINEAR)
            rot_mask = cv2.warpAffine(m_mask, M, (diag, diag), flags=cv2.INTER_NEAREST)
        else:
            rot_patch = patch
            rot_mask = np.full((out_h, out_w), 255, dtype=np.uint8)

        rh, rw = rot_patch.shape[:2]
        dist_tf = cv2.distanceTransform((rot_mask > 127).astype(np.uint8), cv2.DIST_L2, 3)
        # Более высокий вес у горизонтальных кадров (tilt ~ 0°)
        level_bonus = max(0.35, 1.0 - (abs(roll_deg) + abs(pitch_deg)) / (2.0 * max_tilt_deg + 1.0))
        feather = (np.clip(dist_tf / 28.0, 0.0, 1.0) * level_bonus)[..., None]

        cx = int(round((gx + self.canvas_half_m) * self.ppm))
        cy = int(round((self.canvas_half_m - gy) * self.ppm))
        x0 = cx - rw // 2
        y0 = cy - rh // 2

        sx0, sy0 = max(0, -x0), max(0, -y0)
        dx0, dy0 = max(0, x0), max(0, y0)
        w_cp = min(rw - sx0, self._size_px - dx0)
        h_cp = min(rh - sy0, self._size_px - dy0)
        if w_cp <= 0 or h_cp <= 0:
            return False

        with self._lock:
            self._floor_acc[dy0 : dy0 + h_cp, dx0 : dx0 + w_cp] += (
                rot_patch[sy0 : sy0 + h_cp, sx0 : sx0 + w_cp].astype(np.float32)
                * feather[sy0 : sy0 + h_cp, sx0 : sx0 + w_cp]
            )
            self._floor_w[dy0 : dy0 + h_cp, dx0 : dx0 + w_cp] += feather[sy0 : sy0 + h_cp, sx0 : sx0 + w_cp]
            self._opt_frames_blended += 1
        return True

    def add_trash_observation(
        self,
        *,
        cls_name: str,
        x_m: float,
        y_m: float,
        conf: float,
        crop_bgr: Optional[np.ndarray] = None,
        source: str = "opt",
        merge_radius_m: float = 0.28,
    ) -> Dict[str, Any]:
        """Добавляет находку мусора на карту с Spatial NMS и весом по уверенности."""
        with self._lock:
            for item in self.trash_items:
                if math.hypot(item["x_m"] - x_m, item["y_m"] - y_m) <= merge_radius_m:
                    w_old = float(item.get("_wsum", float(item.get("observations", 1))))
                    w_new = max(0.2, float(conf))
                    item["x_m"] = round((item["x_m"] * w_old + x_m * w_new) / (w_old + w_new), 3)
                    item["y_m"] = round((item["y_m"] * w_old + y_m * w_new) / (w_old + w_new), 3)
                    item["_wsum"] = w_old + w_new
                    item["observations"] = int(item.get("observations", 1)) + 1
                    if conf > float(item.get("confidence", 0.0)):
                        item["confidence"] = round(float(conf), 3)
                        item["class_name"] = cls_name
                        if crop_bgr is not None and crop_bgr.size > 0:
                            self._trash_crops[int(item["id"])] = crop_bgr.copy()
                    out = {k: v for k, v in item.items() if not k.startswith("_")}
                    return out

            new_id = len(self.trash_items) + 1
            entry = {
                "id": new_id,
                "class_name": str(cls_name),
                "x_m": round(float(x_m), 3),
                "y_m": round(float(y_m), 3),
                "confidence": round(float(conf), 3),
                "observations": 1,
                "source": source,
                "crop_icon": f"crops/item_{new_id:03d}.jpg",
                "_wsum": max(0.2, float(conf)),
            }
            self.trash_items.append(entry)
            if crop_bgr is not None and crop_bgr.size > 0:
                self._trash_crops[new_id] = crop_bgr.copy()
            return {k: v for k, v in entry.items() if not k.startswith("_")}

    def get_filtered_trash_items(
        self,
        *,
        cage_bounds: Optional[Dict[str, float]] = None,
        margin_m: float = 0.06,
        filter_outside_cage: bool = True,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """
        Разделяет находки на (внутри_клетки, снаружи_сетки) относительно обнаруженных стен.
        Отсекает ложные детекции (обувь, стулья, запасные дроны за пределами защитной сетки!).
        """
        b = cage_bounds or self.get_cage_estimate()["cage_bounds_m"]
        all_four = self.get_cage_estimate()["walls_discovered_count"] >= 4
        with self._lock:
            raw = [{k: v for k, v in it.items() if not k.startswith("_")} for it in self.trash_items]

        inside: List[Dict[str, Any]] = []
        outside: List[Dict[str, Any]] = []
        for it in raw:
            xm, ym = float(it["x_m"]), float(it["y_m"])
            in_box = (
                (b["x_min"] + margin_m) <= xm <= (b["x_max"] - margin_m)
                and (b["y_min"] + margin_m) <= ym <= (b["y_max"] - margin_m)
            )
            it["inside_cage"] = in_box
            if filter_outside_cage and all_four and not in_box:
                outside.append(it)
            else:
                inside.append(it)
        return inside, outside

    def find_next_unexplored_target(self, min_wall_clearance_m: float = 0.55) -> Optional[Tuple[float, float]]:
        """
        Ищет ближайший неисследованный кластер пола (frontier) внутри обнаруженной клетки,
        на безопасном удалении >= min_wall_clearance_m от стен.
        Возвращает (target_fwd_m, target_right_m) или None, если всё покрыто.
        """
        est = self.get_cage_estimate()
        b = est["cage_bounds_m"]
        dx, dy, _dz, _yaw = self.last_pose
        with self._lock:
            visited = set(self._visited_cells)

        step = 0.25
        ix0 = int(math.ceil((b["x_min"] + min_wall_clearance_m) / step))
        ix1 = int(math.floor((b["x_max"] - min_wall_clearance_m) / step))
        iy0 = int(math.ceil((b["y_min"] + min_wall_clearance_m) / step))
        iy1 = int(math.floor((b["y_max"] - min_wall_clearance_m) / step))

        best: Optional[Tuple[float, float, float]] = None
        for ix in range(ix0, ix1 + 1):
            for iy in range(iy0, iy1 + 1):
                if (ix, iy) in visited:
                    continue
                cx = (ix + 0.5) * step
                cy = (iy + 0.5) * step
                d = math.hypot(cx - dx, cy - dy)
                if best is None or d < best[0]:
                    best = (d, cy, cx)  # (dist, fwd_m, right_m)
        return (round(best[1], 3), round(best[2], 3)) if best else None

    def get_cage_estimate(self) -> Dict[str, Any]:
        """Оценивает геометрию клетки (1D-RANSAC + Huber) и положение дрона относительно неё."""
        with self._lock:
            bins = {k: list(v) for k, v in self._wall_bins.items()}
            dx, dy, dz, yaw = self.last_pose
            visited = set(self._visited_cells)
            n_walls_pts = len(self.wall_points)
            max_z = self._measured_ceiling_z or max(self.default_ceiling_m, self._max_seen_z + 0.65)
            n_traj = len(self.trajectory)
            opt_n = self._opt_frames_blended
            opt_skip = self._opt_frames_skipped_tilt
            raw_trash = [{k: v for k, v in it.items() if not k.startswith("_")} for it in self.trash_items]

        discovered: Dict[str, bool] = {k: len(vals) >= 2 for k, vals in bins.items()}

        y_max = _ransac_1d_wall(bins["north"]) if bins["north"] else round(max(1.35, dy + 0.90), 3)
        y_min = _ransac_1d_wall(bins["south"]) if bins["south"] else round(min(-1.35, dy - 0.90), 3)
        x_max = _ransac_1d_wall(bins["east"]) if bins["east"] else round(max(1.35, dx + 0.90), 3)
        x_min = _ransac_1d_wall(bins["west"]) if bins["west"] else round(min(-1.35, dx - 0.90), 3)

        if x_max - x_min < 1.2:
            mid = 0.5 * (x_max + x_min)
            x_min, x_max = round(mid - 0.75, 3), round(mid + 0.75, 3)
        if y_max - y_min < 1.2:
            mid = 0.5 * (y_max + y_min)
            y_min, y_max = round(mid - 0.75, 3), round(mid + 0.75, 3)

        width_x = round(x_max - x_min, 3)
        length_y = round(y_max - y_min, 3)
        height_z = round(min(4.0, max(2.4, max_z)), 3)
        cx = round(0.5 * (x_min + x_max), 3)
        cy = round(0.5 * (y_min + y_max), 3)

        # Точный расчёт покрытия строго по ячейкам внутри [x_min..x_max, y_min..y_max]
        step = 0.25
        ix0, ix1 = int(math.floor(x_min / step)), int(math.floor(x_max / step))
        iy0, iy1 = int(math.floor(y_min / step)), int(math.floor(y_max / step))
        total_cells = 0
        hit_cells = 0
        for ix in range(ix0, ix1 + 1):
            for iy in range(iy0, iy1 + 1):
                total_cells += 1
                if (ix, iy) in visited:
                    hit_cells += 1
        coverage_pct = round(min(100.0, (hit_cells / float(max(1, total_cells))) * 100.0), 1)

        all_four = sum(1 for v in discovered.values() if v) >= 4
        inside_cnt = 0
        outside_cnt = 0
        for it in raw_trash:
            in_b = (x_min + 0.06) <= it["x_m"] <= (x_max - 0.06) and (y_min + 0.06) <= it["y_m"] <= (y_max - 0.06)
            if all_four and not in_b:
                outside_cnt += 1
            else:
                inside_cnt += 1

        return {
            "cage_bounds_m": {
                "x_min": x_min,
                "x_max": x_max,
                "y_min": y_min,
                "y_max": y_max,
                "z_min": 0.0,
                "z_max": height_z,
            },
            "cage_size_m": [width_x, length_y, height_z],
            "cage_center_m": [cx, cy],
            "drone_world_m": [dx, dy, dz],
            "drone_in_cage_m": [round(dx - cx, 3), round(dy - cy, 3), dz],
            "drone_yaw_deg": yaw,
            "wall_clearances_m": {
                "north": round(y_max - dy, 3),
                "south": round(dy - y_min, 3),
                "east": round(x_max - dx, 3),
                "west": round(dx - x_min, 3),
            },
            "walls_discovered": discovered,
            "walls_discovered_count": sum(1 for v in discovered.values() if v),
            "wall_points_count": n_walls_pts,
            "opt_frames_blended": opt_n,
            "opt_frames_skipped_tilt": opt_skip,
            "trajectory_points": n_traj,
            "trash_count": inside_cnt,
            "outside_cage_filtered_count": outside_cnt,
            "coverage_pct": coverage_pct,
        }

    def render_floor_mosaic(self) -> np.ndarray:
        est = self.get_cage_estimate()
        b = est["cage_bounds_m"]
        if not self._enable_floor_canvas or self._floor_acc is None or self._floor_w is None:
            return np.full((360, 360, 3), 42, dtype=np.uint8)
        with self._lock:
            img = np.where(self._floor_w > 1e-4, self._floor_acc / np.maximum(self._floor_w, 1e-4), 38.0)
            img = np.clip(img, 0, 255).astype(np.uint8)

        def _wx(x_m: float) -> int:
            return max(0, min(self._size_px, int(round((x_m + self.canvas_half_m) * self.ppm))))

        def _wy(y_m: float) -> int:
            return max(0, min(self._size_px, int(round((self.canvas_half_m - y_m) * self.ppm))))

        x0, x1 = _wx(b["x_min"]), _wx(b["x_max"])
        y0, y1 = _wy(b["y_max"]), _wy(b["y_min"])
        if x1 - x0 >= 64 and y1 - y0 >= 64:
            return img[y0:y1, x0:x1].copy()
        return img

    def get_scene3d_payload(self, run_id: str = "EXPLORE_LIVE") -> Dict[str, Any]:
        est = self.get_cage_estimate()
        inside, outside = self.get_filtered_trash_items(cage_bounds=est["cage_bounds_m"])
        with self._lock:
            wall_pts = list(self.wall_points[-450:])
            traj = list(self.trajectory[-400:])
            walls_saved = sorted(self._wall_snapshots.keys())
        return {
            "ok": True,
            "run_id": run_id,
            "generated_at": time.time(),
            **est,
            "wall_points": wall_pts,
            "trajectory": traj,
            "trash_items": inside,
            "outside_cage_items": outside,
            "wall_textures": walls_saved,
        }

    def export_run(
        self,
        out_dir: Path,
        run_id: Optional[str] = None,
        extra_meta: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Сохраняет полный комплект 2D+3D результатов + manifest_sha256.json для гарантированной
        проверки целостности при синхронизации с дрона после плохой/отсутствующей связи.
        """
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        crops_dir = out_dir / "crops"
        crops_dir.mkdir(parents=True, exist_ok=True)
        rid = run_id or out_dir.name

        est = self.get_cage_estimate()
        b = est["cage_bounds_m"]
        inside, outside = self.get_filtered_trash_items(cage_bounds=b)

        floor_img = self.render_floor_mosaic()
        floor_path = out_dir / "floor_mosaic.jpg"
        cv2.imwrite(str(floor_path), floor_img, [cv2.IMWRITE_JPEG_QUALITY, 92])

        with self._lock:
            wall_snaps = {k: v[1].copy() for k, v in self._wall_snapshots.items()}
            wall_pts = list(self.wall_points)
            traj = list(self.trajectory)
            crops = {k: v.copy() for k, v in self._trash_crops.items()}

        saved_walls: Dict[str, str] = {}
        for wname, bgr in wall_snaps.items():
            fname = f"wall_{wname}.jpg"
            cv2.imwrite(str(out_dir / fname), bgr, [cv2.IMWRITE_JPEG_QUALITY, 88])
            saved_walls[wname] = fname

        for item in inside:
            iid = int(item["id"])
            cimg = crops.get(iid)
            if cimg is not None and cimg.size > 0:
                cv2.imwrite(str(crops_dir / f"item_{iid:03d}.jpg"), cimg, [cv2.IMWRITE_JPEG_QUALITY, 90])

        self._render_room_map(out_dir / "room_map.jpg", b, traj, wall_pts, inside)
        self._write_obj_and_mtl(out_dir, b, saved_walls, traj, inside)
        self._write_ply(out_dir / "cage_3d.ply", b, floor_img, wall_pts, traj, inside)

        scene_payload = self.get_scene3d_payload(run_id=rid)
        scene_payload["files"] = {
            "obj": "cage_3d.obj",
            "mtl": "cage_3d.mtl",
            "ply": "cage_3d.ply",
            "floor_mosaic": "floor_mosaic.jpg",
            "room_map": "room_map.jpg",
            "detections": "detections.json",
            "walls": saved_walls,
        }
        if extra_meta:
            scene_payload["meta"] = dict(extra_meta)
        (out_dir / "cage_3d.json").write_text(json.dumps(scene_payload, ensure_ascii=False, indent=2), encoding="utf-8")

        class _DetProxy:
            def __init__(self, d: Dict[str, Any]) -> None:
                self.id = d["id"]
                self.class_name = d["class_name"]
                self.x_m = d["x_m"]
                self.y_m = d["y_m"]
                self.confidence = d["confidence"]
                self.observations = d.get("observations", 1)
                self.crop_icon = d.get("crop_icon", "")

        gj = build_geojson([_DetProxy(it) for it in inside])
        det_doc = {
            "project": "tech-tsundere (Команда Цундере)",
            "run": rid,
            "mode": "vision_explore_3d",
            "source": "dual_cam_vision",
            "total_objects": len(inside),
            "filtered_outside_cage": len(outside),
            "cage_estimate": est,
            "items": inside,
            "outside_cage_items": outside,
            "geojson": gj,
        }
        (out_dir / "detections.json").write_text(json.dumps(det_doc, ensure_ascii=False, indent=2), encoding="utf-8")

        (out_dir / "run.json").write_text(
            json.dumps(
                {
                    "mode": "vision_explore_3d",
                    "stage": "complete",
                    "finished": True,
                    "capture_complete": True,
                    "cage_estimate": est,
                    "meta": extra_meta or {},
                    "frames": [],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        # Контрольные суммы SHA-256 всех экспортированных артефактов (для надёжной докачки после обрыва связи)
        checksums: Dict[str, str] = {}
        for fpath in sorted(out_dir.rglob("*")):
            if fpath.is_file() and fpath.name != "manifest_sha256.json":
                rel = fpath.relative_to(out_dir).as_posix()
                checksums[rel] = hashlib.sha256(fpath.read_bytes()).hexdigest()
        (out_dir / "manifest_sha256.json").write_text(
            json.dumps({"run_id": rid, "files": checksums}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        scene_payload["sha256_files"] = len(checksums)
        return scene_payload

    def _render_room_map(
        self,
        out_path: Path,
        b: Dict[str, float],
        traj: Sequence[Dict[str, Any]],
        wall_pts: Sequence[Dict[str, Any]],
        trash: Sequence[Dict[str, Any]],
    ) -> None:
        S = 960
        canvas = np.full((S, S, 3), (26, 26, 28), dtype=np.uint8)
        cx_m = 0.5 * (b["x_min"] + b["x_max"])
        cy_m = 0.5 * (b["y_min"] + b["y_max"])
        span = max(3.4, (b["x_max"] - b["x_min"]) + 0.8, (b["y_max"] - b["y_min"]) + 0.8)
        scale = (S - 110) / span

        def pt(xm: float, ym: float) -> Tuple[int, int]:
            return (
                int(round(S / 2 + (xm - cx_m) * scale)),
                int(round(S / 2 - (ym - cy_m) * scale)),
            )

        for g in np.arange(-2.5, 2.51, 0.5):
            cv2.line(canvas, pt(g, -2.5), pt(g, 2.5), (48, 48, 52), 1)
            cv2.line(canvas, pt(-2.5, g), pt(2.5, g), (48, 48, 52), 1)

        cv2.rectangle(canvas, pt(b["x_min"], b["y_max"]), pt(b["x_max"], b["y_min"]), (60, 210, 255), 2)

        for wp in wall_pts[-600:]:
            cv2.circle(canvas, pt(wp["x"], wp["y"]), 3, (90, 175, 255), -1, cv2.LINE_AA)

        if len(traj) >= 2:
            pts = np.array([pt(t["x"], t["y"]) for t in traj], dtype=np.int32)
            cv2.polylines(canvas, [pts], False, (80, 230, 145), 2, cv2.LINE_AA)
            cv2.circle(canvas, tuple(pts[0]), 6, (255, 220, 90), -1, cv2.LINE_AA)
            cv2.circle(canvas, tuple(pts[-1]), 7, (60, 255, 160), 2, cv2.LINE_AA)

        for it in trash:
            px, py = pt(it["x_m"], it["y_m"])
            cv2.circle(canvas, (px, py), 9, (45, 115, 245), -1, cv2.LINE_AA)
            cv2.circle(canvas, (px, py), 10, (240, 245, 255), 1, cv2.LINE_AA)
            lbl = f"#{it['id']} {it['class_name']} ({it['x_m']:+.2f},{it['y_m']:+.2f})"
            cv2.putText(canvas, lbl, (px + 12, py + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.44, (238, 242, 248), 1, cv2.LINE_AA)

        title = f"VISION 3D CAGE MAP | {b['x_max']-b['x_min']:.2f}x{b['y_max']-b['y_min']:.2f}x{b['z_max']:.2f}m | trash: {len(trash)}"
        cv2.putText(canvas, title, (24, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (235, 242, 250), 1, cv2.LINE_AA)
        cv2.imwrite(str(out_path), canvas, [cv2.IMWRITE_JPEG_QUALITY, 92])

    def _write_obj_and_mtl(
        self,
        out_dir: Path,
        b: Dict[str, float],
        saved_walls: Dict[str, str],
        traj: Sequence[Dict[str, Any]],
        trash: Sequence[Dict[str, Any]],
    ) -> None:
        mtl_lines = [
            "# Tech Tsundere 3D Cage Materials",
            "newmtl mat_floor",
            "Ka 0.8 0.8 0.8",
            "Kd 1.0 1.0 1.0",
            "Ks 0.05 0.05 0.05",
            "map_Kd floor_mosaic.jpg",
            "",
            "newmtl mat_wall_default",
            "Ka 0.25 0.35 0.45",
            "Kd 0.30 0.55 0.72",
            "d 0.28",
            "",
            "newmtl mat_frame",
            "Ka 0.15 0.15 0.17",
            "Kd 0.22 0.24 0.28",
            "",
            "newmtl mat_trash",
            "Ka 0.85 0.32 0.10",
            "Kd 0.92 0.36 0.12",
            "",
            "newmtl mat_traj",
            "Ka 0.15 0.85 0.45",
            "Kd 0.18 0.90 0.52",
            "",
        ]
        for wname, fname in saved_walls.items():
            mtl_lines += [
                f"newmtl mat_wall_{wname}",
                "Ka 0.75 0.75 0.75",
                "Kd 0.95 0.95 0.95",
                "d 0.42",
                f"map_Kd {fname}",
                "",
            ]
        (out_dir / "cage_3d.mtl").write_text("\n".join(mtl_lines), encoding="utf-8")

        verts: List[Tuple[float, float, float]] = []
        uvs: List[Tuple[float, float]] = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
        obj_lines: List[str] = [
            "# Tech Tsundere — 3D Cage & Trash Reconstruction (Y-up meters)",
            "mtllib cage_3d.mtl",
        ]

        def add_v(rx: float, ry: float, rz: float) -> int:
            verts.append((round(rx, 4), round(rz, 4), round(-ry, 4)))
            return len(verts)

        def add_quad(p0, p1, p2, p3, mat: str) -> None:
            i0, i1, i2, i3 = add_v(*p0), add_v(*p1), add_v(*p2), add_v(*p3)
            obj_lines.append(f"usemtl {mat}")
            obj_lines.append(f"f {i0}/1 {i1}/2 {i2}/3 {i3}/4")

        def add_box(cx: float, cy: float, cz: float, sx: float, sy: float, sz: float, mat: str) -> None:
            hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
            pts = [
                (cx - hx, cy - hy, cz - hz),
                (cx + hx, cy - hy, cz - hz),
                (cx + hx, cy + hy, cz - hz),
                (cx - hx, cy + hy, cz - hz),
                (cx - hx, cy - hy, cz + hz),
                (cx + hx, cy - hy, cz + hz),
                (cx + hx, cy + hy, cz + hz),
                (cx - hx, cy + hy, cz + hz),
            ]
            ids = [add_v(*p) for p in pts]
            faces = [
                (0, 3, 2, 1), (4, 5, 6, 7),
                (0, 1, 5, 4), (2, 3, 7, 6),
                (1, 2, 6, 5), (3, 0, 4, 7),
            ]
            obj_lines.append(f"usemtl {mat}")
            for a, b_, c, d in faces:
                obj_lines.append(f"f {ids[a]} {ids[b_]} {ids[c]} {ids[d]}")

        x0, x1 = b["x_min"], b["x_max"]
        y0, y1 = b["y_min"], b["y_max"]
        z1 = b["z_max"]

        obj_lines.append("g cage_floor")
        add_quad((x0, y0, 0.0), (x1, y0, 0.0), (x1, y1, 0.0), (x0, y1, 0.0), "mat_floor")

        wall_defs = [
            ("north", (x0, y1, 0.0), (x1, y1, 0.0), (x1, y1, z1), (x0, y1, z1)),
            ("east",  (x1, y1, 0.0), (x1, y0, 0.0), (x1, y0, z1), (x1, y1, z1)),
            ("south", (x1, y0, 0.0), (x0, y0, 0.0), (x0, y0, z1), (x1, y0, z1)),
            ("west",  (x0, y0, 0.0), (x0, y1, 0.0), (x0, y1, z1), (x0, y0, z1)),
        ]
        for wname, p0, p1, p2, p3 in wall_defs:
            obj_lines.append(f"g cage_wall_{wname}")
            mat = f"mat_wall_{wname}" if wname in saved_walls else "mat_wall_default"
            add_quad(p0, p1, p2, p3, mat)

        obj_lines.append("g cage_frame")
        for px, py in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            add_box(px, py, z1 * 0.5, 0.04, 0.04, z1, "mat_frame")

        obj_lines.append("g trash_markers")
        for it in trash:
            add_box(float(it["x_m"]), float(it["y_m"]), 0.06, 0.14, 0.14, 0.12, "mat_trash")

        obj_lines.append("g flight_trajectory")
        for i in range(len(traj) - 1):
            a, c = traj[i], traj[i + 1]
            mx, my, mz = 0.5 * (a["x"] + c["x"]), 0.5 * (a["y"] + c["y"]), 0.5 * (a["z"] + c["z"])
            seg = max(0.04, math.dist((a["x"], a["y"], a["z"]), (c["x"], c["y"], c["z"])))
            add_box(mx, my, mz, min(0.05, seg), min(0.05, seg), 0.03, "mat_traj")

        header = [obj_lines[0], obj_lines[1]]
        v_block = [f"v {vx:.4f} {vy:.4f} {vz:.4f}" for vx, vy, vz in verts]
        vt_block = [f"vt {u:.4f} {v:.4f}" for u, v in uvs]
        body = obj_lines[2:]
        (out_dir / "cage_3d.obj").write_text("\n".join(header + v_block + vt_block + body) + "\n", encoding="utf-8")

    def _write_ply(
        self,
        out_path: Path,
        b: Dict[str, float],
        floor_img: np.ndarray,
        wall_pts: Sequence[Dict[str, Any]],
        traj: Sequence[Dict[str, Any]],
        trash: Sequence[Dict[str, Any]],
    ) -> None:
        pts: List[Tuple[float, float, float, int, int, int]] = []
        fh, fw = floor_img.shape[:2]
        x0, x1 = b["x_min"], b["x_max"]
        y0, y1 = b["y_min"], b["y_max"]

        step_y = max(1, fh // 54)
        step_x = max(1, fw // 54)
        for py in range(0, fh, step_y):
            for px in range(0, fw, step_x):
                bgr = floor_img[py, px]
                rx = x0 + (px / max(1.0, float(fw - 1))) * (x1 - x0)
                ry = y1 - (py / max(1.0, float(fh - 1))) * (y1 - y0)
                pts.append((rx, 0.0, -ry, int(bgr[2]), int(bgr[1]), int(bgr[0])))

        for wp in wall_pts:
            for z_off in (-0.35, 0.0, 0.35):
                zz = max(0.05, min(b["z_max"], float(wp["z"]) + z_off))
                pts.append((float(wp["x"]), zz, -float(wp["y"]), 72, 195, 255))

        for t in traj:
            pts.append((float(t["x"]), float(t["z"]), -float(t["y"]), 55, 235, 130))

        for it in trash:
            tx, ty = float(it["x_m"]), float(it["y_m"])
            for dx in (-0.04, 0.0, 0.04):
                for dy in (-0.04, 0.0, 0.04):
                    pts.append((tx + dx, 0.06, -(ty + dy), 245, 95, 30))

        header = [
            "ply",
            "format ascii 1.0",
            f"element vertex {len(pts)}",
            "property float x",
            "property float y",
            "property float z",
            "property uchar red",
            "property uchar green",
            "property uchar blue",
            "end_header",
        ]
        lines = header + [f"{x:.4f} {y:.4f} {z:.4f} {r} {g} {bl}" for x, y, z, r, g, bl in pts]
        out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
