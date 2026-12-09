"""
Сборщик датасета из видео с дрона (решение проблемы отсутствия готового датасета).
Команда «Цундере» — кейс «Обнаружение и картографирование мусора» (tech-tsundere).

Функции:
1. Нарезка видео с надирной камеры Пионер Мини 2 (2K@30fps).
2. Отсев смазанных кадров (фильтр резкости по дисперсии Лапласиана).
3. Отсев почти одинаковых кадров при зависании дрона (порог визуального отличия).
"""

from __future__ import annotations

import argparse
from pathlib import Path


def extract_sharp_frames(
    video_path: Path,
    out_dir: Path,
    min_sharpness: float = 120.0,
    min_diff: float = 12.0,
    stride: int = 10,
) -> int:
    import cv2
    import numpy as np

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise FileNotFoundError(f"Не удалось открыть видео: {video_path}")

    out_dir.mkdir(parents=True, exist_ok=True)
    saved = 0
    frame_idx = 0
    prev_small = None

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frame_idx += 1
        if frame_idx % stride != 0:
            continue

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        if sharpness < min_sharpness:
            continue

        small = cv2.resize(gray, (160, 90))
        if prev_small is not None:
            diff = float(np.mean(cv2.absdiff(small, prev_small)))
            if diff < min_diff:
                continue

        prev_small = small
        out_file = out_dir / f"drone_{video_path.stem}_{saved:04d}.jpg"
        cv2.imwrite(str(out_file), frame)
        saved += 1

    cap.release()
    print(f"[DatasetBuilder] Извлечено {saved} резких уникальных кадров в {out_dir}")
    return saved


def main() -> None:
    parser = argparse.ArgumentParser(description="Нарезка резких кадров с видео дрона для датасета YOLO26x")
    parser.add_argument("--video", type=Path, required=True, help="Путь к видеофайлу с дрона")
    parser.add_argument("--out", type=Path, default=Path("datasets/raw_frames"), help="Папка кадров")
    parser.add_argument("--min-sharpness", type=float, default=120.0, help="Порог резкости Лапласиана")
    parser.add_argument("--min-diff", type=float, default=12.0, help="Порог отличия между кадрами")
    parser.add_argument("--stride", type=int, default=10, help="Проверять каждый N-й кадр")
    args = parser.parse_args()

    extract_sharp_frames(args.video, args.out, args.min_sharpness, args.min_diff, args.stride)


if __name__ == "__main__":
    main()
