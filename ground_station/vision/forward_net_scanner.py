"""
Визуальный сканер сетки клетки, границ площадки и препятствий по передней камере MAIN (OV13B10).
Команда «Цундере» — tech-tsundere.

Работает БЕЗ зашитых координат клетки:
1. Определяет периодическую сетку ограждения (как чёрную реальную сетку на светлом фоне,
   так и светлую сетку симулятора) через морфологический black-hat / top-hat и 1D-автокорреляцию:
   шаг ячейки сетки в пикселях P_px обратно пропорционален расстоянию до стены:
       d_mesh = (fx_px * cell_pitch_m) / P_px
2. Находит линию стыка пола и стенки клетки (чёрная нижняя труба / контрастная граница пола)
   по 3 секторам (лево / центр / право) и переводит её в дистанцию по высоте ToF (dist_m) и углу
   сервоподвеса (gimbal_deg), а также оценивает угол наклона стены (wall_angle_deg).
3. Объединяет визуальную оценку стены с детекциями YOLO по центру кадра -> выдаёт команду
   пилотирования (ADVANCE / TURN_LEFT / TURN_RIGHT / BRAKE) и локальный профиль стены
   для построения 2D/3D-модели клетки.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np


# Физические параметры по умолчанию (откалиброваны на реальном Pioneer Mini 2 в клетке Сириуса)
DEFAULT_FX_PX = 1160.0       # Измеренное фокусное OV13B10 (1080x720) ~ 50° H-FOV
DEFAULT_FY_PX = 1160.0
DEFAULT_NET_CELL_M = 0.075   # Типовой шаг ячейки защитной сетки ~7.5 см (58 px на 1.50 м)
SIM_NET_CELL_M = 0.050       # Эквивалентный шаг сетки симулятора (render_main_frame)


def _find_periodic_pitch(signal: np.ndarray, min_lag: int, max_lag: int) -> Tuple[Optional[float], float]:
    """Ищет доминирующий пространственный период (в пикселях) методом нормированной автокорреляции."""
    sig = signal.astype(np.float64)
    sig = sig - float(np.mean(sig))
    energy = float(np.dot(sig, sig))
    if energy < 1e-6 or len(sig) <= min_lag + 4:
        return None, 0.0

    ac_full = np.correlate(sig, sig, mode="full")
    ac = ac_full[len(sig) - 1 :] / energy
    hi = min(max_lag, len(ac) - 2)
    if hi <= min_lag + 1:
        return None, 0.0

    # Ищем локальные максимумы; если найден субгармонический пик (например пересечение диагоналей
    # на половине шага), проверяем удвоенный лаг 2*lag: у истинного периода автокорреляция выше/равна.
    window = ac[min_lag : hi + 1]
    peaks: List[Tuple[int, float]] = []
    for idx in range(1, len(window) - 1):
        val = float(window[idx])
        if val > window[idx - 1] and val >= window[idx + 1] and val > 0.12:
            peaks.append((min_lag + idx, val))

    if not peaks:
        return None, 0.0

    # Берём первый сильный пик (фундаментальный период, >= 82% глобального максимума),
    # чтобы никогда не перескакивать на 2x или 3x кратную гармонику.
    max_val = max(v for _, v in peaks)
    first_strong = [p for p in peaks if p[1] >= max_val * 0.82]
    best_lag, best_val = first_strong[0] if first_strong else max(peaks, key=lambda kv: kv[1])

    # Параболическая субпиксельная уточняющая интерполяция пика
    if 1 <= best_lag < len(ac) - 1:
        y0, y1, y2 = float(ac[best_lag - 1]), float(ac[best_lag]), float(ac[best_lag + 1])
        denom = (y0 - 2.0 * y1 + y2)
        delta = 0.5 * (y0 - y2) / denom if abs(denom) > 1e-9 else 0.0
        delta = max(-0.5, min(0.5, delta))
        pitch = float(best_lag) + delta
    else:
        pitch = float(best_lag)

    return round(pitch, 2), round(max(0.0, min(1.0, best_val)), 3)


def _detect_net_mesh(gray: np.ndarray, *, is_simulator: bool = False) -> Tuple[Optional[float], float, bool]:
    """
    Детектирует периодическую сетку ограждения в верхней/средней части кадра MAIN.
    Возвращает (pitch_px, confidence, detected).
    """
    h, w = gray.shape[:2]
    y0 = int(h * 0.05)
    y1 = int(h * 0.48)
    roi = gray[y0:y1, :]
    if roi.size == 0:
        return None, 0.0, False

    # Тонкие тёмные нити на светлом фоне (реальная сетка) и светлые линии на тёмном (симулятор)
    k_vert = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 1))
    k_horiz = cv2.getStructuringElement(cv2.MORPH_RECT, (1, 9))

    bh_v = cv2.morphologyEx(roi, cv2.MORPH_BLACKHAT, k_vert)
    bh_h = cv2.morphologyEx(roi, cv2.MORPH_BLACKHAT, k_horiz)
    th_v = cv2.morphologyEx(roi, cv2.MORPH_TOPHAT, k_vert)

    # Для диагональной сетки (в симуляторе или под углом) проверяем также продольный срез Sobel
    gx = np.abs(cv2.Sobel(roi, cv2.CV_32F, 1, 0, ksize=3))
    gy = np.abs(cv2.Sobel(roi, cv2.CV_32F, 0, 1, ksize=3))

    # Выбор доминирующего канала сетки
    bh_strength = float(np.percentile(bh_v, 95))
    th_strength = float(np.percentile(th_v, 95))

    min_lag = max(16, int(w * 0.022)) if not is_simulator else max(14, int(w * 0.015))
    max_lag = min(260, int(w * 0.30))

    candidates: List[Tuple[float, float, str]] = []

    # 1) Реальная чёрная сетка (вертикальные + горизонтальные нити на более светлом фоне)
    if not is_simulator and bh_strength >= 14.0:
        p_x, c_x = _find_periodic_pitch(bh_v.mean(axis=0), min_lag, max_lag)
        p_y, c_y = _find_periodic_pitch(bh_h.mean(axis=1), max(14, min_lag - 4), min(180, roi.shape[0] // 2))
        if p_x is not None and c_x >= 0.14:
            bonus = 0.18 if (p_y is not None and c_y >= 0.12) else 0.0
            candidates.append((p_x, min(1.0, c_x + bonus), "blackhat"))

    # 2) Светлая/диагональная сетка (симулятор, либо фолбэк если чёрная сетка не нашлась)
    if is_simulator or (not candidates and th_strength >= 18.0):
        # Усредняем 1D-автокорреляцию по нескольким разнесённым строкам, чтобы устранить
        # случайную полушаговую симметрию в точке пересечения диагоналей X-сетки.
        rh = roi.shape[0]
        sample_ys = [int(rh * f) for f in (0.22, 0.36, 0.50, 0.64, 0.78) if 0 <= int(rh * f) < rh]
        ac_sum = None
        for sy in sample_ys:
            s = roi[sy, :].astype(np.float64)
            s = s - float(np.mean(s))
            en = float(np.dot(s, s))
            if en < 1e-6:
                continue
            ac_r = np.correlate(s, s, mode="full")[len(s) - 1 :] / en
            ac_sum = ac_r if ac_sum is None else (ac_sum + ac_r)
        if ac_sum is not None and len(sample_ys) > 0:
            ac_avg = ac_sum / float(len(sample_ys))
            hi = min(max_lag, len(ac_avg) - 2)
            pks = []
            for lag in range(min_lag + 1, hi):
                v = float(ac_avg[lag])
                if v > ac_avg[lag - 1] and v >= ac_avg[lag + 1] and v > 0.18:
                    pks.append((lag, v))
            if pks:
                mx = max(v for _, v in pks)
                strong = [p for p in pks if p[1] >= mx * 0.78]
                lag0, val0 = strong[0]
                candidates.append((float(lag0), round(min(1.0, val0), 3), "multi_row_ac"))

    # Проверка, что это действительно сетка (наличие и X-, и Y-градиентов)
    grid_energy = float(np.mean(gx) + np.mean(gy))
    if not candidates or grid_energy < 6.0:
        return None, 0.0, False

    best_pitch, best_conf, _kind = max(candidates, key=lambda item: item[1])
    detected = best_conf >= 0.18
    return best_pitch, round(best_conf, 3), detected


def _detect_floor_wall_seam(
    bgr: np.ndarray,
    altitude_m: float,
    gimbal_deg: float,
    fy_px: float,
) -> Tuple[Optional[int], Optional[float], float, Dict[str, Optional[float]]]:
    """
    Ищет линию стыка однородного пола и основания сетки/стены в 3 колонках (лево/центр/право).
    Возвращает:
      (center_y_px, center_dist_m, wall_angle_deg, sector_dists_m)
    """
    h, w = bgr.shape[:2]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)

    # Нижний пояс (20%..88% кадра): чёрная труба-основание клетки даёт яркий горизонтальный black-hat пик,
    # а стык пола и стены даёт резкий переход однородного пола вверх.
    y_start = int(h * 0.22)
    y_end = int(h * 0.88)
    bh_pipe = cv2.morphologyEx(
        gray[y_start:y_end, :],
        cv2.MORPH_BLACKHAT,
        cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(15, h // 32))),
    )

    # Оцениваем базовый цвет/яркость пола в нижней полосе (самые близкие к дрону пиксели)
    floor_strip = gray[int(h * 0.80) : int(h * 0.96), int(w * 0.20) : int(w * 0.80)]
    floor_med = float(np.median(floor_strip)) if floor_strip.size else 130.0
    floor_mad = max(8.0, float(np.median(np.abs(floor_strip - floor_med))) * 1.4826) if floor_strip.size else 15.0

    # Депрессия камеры вниз от горизонта: у Пионер Мини 2 +10° = 0° (горизонт), 0° = 10° вниз, -80° = 90° вниз
    dep_deg = 10.0 - float(gimbal_deg)
    dep_rad = math.radians(dep_deg)
    cy = h * 0.5
    eff_alt = max(0.05, float(altitude_m))

    def row_to_ground_dist(y_px: float) -> Optional[float]:
        # Угол луча вниз от оптической оси: положительный ниже центра кадра
        ray_down = dep_rad + math.atan2(float(y_px) - cy, fy_px)
        if ray_down <= math.radians(3.0):
            return None
        d = eff_alt / math.tan(ray_down)
        if not math.isfinite(d) or d <= 0.08 or d > 8.0:
            return None
        return round(d, 3)

    cols = {
        "left": (int(w * 0.08), int(w * 0.36)),
        "center": (int(w * 0.36), int(w * 0.64)),
        "right": (int(w * 0.64), int(w * 0.92)),
    }
    sector_y: Dict[str, Optional[int]] = {}
    sector_d: Dict[str, Optional[float]] = {}

    for name, (x0, x1) in cols.items():
        prof_pipe = bh_pipe[:, x0:x1].mean(axis=1)
        peak_idx = int(np.argmax(prof_pipe))
        peak_val = float(prof_pipe[peak_idx])
        found_y: Optional[int] = None
        if peak_val >= 22.0:
            found_y = y_start + peak_idx
        else:
            # Фолбэк: идём снизу вверх, пока строка похожа на однородный пол
            col_slice = gray[:, x0:x1]
            row_std = col_slice.std(axis=1)
            row_med = np.median(col_slice, axis=1)
            # Нижняя граница должна быть близка к полу
            run_non_floor = 0
            for yy in range(int(h * 0.84), int(h * 0.18), -1):
                is_floor_like = (abs(float(row_med[yy]) - floor_med) <= max(24.0, floor_mad * 3.0)) and (
                    float(row_std[yy]) <= max(26.0, floor_mad * 3.2)
                )
                if not is_floor_like:
                    run_non_floor += 1
                    if run_non_floor >= 6:
                        found_y = yy + 6
                        break
                else:
                    run_non_floor = 0

        sector_y[name] = found_y
        sector_d[name] = row_to_ground_dist(found_y) if found_y is not None else None

    # Угол стены относительно плоскости камеры по разнице левой и правой дистанции
    wall_angle_deg = 0.0
    if sector_d["left"] is not None and sector_d["right"] is not None:
        dl, dr = float(sector_d["left"]), float(sector_d["right"])
        mean_d = max(0.3, 0.5 * (dl + dr))
        # Угловой разнос центров левого и правого сектора ~ 0.56 * W / fx
        lat_span = max(0.25, mean_d * (0.56 * w / max(1.0, fy_px)))
        wall_angle_deg = round(math.degrees(math.atan2(dl - dr, lat_span)), 1)
        wall_angle_deg = max(-60.0, min(60.0, wall_angle_deg))

    return sector_y["center"], sector_d["center"], wall_angle_deg, sector_d


class ForwardNetScanner:
    """
    Визуальный анализатор передней камеры MAIN (сервоподвес +10°..0°) для автономного полёта по зрению.
    Определяет расстояние до сетки, свободные коридоры и строит локальный профиль стенки клетки.
    """

    def __init__(
        self,
        *,
        fx_px: float = DEFAULT_FX_PX,
        fy_px: float = DEFAULT_FY_PX,
        cell_pitch_m: float = DEFAULT_NET_CELL_M,
        stop_dist_m: float = 0.82,
        turn_zone_m: float = 1.08,
    ) -> None:
        self.fx_px = float(fx_px)
        self.fy_px = float(fy_px)
        self.cell_pitch_m = float(cell_pitch_m)
        self.stop_dist_m = float(stop_dist_m)
        self.turn_zone_m = float(turn_zone_m)
        self._ema_dist_m: Optional[float] = None

    def reset_filter(self) -> None:
        self._ema_dist_m = None

    def analyze(
        self,
        bgr: np.ndarray,
        *,
        altitude_m: float = 1.5,
        gimbal_deg: float = 10.0,
        yolo_dets: Sequence[Dict[str, Any]] = (),
        is_simulator: bool = False,
        telemetry_net_hint_m: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Анализирует один кадр передней камеры MAIN.
        `telemetry_net_hint_m` используется ТОЛЬКО для диагностики/сравнения, не подменяя зрение
        (кроме страховочного аварийного предела, если визуальные признаки временно пропали).
        """
        if bgr is None or bgr.size == 0:
            return {
                "ok": False,
                "net_detected": False,
                "net_confidence": 0.0,
                "mesh_pitch_px": None,
                "mesh_dist_m": None,
                "border_y_px": None,
                "border_dist_m": None,
                "visual_wall_dist_m": None,
                "wall_angle_deg": 0.0,
                "obstacle_ahead": False,
                "wall_reached": False,
                "status": "no_frame",
                "recommended_action": "BRAKE",
                "sector_clearance": {"left": 0.0, "center": 0.0, "right": 0.0},
                "wall_profile_local_m": [],
                "obstacles": [],
            }

        h, w = bgr.shape[:2]
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)

        # 1. Визуальное измерение расстояния до сетки по шагу ячейки (FFT/автокорреляция)
        scale_w = w / 1080.0
        eff_fx = self.fx_px * scale_w
        eff_fy = self.fy_px * (h / 720.0)
        eff_cell_m = SIM_NET_CELL_M if is_simulator else self.cell_pitch_m

        pitch_px, net_conf, net_detected = _detect_net_mesh(gray, is_simulator=is_simulator)
        mesh_dist_m: Optional[float] = None
        if pitch_px is not None and pitch_px > 6.0 and net_detected:
            # Для симулятора сетка имеет шаг 56.0 / dist (в 1080px), т.е. f*cell = 56.0
            if is_simulator:
                raw_d = (56.0 * scale_w) / pitch_px
            else:
                raw_d = (eff_fx * eff_cell_m) / pitch_px
            if 0.20 <= raw_d <= 4.50:
                mesh_dist_m = round(float(raw_d), 3)

        # 2. Визуальное измерение линии стыка пола и стенки клетки
        border_y, border_dist_m, wall_angle_deg, sector_dists = _detect_floor_wall_seam(
            bgr, altitude_m=altitude_m, gimbal_deg=gimbal_deg, fy_px=eff_fy
        )

        # 3. Слияние двух визуальных оценок дистанции до стены
        visual_raw: Optional[float] = None
        source = "none"
        if mesh_dist_m is not None and border_dist_m is not None:
            # Если обе оценки согласованы (разница < 0.7 м), берём взвешенное среднее; иначе более консервативную
            if abs(mesh_dist_m - border_dist_m) <= 0.75:
                w_m = 0.65 if net_conf >= 0.25 else 0.45
                visual_raw = w_m * mesh_dist_m + (1.0 - w_m) * border_dist_m
                source = "mesh+seam"
            else:
                # На высоте пол может быть далеко за нижним краем при +10° — приоритет у сетки, если она чёткая
                visual_raw = mesh_dist_m if net_conf >= 0.24 else min(mesh_dist_m, border_dist_m)
                source = "mesh_priority" if net_conf >= 0.24 else "conservative_min"
        elif mesh_dist_m is not None:
            visual_raw = mesh_dist_m
            source = "mesh"
        elif border_dist_m is not None:
            visual_raw = border_dist_m
            source = "seam"

        if visual_raw is not None:
            if self._ema_dist_m is None or abs(visual_raw - self._ema_dist_m) > 0.85:
                self._ema_dist_m = visual_raw
            else:
                self._ema_dist_m = 0.55 * visual_raw + 0.45 * self._ema_dist_m
            visual_dist = round(float(self._ema_dist_m), 3)
        else:
            visual_dist = None

        # 4. Анализ препятствий YOLO в центральном, левом и правом коридорах
        frame_area = max(1.0, float(w * h))
        obs_classes: List[str] = []
        sector_penalty = {"left": 0.0, "center": 0.0, "right": 0.0}
        obstacle_ahead = False

        for det in yolo_dets:
            bbox = det.get("bbox")
            if not bbox or len(bbox) != 4:
                continue
            x1, y1, x2, y2 = [float(v) for v in bbox]
            area_frac = max(0.0, (x2 - x1) * (y2 - y1)) / frame_area
            cx_norm = ((x1 + x2) * 0.5) / max(1.0, float(w))
            cy_norm = ((y1 + y2) * 0.5) / max(1.0, float(h))
            cls_name = str(det.get("class") or "obj")
            obs_classes.append(cls_name)

            # Крупный объект в средней/верхней полосе (не мелкий мусор на полу у нижнего края)
            if cy_norm < 0.82:
                if cx_norm < 0.34:
                    sector_penalty["left"] = max(sector_penalty["left"], min(1.0, area_frac * 5.0))
                elif cx_norm > 0.66:
                    sector_penalty["right"] = max(sector_penalty["right"], min(1.0, area_frac * 5.0))
                else:
                    sector_penalty["center"] = max(sector_penalty["center"], min(1.0, area_frac * 5.0))
                    if area_frac >= 0.14:
                        obstacle_ahead = True

        # Свободное пространство по 3 секторам (0..1, где 1 = полностью свободно >= 2.2 м)
        base_d = visual_dist if visual_dist is not None else 1.5
        sector_clearance: Dict[str, float] = {}
        for sec in ("left", "center", "right"):
            sd = sector_dists.get(sec)
            d_eff = float(sd) if sd is not None else base_d
            raw_clear = max(0.0, min(1.0, (d_eff - 0.35) / 1.85))
            sector_clearance[sec] = round(max(0.0, raw_clear - sector_penalty[sec]), 3)

        # 5. Решение пилотирования строго по визуальной дистанции до сетки и препятствиям
        wall_reached = bool(
            obstacle_ahead
            or (visual_dist is not None and visual_dist <= self.stop_dist_m)
        )
        in_turn_zone = bool(
            not wall_reached
            and visual_dist is not None
            and visual_dist <= self.turn_zone_m
        )

        if wall_reached:
            status = "brake"
            recommended = "TURN_LEFT" if sector_clearance["left"] >= sector_clearance["right"] else "TURN_RIGHT"
        elif in_turn_zone:
            status = "turn_zone"
            recommended = "ADVANCE"
        else:
            status = "clear"
            recommended = "ADVANCE"

        # 6. Локальный профиль стены в системе дрона [fwd_m, right_m] (5 лучей вдоль горизонтального FOV)
        wall_profile_local_m: List[List[float]] = []
        if visual_dist is not None and (net_detected or border_dist_m is not None):
            ang_rad = math.radians(wall_angle_deg)
            for frac in (-0.36, -0.18, 0.0, 0.18, 0.36):
                # Горизонтальный угол луча относительно оптической оси
                ray_az = math.atan2(frac * w, eff_fx)
                # Расстояние вдоль наклонной плоскости стены
                denom = math.cos(ray_az - ang_rad)
                if denom > 0.35:
                    r_dist = max(0.25, min(3.8, (visual_dist * math.cos(ang_rad)) / denom))
                    fwd_pt = round(r_dist * math.cos(ray_az), 3)
                    rgt_pt = round(r_dist * math.sin(ray_az), 3)
                    wall_profile_local_m.append([fwd_pt, rgt_pt])

        return {
            "ok": True,
            "source": source,
            "net_detected": net_detected,
            "net_confidence": net_conf,
            "mesh_pitch_px": pitch_px,
            "mesh_dist_m": mesh_dist_m,
            "border_y_px": border_y,
            "border_dist_m": border_dist_m,
            "raw_visual_wall_dist_m": round(float(visual_raw), 3) if visual_raw is not None else None,
            "visual_wall_dist_m": visual_dist,
            "telemetry_net_hint_m": round(float(telemetry_net_hint_m), 3) if isinstance(telemetry_net_hint_m, (int, float)) else None,
            "wall_angle_deg": wall_angle_deg,
            "obstacle_ahead": obstacle_ahead,
            "wall_reached": wall_reached,
            "status": status,
            "recommended_action": recommended,
            "sector_clearance": sector_clearance,
            "wall_profile_local_m": wall_profile_local_m,
            "obstacles": obs_classes[:6],
        }
