"""
Camera-Agnostic модуль калибровки любых камер по шахматной доске + расчёт GSD (м/пиксель).
Команда «Цундере» — кейс «Обнаружение и картографирование мусора» (tech-tsundere).

Позволяет адаптировать систему к любой оптике: штатной OV13B10 на Пионер Мини 2,
внешней USB-камере или другому БПЛА без изменения кода картографирования.
"""

from __future__ import annotations

import argparse
import glob
import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import List, Tuple


@dataclass
class CameraProfile:
    camera_name: str
    image_width: int
    image_height: int
    fx: float
    fy: float
    cx: float
    cy: float
    dist_coeffs: List[float]
    fov_horizontal_deg: float
    fov_vertical_deg: float
    reprojection_error_px: float

    def compute_gsd_m_per_px(self, altitude_m: float, gimbal_deg: float = -80.0) -> Tuple[float, float]:
        """Возвращает масштаб (м/пиксель) в центре кадра на высоте altitude_m с учётом угла подвеса."""
        pitch = math.radians(min(90.0, max(10.0, abs(gimbal_deg))))
        gsd_x = altitude_m / (self.fx * math.sin(pitch))
        gsd_y = altitude_m / (self.fy * math.sin(pitch))
        return gsd_x, gsd_y

    def ground_footprint_m(self, altitude_m: float, gimbal_deg: float = -80.0) -> Tuple[float, float]:
        """Возвращает ориентировочный размер области покрытия одного кадра на полу (ширина, длина) в м."""
        pitch = math.radians(min(90.0, max(10.0, abs(gimbal_deg))))
        slant = altitude_m / math.sin(pitch)
        w_m = 2.0 * slant * math.tan(math.radians(self.fov_horizontal_deg / 2.0))
        half_v = math.radians(self.fov_vertical_deg / 2.0)
        near = altitude_m / math.tan(min(math.radians(89.5), pitch + half_v)) if (pitch + half_v) < math.pi / 2 else -altitude_m * math.tan(pitch + half_v - math.pi / 2)
        far = altitude_m / math.tan(max(math.radians(5.0), pitch - half_v))
        return w_m, abs(far - near)


def _calibrate_frames(
    frames,
    camera_name: str,
    pattern_size: Tuple[int, int],
    square_size_m: float,
) -> CameraProfile:
    import cv2
    import numpy as np

    objp = np.zeros((pattern_size[0] * pattern_size[1], 3), np.float32)
    objp[:, :2] = np.mgrid[0 : pattern_size[0], 0 : pattern_size[1]].T.reshape(-1, 2) * square_size_m

    objpoints = []
    imgpoints = []
    img_shape = None

    for img in frames:
        if img is None:
            continue
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        img_shape = gray.shape[::-1]
        ret, corners = cv2.findChessboardCorners(gray, pattern_size, None)
        if ret:
            criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.001)
            corners2 = cv2.cornerSubPix(gray, corners, (11, 11), (-1, -1), criteria)
            objpoints.append(objp)
            imgpoints.append(corners2)

    if len(objpoints) < 5 or img_shape is None:
        raise RuntimeError(f"Найдено слишком мало валидных шахматных досок ({len(objpoints)} < 5).")

    reproj_err, mtx, dist, _, _ = cv2.calibrateCamera(objpoints, imgpoints, img_shape, None, None)
    w, h = img_shape
    fx, fy = float(mtx[0, 0]), float(mtx[1, 1])
    cx, cy = float(mtx[0, 2]), float(mtx[1, 2])

    fov_h = math.degrees(2.0 * math.atan(w / (2.0 * fx)))
    fov_v = math.degrees(2.0 * math.atan(h / (2.0 * fy)))

    return CameraProfile(
        camera_name=camera_name,
        image_width=w,
        image_height=h,
        fx=round(fx, 2),
        fy=round(fy, 2),
        cx=round(cx, 2),
        cy=round(cy, 2),
        dist_coeffs=[round(float(v), 6) for v in dist.ravel()],
        fov_horizontal_deg=round(fov_h, 2),
        fov_vertical_deg=round(fov_v, 2),
        reprojection_error_px=round(float(reproj_err), 4),
    )


