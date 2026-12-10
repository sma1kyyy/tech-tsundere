"""
Детекция мусора YOLO26x по результатам вылета pioneer_kit -> иконки-кропы + координаты на карте.
Команда «Цундере» — кейс «Обнаружение и картографирование мусора» (tech-tsundere).

Вход: папка вылета received/<run>/ (её создаёт pioneer_kit/transfer.py watch):
    run.json, frame_001.jpg ..., mosaic.jpg + mosaic.json (если сшивка удалась)

Режимы (--mode):
    mosaic  — детекция по сшитой карте mosaic.jpg; пиксели переводятся в метры через
              mosaic.json (смещение центрального кадра) и модель камеры.
    frames  — детекция по каждому кадру отдельно (если сшивка не удалась); координаты
              считаются от точки съёмки кадра (target_room_m из run.json), повторы
              одного объекта на соседних кадрах сливаются (Spatial NMS, --merge-radius).
    auto    — mosaic, если есть mosaic.jpg + mosaic.json, иначе frames.

Выход в той же папке:
    crops/item_XXX.jpg   — иконки найденного мусора, обрезанные по рамке объекта
    annotated_map.jpg    — карта (мозаика или первый кадр) с рамками, классами и координатами
    room_map.jpg         — схема площадки в метрах с иконками-кропами в точках находок
    detections.json      — реестр находок + GeoJSON (локальные метры комнаты)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from ground_station.mapping.mapper import (  # noqa: E402
    CameraModel,
    Observation,
    center_quality,
    geojson,
    items_to_dicts,
    spatial_deduplicate,
)

from ground_station.vision.local_models import COCO_PACKAGING, is_coco, load_model


# --------------------------------------------------------------------------- инференс
def iou_matrix(a, b):
    import numpy as np

    x1 = np.maximum(a[:, None, 0], b[None, :, 0])
    y1 = np.maximum(a[:, None, 1], b[None, :, 1])
    x2 = np.minimum(a[:, None, 2], b[None, :, 2])
    y2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
    area_a = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1])
    area_b = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    iou = inter / np.maximum(area_a[:, None] + area_b[None, :] - inter, 1e-6)
    ios = inter / np.maximum(np.minimum(area_a[:, None], area_b[None, :]), 1e-6)
    return iou, ios


def merge_boxes(dets: List[Tuple[List[float], float, int]], iou_thr=0.5, ios_thr=0.8):
    """Классо-зависимый NMS для склейки результатов тайлов и полного кадра."""
    import numpy as np

    if not dets:
        return []
    dets = sorted(dets, key=lambda d: d[1], reverse=True)
    boxes = np.array([d[0] for d in dets], dtype=np.float32)
    classes = np.array([d[2] for d in dets])
    iou, ios = iou_matrix(boxes, boxes)
    keep, removed = [], np.zeros(len(dets), dtype=bool)
    for i in range(len(dets)):
        if removed[i]:
            continue
        keep.append(dets[i])
        same = classes == classes[i]
        removed |= same & ((iou[i] > iou_thr) | (ios[i] > ios_thr))
        removed[i] = True
    return keep


class Detector:
    def __init__(self, weights: str, device: str = "auto", conf: float = 0.30,
                 imgsz: int = 640, tile: int = 640, overlap: float = 0.2,
                 keep: Optional[set] = None, all_classes: bool = False):
        self.model = load_model(weights)
        self.weights, self.device, self.conf = weights, device, conf
        self.imgsz, self.tile, self.overlap = imgsz, tile, overlap
        self.names: Dict[int, str] = {}
        self.keep = keep
        self.all_classes = all_classes
        self.elapsed_ms = 0.0

    def _predict(self, image):
        kwargs = {"source": image, "conf": self.conf, "imgsz": self.imgsz, "verbose": False}
        if self.device != "auto":
            kwargs["device"] = self.device
        started = time.perf_counter()
        res = self.model.predict(**kwargs)[0]
        self.elapsed_ms += (time.perf_counter() - started) * 1000.0
        if not self.names:
            self.names = {int(k): str(v) for k, v in res.names.items()}
            if self.keep is None and not self.all_classes and is_coco(self.names):
                self.keep = COCO_PACKAGING
                print("[i] Обнаружена стандартная COCO-модель: оставляю только классы, похожие на мусор "
                      "(отключить: --all-classes).", flush=True)
        out = []
        for box in res.boxes:
            out.append(([float(v) for v in box.xyxy[0].tolist()], float(box.conf[0]), int(box.cls[0])))
        return out

    def detect(self, image) -> List[Tuple[List[float], float, int]]:
        """Полный кадр + перекрывающиеся тайлы (мелкий мусор не теряется при сжатии до imgsz)."""
        h, w = image.shape[:2]
        dets = self._predict(image)
        if self.tile and max(h, w) > self.tile * 1.15:
            step = max(32, int(self.tile * (1.0 - self.overlap)))
            ys = list(range(0, max(1, h - self.tile) + 1, step))
            xs = list(range(0, max(1, w - self.tile) + 1, step))
            if ys[-1] + self.tile < h:
                ys.append(h - self.tile)
            if xs[-1] + self.tile < w:
                xs.append(w - self.tile)
            for y0 in ys:
                for x0 in xs:
                    crop = image[max(0, y0):y0 + self.tile, max(0, x0):x0 + self.tile]
                    for (x1, y1, x2, y2), score, cls in self._predict(crop):
                        dets.append(([x1 + x0, y1 + y0, x2 + x0, y2 + y0], score, cls))
        dets = merge_boxes(dets)
        if self.keep is not None:
            dets = [d for d in dets if self.names.get(d[2], "") in self.keep]
        return dets


# --------------------------------------------------------------------------- утилиты
def read_image(path: Path):
    import cv2
    import numpy as np

    image = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise RuntimeError(f"Не удалось прочитать изображение: {path}")
    return image


def write_jpg(path: Path, image, quality: int = 92) -> None:
    import cv2

    ok, enc = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise RuntimeError(f"Не удалось сохранить {path}")
    path.write_bytes(enc.tobytes())


def save_crop(image, bbox: Sequence[float], path: Path, pad: float = 0.12) -> List[int]:
    h, w = image.shape[:2]
    x1, y1, x2, y2 = bbox
    px, py = (x2 - x1) * pad, (y2 - y1) * pad
    a, b = int(max(0, x1 - px)), int(max(0, y1 - py))
    c, d = int(min(w, x2 + px)), int(min(h, y2 + py))
    if c > a and d > b:
        write_jpg(path, image[b:d, a:c])
    return [int(round(v)) for v in bbox]


def camera_for(width: int, height: int, args, frame=None, optical=False) -> CameraModel:
    frame = frame or {}
    forward = args.forward_deg + float(frame.get("yaw_relative_deg") or 0.0)
    if optical:
        return CameraModel.from_fov(width, height, 84.0, -90.0, forward)
    gimbal = args.gimbal if frame.get("gimbal_deg") is None else float(frame["gimbal_deg"])
    if args.camera_profile:
        return CameraModel.from_profile(args.camera_profile, width, height, gimbal, forward)
    return CameraModel.from_fov(width, height, args.fov, gimbal, forward)


def frame_pose(frame: Dict, args) -> Tuple[float, float, float]:
    # V3 saved target_room_m in SDK FLU coordinates; its nose_target_m
    # consistently means [forward, right, altitude].
    if frame.get("position_room_m") is not None:
        x, y, z = map(float, frame["position_room_m"])
    elif frame.get("nose_target_m") is not None:
        y, x, z = map(float, frame["nose_target_m"])
    else:
        x, y, z = map(float, frame.get("target_room_m") or (0, 0, args.altitude))
    return x, y, args.altitude if args.altitude_override else z


def draw_annotated(image, items, label_scale: float = 0.6):
    import cv2

    canvas = image.copy()
    thick = max(2, int(round(min(canvas.shape[:2]) / 500)))
    for item in items:
        x1, y1, x2, y2 = item.bbox_px
        cv2.rectangle(canvas, (x1, y1), (x2, y2), (0, 200, 255), thick)
        label = f"#{item.id} {item.class_name} ({item.x_m:+.2f}; {item.y_m:+.2f}) m"
        cv2.putText(canvas, label, (x1, max(18, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX,
                    label_scale * thick / 2, (0, 0, 0), thick + 2, cv2.LINE_AA)
        cv2.putText(canvas, label, (x1, max(18, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX,
                    label_scale * thick / 2, (0, 200, 255), thick, cv2.LINE_AA)
    return canvas


def draw_room_map(run_dir: Path, items, half_size_m: float = 1.5, px_per_m: int = 300):
    """Схема площадки в метрах (центр = точка старта) с иконками-кропами в точках находок."""
    import cv2
    import numpy as np

    extent = max([half_size_m] + [max(abs(i.x_m), abs(i.y_m)) + 0.3 for i in items])
    size = int(2 * extent * px_per_m)
    canvas = np.full((size, size, 3), 32, np.uint8)

    def to_px(x, y):
        return int(size / 2 + x * px_per_m), int(size / 2 - y * px_per_m)

    step = 0.5
    k = int(extent / step) + 1
    for i in range(-k, k + 1):
        c = (70, 70, 70) if i else (140, 140, 140)
        x, _ = to_px(i * step, 0)
        _, y = to_px(0, i * step)
        cv2.line(canvas, (x, 0), (x, size), c, 1)
        cv2.line(canvas, (0, y), (size, y), c, 1)
        if i:
            cv2.putText(canvas, f"{i * step:+.1f}", (x + 3, size // 2 - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.4, c, 1)
            cv2.putText(canvas, f"{i * step:+.1f}", (size // 2 + 3, y - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.4, c, 1)
    cv2.putText(canvas, "+X", (size - 30, size // 2 - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 2)
    cv2.putText(canvas, "+Y", (size // 2 + 8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 2)
    cv2.drawMarker(canvas, to_px(0, 0), (80, 220, 80), cv2.MARKER_CROSS, 24, 2)

    icon = 72
    for item in items:
        cx, cy = to_px(item.x_m, item.y_m)
        crop_path = run_dir / item.crop_icon
        thumb = None
        if crop_path.is_file():
            thumb = read_image(crop_path)
            s = icon / max(thumb.shape[:2])
            thumb = cv2.resize(thumb, (max(1, int(thumb.shape[1] * s)), max(1, int(thumb.shape[0] * s))))
        if thumb is not None:
            th, tw = thumb.shape[:2]
            x0, y0 = cx - tw // 2, cy - th // 2
            xa, ya = max(0, x0), max(0, y0)
            xb, yb = min(size, x0 + tw), min(size, y0 + th)
            if xb > xa and yb > ya:
                canvas[ya:yb, xa:xb] = thumb[ya - y0:yb - y0, xa - x0:xb - x0]
                cv2.rectangle(canvas, (xa - 2, ya - 2), (xb + 1, yb + 1), (0, 200, 255), 2)
        else:
            cv2.circle(canvas, (cx, cy), 10, (0, 200, 255), -1)
        label = f"#{item.id} ({item.x_m:+.2f}; {item.y_m:+.2f})"
        cv2.putText(canvas, label, (cx - icon // 2, cy + icon // 2 + 16), cv2.FONT_HERSHEY_SIMPLEX,
                    0.45, (255, 255, 255), 1, cv2.LINE_AA)
    return canvas


# --------------------------------------------------------------------------- режимы
def finalize_crops(run_dir: Path, items) -> None:
    """Лучший кроп каждой находки -> crops/item_XXX.jpg, черновые raw_* удаляются."""
    for item in items:
        src = run_dir / item.crop_icon
        name = f"crops/item_{item.id:03d}.jpg"
        if src.is_file():
            (run_dir / name).write_bytes(src.read_bytes())
            item.crop_icon = name
    for raw in (run_dir / "crops").glob("raw_*.jpg"):
        raw.unlink()


def reset_outputs(run_dir: Path) -> None:
    import shutil

    shutil.rmtree(run_dir / "crops", ignore_errors=True)
    (run_dir / "crops").mkdir()


# --------------------------------------------------------------------------- режимы
def run_mosaic(run_dir: Path, detector: Detector, args, manifest: Dict):
    image = read_image(run_dir / "mosaic.jpg")
    info_path = run_dir / "mosaic.json"
    if info_path.is_file():
        info = json.loads(info_path.read_text(encoding="utf-8"))
        fw, fh = info["frame_size_px"]
        ox, oy = info["offset_px"]
        ref = info.get("reference_target_room_m")
    else:
        print("[!] Нет mosaic.json (старая версия stitch.py): считаю, что центр мозаики = центр кадра 1.")
        first = read_image(run_dir / manifest["frames"][0]["file"]) if manifest.get("frames") else image
        fh, fw = first.shape[:2]
        ox, oy = (image.shape[1] - fw) / 2.0, (image.shape[0] - fh) / 2.0
        ref = None
    frame0 = (manifest.get("frames") or [{}])[0]
    if ref:
        frame0 = dict(frame0, target_room_m=ref)
    drone_x, drone_y, altitude = frame_pose(frame0, args)
    cam = camera_for(fw, fh, args, frame0, str(frame0.get("file", "")).startswith("opt_"))

    crops = run_dir / "crops"
    crops.mkdir(exist_ok=True)
    observations: List[Observation] = []
    for n, (bbox, score, cls) in enumerate(detector.detect(image), start=1):
        u = (bbox[0] + bbox[2]) / 2.0 - ox
        v = (bbox[1] + bbox[3]) / 2.0 - oy
        xy = cam.pixel_to_room(u, v, drone_x, drone_y, altitude)
        if xy is None:
            continue
        crop_name = f"crops/raw_mosaic_{n:03d}.jpg"
        bbox_px = save_crop(image, bbox, run_dir / crop_name)
        observations.append(Observation(detector.names.get(cls, str(cls)), round(score, 4), xy[0], xy[1],
                                        "mosaic.jpg", bbox_px, score, crop_name))
    items = spatial_deduplicate(observations, args.merge_radius)
    finalize_crops(run_dir, items)
    write_jpg(run_dir / "annotated_map.jpg", draw_annotated(image, items), 94)
    return items, cam, altitude, "mosaic.jpg"


def run_frames(run_dir: Path, detector: Detector, args, manifest: Dict):
    frames = manifest.get("frames") or []
    if not frames:
        raise SystemExit("В run.json нет кадров")
    crops = run_dir / "crops"
    crops.mkdir(exist_ok=True)
    observations: List[Observation] = []
    cam = None
    altitude = args.altitude
    first = None
    first_image = None
    for frame in frames:
        if not frame.get("file") and not frame.get("opt_file"):
            continue
        drone_x, drone_y, altitude = frame_pose(frame, args)
        # One record can have only OPT, or a synchronized MAIN/OPT pair.
        for filename in dict.fromkeys((frame.get("file"), frame.get("opt_file"))):
            if not filename:
                continue
            if Path(filename).name != filename:
                raise ValueError(f"Недопустимое имя файла кадра: {filename}")
            path = run_dir / filename
            if not path.is_file():
                print(f"[!] Пропускаю отсутствующий кадр {path.name}")
                continue
            image = read_image(path)
            h, w = image.shape[:2]
            optical = filename == frame.get("opt_file") or filename.startswith("opt_")
            cam = camera_for(w, h, args, frame, optical)
            if first_image is None:
                first_image, first = image, filename
            for n, (bbox, score, cls) in enumerate(detector.detect(image), start=1):
                u, v = (bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0
                xy = cam.pixel_to_room(u, v, drone_x, drone_y, altitude)
                if xy is None:
                    continue
                crop_name = f"crops/raw_{path.stem}_{n:02d}.jpg"
                bbox_px = save_crop(image, bbox, run_dir / crop_name)
                observations.append(Observation(detector.names.get(cls, str(cls)), round(score, 4), *xy,
                                                filename, bbox_px, center_quality(score, u, v, w, h), crop_name))
    if first_image is None:
        raise ValueError("В архиве отсутствуют перечисленные в run.json изображения")
    items = spatial_deduplicate(observations, args.merge_radius)
    finalize_crops(run_dir, items)
    first_items = [i for i in items if i.source == first]
    write_jpg(run_dir / "annotated_map.jpg", draw_annotated(first_image, first_items), 94)
    return items, cam, altitude, "frames"


def detect_run(run_dir: Path, args) -> Path:
    run_dir = Path(run_dir)
    manifest_path = run_dir / "run.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    mode = args.mode
    if mode == "auto":
        mode = "mosaic" if (run_dir / "mosaic.jpg").is_file() and (run_dir / "mosaic.json").is_file() else "frames"
        if mode == "frames" and not manifest.get("frames"):
            mode = "mosaic"
    if mode == "mosaic" and not (run_dir / "mosaic.jpg").is_file():
        raise SystemExit(f"Нет {run_dir / 'mosaic.jpg'} — используйте --mode frames")

    keep = set(s.strip() for s in args.classes.split(",")) if args.classes else None
    detector = Detector(args.weights, args.device, args.conf, args.imgsz, args.tile, args.overlap,
                        keep, args.all_classes)
    reset_outputs(run_dir)
    items, cam, altitude, source = (run_mosaic if mode == "mosaic" else run_frames)(run_dir, detector, args, manifest)
    write_jpg(run_dir / "room_map.jpg", draw_room_map(run_dir, items), 92)

    report = {
        "project": "tech-tsundere (Команда Цундере)",
        "run": run_dir.name,
        "mode": mode,
        "source": source,
        "model": args.weights,
        "device": args.device,
        "inference_ms_total": round(detector.elapsed_ms, 1),
        "altitude_m": altitude,
        "camera": {
            "fx": round(cam.fx, 2), "fy": round(cam.fy, 2), "cx": round(cam.cx, 1), "cy": round(cam.cy, 1),
            "frame_size_px": [cam.width, cam.height], "gimbal_deg": cam.gimbal_deg,
            "forward_deg": cam.forward_deg, "gsd_mm_per_px": round(cam.gsd_m_per_px(altitude) * 1000, 2),
            "profile": str(args.camera_profile) if args.camera_profile else f"fov {args.fov} deg",
        },
        "total_objects": len(items),
        "items": items_to_dicts(items),
        "geojson": geojson(items),
    }
    out = run_dir / "detections.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[YOLO26x] Режим {mode} | Найдено объектов: {len(items)} | "
          f"Инференс: {detector.elapsed_ms:.0f} мс | GSD {report['camera']['gsd_mm_per_px']} мм/пикс")
    for item in items:
        print(f"  #{item.id:02d} {item.class_name:<14} X={item.x_m:+.2f} м  Y={item.y_m:+.2f} м  "
              f"conf={item.confidence:.2f}  кадров={item.observations}")
    print(f"Готово: {out}, {run_dir / 'annotated_map.jpg'}, {run_dir / 'room_map.jpg'}")
    return out


def latest_run(received: Path) -> Path:
    runs = sorted(p for p in received.iterdir() if p.is_dir() and (p / "run.json").is_file())
    if not runs:
        raise SystemExit(f"В {received} нет вылетов")
    return runs[-1]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Детекция мусора YOLO26x по вылету pioneer_kit (mosaic / frames)")
    p.add_argument("run_dir", type=Path, nargs="?",
                   help="Папка вылета received/<run>. Если не указана — последний вылет в --received")
    p.add_argument("--received", type=Path, default=ROOT / "pioneer_kit" / "received")
    p.add_argument("--weights", default="yolo26n.pt",
                   help="yolo26x.pt / best.pt / папка *_int8_openvino_model")
    p.add_argument("--device", default="auto", help="auto, cpu, 0 (CUDA), mps, intel:npu, intel:gpu")
    p.add_argument("--mode", choices=("auto", "mosaic", "frames"), default="auto")
    p.add_argument("--conf", type=float, default=0.30)
    p.add_argument("--imgsz", type=int, default=640, help="Размер входа сети (для OpenVINO = размер экспорта)")
    p.add_argument("--tile", type=int, default=640, help="Размер тайла, 0 = без тайлов")
    p.add_argument("--overlap", type=float, default=0.2, help="Перекрытие тайлов")
    p.add_argument("--classes", default="", help="Оставить только эти классы, через запятую")
    p.add_argument("--all-classes", action="store_true", help="Не фильтровать классы COCO-модели")
    p.add_argument("--merge-radius", type=float, default=0.25, help="Радиус слияния повторов, м")
    p.add_argument("--fov", type=float, default=70.0, help="Горизонтальный FOV, если нет --camera-profile")
    p.add_argument("--camera-profile", type=Path, help="camera_profile.json из camera_calib.py")
    p.add_argument("--gimbal", type=float, default=-80.0, help="Угол подвеса при съёмке (board.py: -80)")
    p.add_argument("--forward-deg", type=float, default=90.0,
                   help="Куда смотрит верх кадра в осях комнаты (90 = +Y)")
    p.add_argument("--altitude", type=float, default=2.0, help="Высота съёмки, если нет в run.json")
    p.add_argument("--altitude-override", action="store_true", help="Всегда использовать --altitude")
    return p


def main() -> None:
    args = build_parser().parse_args()
    run_dir = args.run_dir or latest_run(args.received)
    detect_run(run_dir, args)


if __name__ == "__main__":
    main()
