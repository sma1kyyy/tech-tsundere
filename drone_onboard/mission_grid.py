"""
Бортовой модуль автономного облёта полигона «змейкой» для Геоскан Пионер Мини 2.
Команда «Цундере» — кейс «Обнаружение и картографирование мусора» (Технологический суверенитет 2026).

Ограничения площадки:
- Высота потолка: 3.0 м
- Максимально допустимая высота набора: 2.5 м (рекомендуемая крейсерская: 2.0–2.2 м)
- Камера OV13B10 (13 Мп) переводится в надир (-85° через ServoCamera)
"""

from __future__ import annotations

import argparse
import json
import math
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import List, Tuple

MAX_ALLOWED_ALTITUDE_M = 2.5
DEFAULT_CRUISE_ALTITUDE_M = 2.2
NADIR_GIMBAL_ANGLE_DEG = -85.0


@dataclass
class FrameTelemetry:
    frame_id: int
    filename: str
    timestamp: float
    x_m: float
    y_m: float
    z_m: float
    yaw_deg: float
    gimbal_deg: float
    battery_v: float


def generate_lawnmower_waypoints(
    width_m: float,
    height_m: float,
    altitude_m: float,
    step_x_m: float = 1.0,
    step_y_m: float = 0.6,
) -> List[Tuple[float, float, float]]:
    """Генерирует маршрут облёта «змейкой» с расчётным перекрытием кадров 60–70%."""
    if altitude_m > MAX_ALLOWED_ALTITUDE_M:
        raise ValueError(
            f"Заданная высота {altitude_m} м превышает лимит площадки ({MAX_ALLOWED_ALTITUDE_M} м)!"
        )
    if altitude_m < 0.5:
        raise ValueError("Высота полёта должна быть не менее 0.5 м.")

    waypoints: List[Tuple[float, float, float]] = []
    cols = max(1, int(math.floor(width_m / step_x_m)) + 1)
    rows = max(1, int(math.floor(height_m / step_y_m)) + 1)

    for c in range(cols):
        x = round(min(c * step_x_m, width_m), 3)
        y_indices = range(rows) if c % 2 == 0 else range(rows - 1, -1, -1)
        for r in y_indices:
            y = round(min(r * step_y_m, height_m), 3)
            waypoints.append((x, y, round(altitude_m, 3)))

    return waypoints


