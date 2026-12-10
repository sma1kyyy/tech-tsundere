from pathlib import Path
import cv2
import numpy as np
from ultralytics import YOLO




  

IMGS = [
    "IMG_20261209_160054_412.jpg",
    "IMG_20261209_160058_610.jpg",
]

SOURCE = "IMG_20261209_124620_375.jpg"
OUTPUT_DIR = Path("overlays")
OUT_NAME = None           # например "map_layer.jpg"; если None — возьмёт имя исходника
JPG_QUALITY = 95          # 1..100

VIDEO_EXTS = {
    ".mp4", ".avi", ".mov", ".mkv", ".webm",
    ".wmv", ".flv", ".m4v", ".mpeg", ".mpg", ".ts",
}

IMAGE_EXTS = {
    ".jpg", ".jpeg", ".png", ".webp",
    ".bmp", ".tif", ".tiff", ".gif",
}

def list_photo_names(folder: str | Path) -> list[str]:
    root = Path(folder)
    if not root.is_dir():
        raise NotADirectoryError(f"Папка не найдена: {root}")
    return sorted(
        p.name
        for p in root.iterdir()
        if p.is_file() and p.suffix.lower() in IMAGE_EXTS
    )

def is_video_source(source) -> bool:
    if isinstance(source, int):
        return True
    s = str(source).strip().lower()
    if s.isdigit() or s.startswith(("rtsp://", "rtsps://", "rtmp://", "http://", "https://")):
        return True
    return Path(s).suffix in VIDEO_EXTS

def imread_unicode(path: Path, flags: int = cv2.IMREAD_COLOR) -> np.ndarray | None:
    data = np.fromfile(str(path), dtype=np.uint8)
    return cv2.imdecode(data, flags) if data.size else None

def imwrite_jpg_unicode(path: Path, img: np.ndarray, quality: int = JPG_QUALITY) -> None:
    """Сохраняет картинку как JPG (3 канала, без альфы)."""
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    elif img.ndim == 3 and img.shape[2] == 4:
        img = img[:, :, :3]  # на всякий случай отрезаем альфу, если пришла
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, int(quality)])
    if not ok:
        raise RuntimeError(f"Не удалось закодировать JPG: {path}")
    buf.tofile(str(path))

def load_jpg_canvas(out_path: Path, src_img: np.ndarray, width: int, height: int) -> np.ndarray:
    """JPG-холст: если готовый оверлей уже есть и совпадает по размеру —
    дорисовываем на нём (накопление). Иначе берём исходное фото как фон."""
    if out_path.exists():
        existing = imread_unicode(out_path, cv2.IMREAD_COLOR)
        if existing is not None and existing.shape[1] == width and existing.shape[0] == height:
            return existing
    return src_img.copy()

def main() -> None:
    if is_video_source(SOURCE):
        return

    src_path = Path(SOURCE)
    src_img = imread_unicode(src_path, cv2.IMREAD_COLOR)
    if src_img is None:
        raise FileNotFoundError(f"Не удалось прочитать фото: {src_path}")

    height, width = src_img.shape[:2]

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    target_stem = Path(OUT_NAME).stem if OUT_NAME else src_path.stem
    out_path = OUTPUT_DIR / f"{target_stem}.jpg"  # <-- JPG

    canvas = load_jpg_canvas(out_path, src_img, width, height)
    model = YOLO("best_int8_openvino_model", task="detect")

    for r in model.predict(
        source=str(src_path),
        stream=True,
        verbose=False,
        show=False,
        device="intel:npu",
        imgsz=640,
    ):
        items = []
        for box in r.boxes:
            cls_id = int(box.cls[0])
            x1, y1, x2, y2 = [round(v, 1) for v in box.xyxy[0].tolist()]
            items.append({
                "label": r.names[cls_id],
                "conf": round(float(box.conf[0]), 2),
                "xyxy": [x1, y1, x2, y2],
            })

            pt1 = (max(0, min(width - 1, int(round(x1)))), max(0, min(height - 1, int(round(y1)))))
            pt2 = (max(0, min(width - 1, int(round(x2)))), max(0, min(height - 1, int(round(y2)))))
            # JPG — без альфы, цвет BGR: (0, 255, 0) = зелёный
            cv2.rectangle(canvas, pt1, pt2, (0, 255, 0), thickness=2)

        if items:
            print(items)

        ms = r.speed["preprocess"] + r.speed["inference"] + r.speed["postprocess"]
        print(f"{ms:.1f} ms ({1000 / max(ms, 1e-6):.1f} max FPS)")

    imwrite_jpg_unicode(out_path, canvas)

if __name__ == "__main__":
    IMGS = list_photo_names("Data")
    for i in range(len(IMGS)):
        SOURCE = IMGS[i]
        main()