def calibrate_from_images(
    images_glob: str,
    camera_name: str = "PioneerMini2_OV13B10",
    pattern_size: Tuple[int, int] = (9, 6),
    square_size_m: float = 0.025,
) -> CameraProfile:
    """Калибрует камеру по серии снимков шахматной доски."""
    import cv2

    files = sorted(glob.glob(images_glob))
    if not files:
        raise FileNotFoundError(f"Не найдены изображения для калибровки по маске: {images_glob}")
    frames = (cv2.imread(p) for p in files)
    return _calibrate_frames(frames, camera_name, pattern_size, square_size_m)


def calibrate_from_video(
    video_path: Path,
    camera_name: str = "PioneerMini2_OV13B10",
    pattern_size: Tuple[int, int] = (9, 6),
    square_size_m: float = 0.025,
    stride: int = 15,
    max_samples: int = 25,
) -> CameraProfile:
    """Калибрует камеру по короткому видео с шахматной доской (отбирает до max_samples кадров)."""
    import cv2

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise FileNotFoundError(f"Не удалось открыть видео: {video_path}")
    sampled = []
    idx = 0
    try:
        while len(sampled) < max_samples:
            ok, frame = cap.read()
            if not ok:
                break
            idx += 1
            if idx % stride == 0:
                sampled.append(frame)
    finally:
        cap.release()
    return _calibrate_frames(sampled, camera_name, pattern_size, square_size_m)


def default_pioneer_mini2_profile() -> CameraProfile:
    """Расчётный стартовый профиль камеры OV13B10 (1080p) до проведения полевой калибровки."""
    w, h = 1920, 1080
    fov_h = 70.0
    fx = w / (2.0 * math.tan(math.radians(fov_h / 2.0)))
    fy = fx
    fov_v = math.degrees(2.0 * math.atan(h / (2.0 * fy)))
    return CameraProfile(
        camera_name="PioneerMini2_OV13B10_Default",
        image_width=w,
        image_height=h,
        fx=round(fx, 2),
        fy=round(fy, 2),
        cx=w / 2.0,
        cy=h / 2.0,
        dist_coeffs=[0.0, 0.0, 0.0, 0.0, 0.0],
        fov_horizontal_deg=round(fov_h, 2),
        fov_vertical_deg=round(fov_v, 2),
        reprojection_error_px=0.0,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Калибровка камеры по шахматной доске и расчёт GSD")
    parser.add_argument("--images", type=str, help="Glob-маска фото шахматной доски, напр. 'calib/*.jpg'")
    parser.add_argument("--video", type=Path, help="Короткое видео с шахматной доской (альтернатива --images)")
    parser.add_argument("--cols", type=int, default=9, help="Число внутренних углов по горизонтали")
    parser.add_argument("--rows", type=int, default=6, help="Число внутренних углов по вертикали")
    parser.add_argument("--square", type=float, default=0.025, help="Размер клетки доски, м")
    parser.add_argument("--name", type=str, default="PioneerMini2_OV13B10")
    parser.add_argument("--altitude", type=float, default=2.0, help="Рабочая высота для расчёта GSD (м)")
    parser.add_argument("--gimbal", type=float, default=-80.0, help="Угол подвеса камеры (град, -80 по board.py)")
    parser.add_argument("--out", type=Path, default=Path("camera_profile.json"))
    args = parser.parse_args()

    pattern = (args.cols, args.rows)
    if args.video:
        profile = calibrate_from_video(args.video, camera_name=args.name, pattern_size=pattern, square_size_m=args.square)
    elif args.images:
        profile = calibrate_from_images(args.images, camera_name=args.name, pattern_size=pattern, square_size_m=args.square)
    else:
        profile = default_pioneer_mini2_profile()

    args.out.write_text(json.dumps(asdict(profile), ensure_ascii=False, indent=2), encoding="utf-8")
    gsd_x, _ = profile.compute_gsd_m_per_px(args.altitude, args.gimbal)
    w_m, h_m = profile.ground_footprint_m(args.altitude, args.gimbal)
    print(f"[Camera-Agnostic] Профиль '{profile.camera_name}' сохранён в {args.out}")
    print(f"  FOV: {profile.fov_horizontal_deg}° x {profile.fov_vertical_deg}° | Reproj error: {profile.reprojection_error_px} px")
    print(f"  Высота {args.altitude} м, подвес {args.gimbal}° -> Покрытие: {w_m:.2f} x {h_m:.2f} м | GSD: {gsd_x * 1000:.2f} мм/пикс")


if __name__ == "__main__":
    main()