def run_mission(
    width_m: float,
    height_m: float,
    altitude_m: float,
    step_x_m: float,
    step_y_m: float,
    capture_interval_s: float,
    output_dir: Path,
    dry_run: bool = False,
) -> Path:
    """Выполняет автономный облёт (или симуляцию --dry-run) с синхронной записью телеметрии."""
    waypoints = generate_lawnmower_waypoints(
        width_m=width_m,
        height_m=height_m,
        altitude_m=altitude_m,
        step_x_m=step_x_m,
        step_y_m=step_y_m,
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = output_dir / "frames"
    frames_dir.mkdir(exist_ok=True)

    metadata: List[FrameTelemetry] = []
    print(f"[Цундере | Миссия] Полигон: {width_m}x{height_m} м | Высота: {altitude_m} м | Точек: {len(waypoints)}")

    if dry_run:
        print("[DRY-RUN] Режим симуляции без запуска двигателей.")
        for idx, (x, y, z) in enumerate(waypoints):
            fname = f"frame_{idx:04d}.jpg"
            rec = FrameTelemetry(
                frame_id=idx,
                filename=fname,
                timestamp=time.time(),
                x_m=x,
                y_m=y,
                z_m=z,
                yaw_deg=0.0,
                gimbal_deg=NADIR_GIMBAL_ANGLE_DEG,
                battery_v=7.7 - idx * 0.005,
            )
            metadata.append(rec)
            print(f"  -> WP #{idx:02d}: ({x:.2f}, {y:.2f}, {z:.2f}) м | фото: {fname}")
    else:
        # Импорт выполняется только на реальном дроне / ПК с установленным pioneer_sdk2
        import cv2
        from pioneer_sdk2 import Camera, CameraType, Pioneer, ServoCamera

        drone = Pioneer()
        cam = Camera(CameraType.MAIN)
        gimbal = ServoCamera()

        try:
            print("[Цундере | Миссия] Переводим сервоподвес камеры в надир (-85°)...")
            gimbal.set_angle(NADIR_GIMBAL_ANGLE_DEG)
            time.sleep(0.5)

            print("[Цундере | Миссия] Взлёт...")
            drone.arm()
            drone.takeoff()
            time.sleep(1.5)

            for idx, (x, y, z) in enumerate(waypoints):
                drone.go_to_local_point(x=x, y=y, z=z, yaw=0.0)
                while not drone.point_reached():
                    time.sleep(0.05)

                time.sleep(min(capture_interval_s, 0.4))  # Стабилизация перед кадром
                frame = cam.get_cv_frame(timeout=2.0)
                pos = drone.get_local_position_lps() or (x, y, z)

                fname = f"frame_{idx:04d}.jpg"
                if frame is not None:
                    cv2.imwrite(str(frames_dir / fname), frame)

                rec = FrameTelemetry(
                    frame_id=idx,
                    filename=fname,
                    timestamp=time.time(),
                    x_m=float(pos[0]),
                    y_m=float(pos[1]),
                    z_m=float(pos[2]),
                    yaw_deg=0.0,
                    gimbal_deg=NADIR_GIMBAL_ANGLE_DEG,
                    battery_v=float(drone.get_battery_status() or 7.7),
                )
                metadata.append(rec)
                print(f"  [OK] Кадр #{idx:02d} сохранён: ({rec.x_m:.2f}, {rec.y_m:.2f}, {rec.z_m:.2f}) м")

            print("[Цундере | Миссия] Возврат в точку старта (0, 0) и посадка...")
            drone.go_to_local_point(x=0.0, y=0.0, z=altitude_m, yaw=0.0)
            while not drone.point_reached():
                time.sleep(0.05)
        finally:
            drone.land()
            drone.disarm()

    manifest_path = output_dir / "mission_manifest.json"
    manifest = {
        "project": "tech-tsundere (Команда Цундере)",
        "uav": "Geoscan Pioneer Mini 2",
        "area_m": {"width": width_m, "height": height_m},
        "altitude_m": altitude_m,
        "gimbal_deg": NADIR_GIMBAL_ANGLE_DEG,
        "frames_count": len(metadata),
        "frames": [asdict(m) for m in metadata],
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[ГОТОВО] Манифест миссии сохранён: {manifest_path}")
    return manifest_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Автономный облёт змейкой на Геоскан Пионер Мини 2")
    parser.add_argument("--width", type=float, default=4.0, help="Ширина полигона по X (м)")
    parser.add_argument("--height", type=float, default=4.0, help="Длина полигона по Y (м)")
    parser.add_argument("--altitude", type=float, default=DEFAULT_CRUISE_ALTITUDE_M, help="Высота полёта (<= 2.5 м)")
    parser.add_argument("--step-x", type=float, default=1.0, help="Шаг между галсами (м)")
    parser.add_argument("--step-y", type=float, default=0.6, help="Шаг между кадрами вдоль галса (м)")
    parser.add_argument("--interval", type=float, default=1.0, help="Интервал съёмки (сек)")
    parser.add_argument("--out", type=Path, default=Path("captures/latest_mission"), help="Папка сохранения")
    parser.add_argument("--dry-run", action="store_true", help="Запуск симуляции без подключения дрона")
    args = parser.parse_args()

    run_mission(
        width_m=args.width,
        height_m=args.height,
        altitude_m=args.altitude,
        step_x_m=args.step_x,
        step_y_m=args.step_y,
        capture_interval_s=args.interval,
        output_dir=args.out,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    main()
