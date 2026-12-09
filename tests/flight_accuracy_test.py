"""
Расчёт погрешности полёта и локализации мусора по реальным файлам вылета (или --demo).
Команда «Цундере» — кейс «Обнаружение и картографирование мусора» (tech-tsundere).

Поддерживает реальные артефакты pioneer_kit + detect_mosaic.py:
- telemetry.csv   -> Loop Closure Error (ошибка возврата), точность удержания высоты Z
- detections.json + ground_truth.json -> RMSE и максимальная ошибка координат мусора (м/см)

Пример ground_truth.json (рулеточные координаты объектов от центра старта (0, 0), м):
[
  {"label": "bottle", "x": 0.40, "y": 0.30},
  {"label": "can",    "x": -0.70, "y": -0.60}
]
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
from typing import Dict, List, Optional, Tuple


def compute_rmse(
    truth: List[Tuple[float, float]],
    measured: List[Tuple[float, float]],
) -> Tuple[float, float]:
    if len(truth) != len(measured) or not truth:
        raise ValueError("Списки истинных и измеренных координат должны совпадать по длине.")
    errors = [math.hypot(mx - tx, my - ty) for (tx, ty), (mx, my) in zip(truth, measured)]
    rmse = math.sqrt(sum(e * e for e in errors) / len(errors))
    return rmse, max(errors)


def analyze_telemetry(run_dir: Path, target_height_m: Optional[float] = None) -> Dict:
    csv_path = run_dir / "telemetry.csv"
    if not csv_path.is_file():
        return {"available": False}

    airborne_xyz: List[Tuple[float, float, float]] = []
    photo_z_errors: List[float] = []
    with csv_path.open("r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("flight_state") != "IN_SKY":
                continue
            if not (row.get("x") and row.get("y") and row.get("z")):
                continue
            x, y, z = float(row["x"]), float(row["y"]), float(row["z"])
            airborne_xyz.append((x, y, z))
            if target_height_m is not None and str(row.get("stage", "")).startswith("point_"):
                photo_z_errors.append(abs(z - target_height_m))

    if len(airborne_xyz) < 2:
        return {"available": False}

    x0, y0, z0 = airborne_xyz[0]
    x1, y1, _ = airborne_xyz[-1]
    loop_closure_m = math.hypot(x1 - x0, y1 - y0)
    z_rmse_m = math.sqrt(sum(e * e for e in photo_z_errors) / len(photo_z_errors)) if photo_z_errors else None
    return {
        "available": True,
        "samples_in_sky": len(airborne_xyz),
        "loop_closure_m": round(loop_closure_m, 4),
        "altitude_rmse_m": round(z_rmse_m, 4) if z_rmse_m is not None else None,
    }


def match_detections_to_truth(
    truth: List[Tuple[float, float]],
    detected: List[Tuple[float, float]],
) -> Tuple[List[Tuple[float, float]], List[Tuple[float, float]], float]:
    """Жадное сопоставление ближайших соседей (1 к 1) для честного расчёта RMSE."""
    remaining = list(detected)
    matched_t, matched_d = [], []
    for tx, ty in truth:
        if not remaining:
            break
        best_idx = min(range(len(remaining)), key=lambda i: math.hypot(remaining[i][0] - tx, remaining[i][1] - ty))
        matched_t.append((tx, ty))
        matched_d.append(remaining.pop(best_idx))
    recall = len(matched_t) / len(truth) if truth else 0.0
    return matched_t, matched_d, recall


def evaluate_run(run_dir: Path, truth_path: Optional[Path] = None) -> Dict:
    det_path = run_dir / "detections.json"
    alt_m = None
    detected_pts: List[Tuple[float, float]] = []
    if det_path.is_file():
        det = json.loads(det_path.read_text(encoding="utf-8"))
        alt_m = det.get("altitude_m")
        for item in det.get("items") or []:
            detected_pts.append((float(item["x_m"]), float(item["y_m"])))

    telem = analyze_telemetry(run_dir, target_height_m=alt_m)
    print(f"=== Отчёт погрешности вылета: {run_dir.name} (Команда «Цундере») ===")
    if telem.get("available"):
        print(f"  Телеметрия в воздухе: {telem['samples_in_sky']} замеров")
        print(f"  Ошибка возврата (Loop Closure): {telem['loop_closure_m'] * 100:.1f} см")
        if telem["altitude_rmse_m"] is not None:
            print(f"  Точность удержания высоты Z (RMSE): {telem['altitude_rmse_m'] * 100:.1f} см")
    else:
        print("  telemetry.csv отсутствует или не содержит записей IN_SKY.")

    result: Dict = {"run": run_dir.name, "telemetry": telem}
    if truth_path and truth_path.is_file() and detected_pts:
        raw_truth = json.loads(truth_path.read_text(encoding="utf-8"))
        truth_pts = [(float(p["x"]), float(p["y"])) for p in raw_truth]
        mt, md, recall = match_detections_to_truth(truth_pts, detected_pts)
        rmse, max_err = compute_rmse(mt, md)
        result["localization"] = {
            "truth_count": len(truth_pts),
            "detected_count": len(detected_pts),
            "matched_count": len(mt),
            "recall": round(recall, 3),
            "rmse_cm": round(rmse * 100.0, 2),
            "max_err_cm": round(max_err * 100.0, 2),
        }
        print(f"  Сопоставлено объектов: {len(mt)}/{len(truth_pts)} (detected={len(detected_pts)})")
        print(f"  RMSE локализации мусора: {rmse * 100:.2f} см | Max ошибка: {max_err * 100:.2f} см")
    elif truth_path:
        print("  Нет detections.json или пустой список объектов для расчёта RMSE.")
    return result


def run_demo() -> None:
    truth_points = [(-0.75, -0.75), (0.75, -0.75), (0.75, 0.75), (-0.75, 0.75), (0.00, 0.00)]
    raw_optical_flow = [(-0.61, -0.67), (0.97, -0.90), (1.06, 0.94), (-0.97, 0.99), (0.18, 0.15)]
    corrected_map = [(-0.72, -0.73), (0.71, -0.71), (0.80, 0.72), (-0.78, 0.79), (0.02, -0.02)]

    rmse_raw, max_raw = compute_rmse(truth_points, raw_optical_flow)
    rmse_corr, max_corr = compute_rmse(truth_points, corrected_map)
    gain_pct = (1.0 - rmse_corr / rmse_raw) * 100.0

    print("=== Демонстрационный протокол погрешности (tech-tsundere / Цундере) ===")
    print(f"Контрольных точек: {len(truth_points)} | Площадка: 3×3×3 м | Высота: 2.0 м")
    print(f"1) Чистый Optical Flow (OV9281):        RMSE = {rmse_raw * 100:5.1f} см | Max = {max_raw * 100:5.1f} см")
    print(f"2) После SIFT-сшивки и коррекции:       RMSE = {rmse_corr * 100:5.1f} см | Max = {max_corr * 100:5.1f} см")
    print(f"-> Снижение погрешности на {gain_pct:.1f}%!")


def main() -> None:
    parser = argparse.ArgumentParser(description="Оценка погрешности полёта и локализации мусора (RMSE)")
    parser.add_argument("run_dir", type=Path, nargs="?", help="Папка реального вылета received/<run>")
    parser.add_argument("--truth", type=Path, help="JSON с рулеточными координатами контрольных объектов")
    parser.add_argument("--demo", action="store_true", help="Показать демонстрационный расчёт")
    args = parser.parse_args()

    if args.run_dir:
        evaluate_run(args.run_dir, args.truth)
    else:
        run_demo()


if __name__ == "__main__":
    main()
