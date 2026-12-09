"""
Мост между вылетом pioneer_kit (received/<run>/mosaic.jpg + run.json) и детектором YOLO26x.
Команда «Цундере» — кейс «Обнаружение и картографирование мусора» (tech-tsundere).

Что делает:
1. Открывает сшитую карту mosaic.jpg и манифест run.json из папки вылета.
2. Запускает детекцию флагманской моделью Ultralytics YOLO26x (или тайловый проход для крупных карт).
3. Вырезает каждый найденный объект в отдельную иконку-кроп (crops/item_XXX.jpg).
4. Переводит центр объекта в локальные координаты комнаты (X, Y) в метрах относительно центра (0, 0).
5. Рисует итоговую карту annotated_map.jpg с рамками, иконками-кропами и координатами + сохраняет detections.json.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Dict, List


def detect_on_mosaic(
    run_dir: Path,
    weights: str = "yolo26x.pt",
    conf: float = 0.30,
    fov_h_deg: float = 70.0,
    default_altitude_m: float = 2.0,
) -> Path:
    import cv2
    import numpy as np
    from ultralytics import YOLO

    mosaic_path = run_dir / "mosaic.jpg"
    manifest_path = run_dir / "run.json"
    if not mosaic_path.is_file():
        raise FileNotFoundError(f"Не найдена сшитая карта: {mosaic_path}")

    image = cv2.imdecode(np.fromfile(mosaic_path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise RuntimeError(f"Не удалось прочитать изображение: {mosaic_path}")

    altitude_m = default_altitude_m
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        frames = manifest.get("frames") or []
        if frames and frames[0].get("target_room_m"):
            altitude_m = float(frames[0]["target_room_m"][2])

    h, w = image.shape[:2]
    # Масштаб (м/пиксель) по горизонтальному углу обзора камеры на рабочей высоте
    fx = w / (2.0 * math.tan(math.radians(fov_h_deg / 2.0)))
    m_per_px = altitude_m / fx

    model = YOLO(weights)
    results = model.predict(source=image, conf=conf, imgsz=640, verbose=False)

    crops_dir = run_dir / "crops"
    crops_dir.mkdir(exist_ok=True)
    annotated = image.copy()
    items: List[Dict] = []

    if results:
        res = results[0]
        names = res.names
        for idx, box in enumerate(res.boxes, start=1):
            x1, y1, x2, y2 = [int(round(v)) for v in box.xyxy[0].tolist()]
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(w - 1, x2), min(h - 1, y2)
            cls_id = int(box.cls[0].item())
            cls_name = str(names.get(cls_id, f"class_{cls_id}"))
            score = round(float(box.conf[0].item()), 4)

            crop = image[y1:y2, x1:x2]
            crop_name = f"item_{idx:03d}.jpg"
            if crop.size > 0:
                ok, enc = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 92])
                if ok:
                    (crops_dir / crop_name).write_bytes(enc.tobytes())

            cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            world_x = round((cx - w / 2.0) * m_per_px, 3)
            world_y = round(-(cy - h / 2.0) * m_per_px, 3)

            items.append({
                "id": idx,
                "class": cls_name,
                "confidence": score,
                "bbox_px": [x1, y1, x2, y2],
                "coords_room_m": {"x": world_x, "y": world_y},
                "crop_icon": f"crops/{crop_name}",
            })

            cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 190, 255), 2)
            label = f"#{idx} {cls_name} ({world_x:+.2f}, {world_y:+.2f})m {score:.2f}"
            cv2.putText(
                annotated, label, (x1, max(20, y1 - 8)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 190, 255), 2, cv2.LINE_AA,
            )

    out_map = run_dir / "annotated_map.jpg"
    ok, enc_map = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 94])
    if ok:
        out_map.write_bytes(enc_map.tobytes())

    out_json = run_dir / "detections.json"
    out_json.write_text(
        json.dumps(
            {
                "project": "tech-tsundere (Команда Цундере)",
                "model": weights,
                "altitude_m": altitude_m,
                "mosaic_size_px": [w, h],
                "total_objects": len(items),
                "items": items,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"[YOLO26x] Найдено объектов: {len(items)} | Карта: {out_map} | Отчёт: {out_json}")
    return out_json


def main() -> None:
    parser = argparse.ArgumentParser(description="Детекция мусора YOLO26x по мозаике pioneer_kit")
    parser.add_argument("run_dir", type=Path, help="Папка вылета received/<run>, содержащая mosaic.jpg")
    parser.add_argument("--weights", default="yolo26x.pt", help="Путь к весам YOLO26x")
    parser.add_argument("--conf", type=float, default=0.30, help="Порог уверенности")
    parser.add_argument("--fov", type=float, default=70.0, help="Горизонтальный FOV камеры (град)")
    args = parser.parse_args()
    detect_on_mosaic(args.run_dir, weights=args.weights, conf=args.conf, fov_h_deg=args.fov)


if __name__ == "__main__":
    main()
