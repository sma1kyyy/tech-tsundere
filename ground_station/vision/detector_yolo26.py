"""
Модуль детекции, дообучения и экспорта на базе Ultralytics YOLO26x.
Команда «Цундере» — кейс «Обнаружение и картографирование мусора» (tech-tsundere).

Почему YOLO26x:
- 55.7M параметров, 193.9 GFLOPs (640x640), точность 57.5 mAP50-95 (COCO)
- NMS-free & DFL-free, оптимизатор MuSGD
- STAL (Small-Target-Aware Label Assignment) -> максимальная точность на мелком мусоре с 2.5 м
- Запускается на наземном ПК/GPU (после передачи кадров с дрона); при необходимости поддерживает лёгкий бортовой профиль yolo26n.pt
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import List

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ground_station.vision.local_models import COCO_PACKAGING, is_coco, load_model


@dataclass
class TrashDetection:
    class_id: int
    class_name: str
    confidence: float
    bbox_xyxy: List[float]  # [x1, y1, x2, y2] в пикселях кадра


class TrashDetectorYOLO26:
    def __init__(
        self,
        weights_path: str = "yolo26n.pt",
        conf_threshold: float = 0.30,
        device: str = "auto",
    ) -> None:
        self.weights_path = weights_path
        self.conf_threshold = conf_threshold
        self.device = device
        self.model = load_model(weights_path)

    def predict_image(self, image_path: str | Path) -> List[TrashDetection]:
        kwargs = {
            "source": str(image_path),
            "conf": self.conf_threshold,
            "imgsz": 640,
            "verbose": False,
        }
        if self.device != "auto":
            kwargs["device"] = self.device
        results = self.model.predict(**kwargs)
        detections: List[TrashDetection] = []
        if not results:
            return detections

        res = results[0]
        names = res.names
        for box in res.boxes:
            cls_id = int(box.cls[0].item())
            if is_coco(names) and names.get(cls_id) not in COCO_PACKAGING:
                continue
            conf = float(box.conf[0].item())
            xyxy = [float(v) for v in box.xyxy[0].tolist()]
            detections.append(
                TrashDetection(
                    class_id=cls_id,
                    class_name=str(names.get(cls_id, f"class_{cls_id}")),
                    confidence=round(conf, 4),
                    bbox_xyxy=xyxy,
                )
            )
        return detections

    def train_custom(
        self,
        data_yaml: str | Path,
        epochs: int = 50,
        imgsz: int = 640,
        batch: int = 16,
        project_dir: str = "runs/tech_tsundere",
    ) -> str:
        """Дообучение YOLO26x на собственном датасете с аугментацией под надирную съёмку."""
        train_res = self.model.train(
            data=str(data_yaml),
            epochs=epochs,
            imgsz=imgsz,
            batch=batch,
            degrees=180.0,   # В надире мусор может лежать под любым углом (360°)
            flipud=0.5,      # Вертикальный флип допустим для вида сверху
            fliplr=0.5,
            scale=0.35,      # Имитация колебаний высоты 1.5–2.5 м
            hsv_v=0.35,      # Устойчивость к изменению освещения в зале
            project=project_dir,
            name="yolo26x_trash",
        )
        return str(train_res.save_dir)

    def export_for_edge(self, fmt: str = "openvino", int8: bool = True) -> str:
        """Экспорт в OpenVINO INT8 (для Intel NPU) или ONNX (opset=19)."""
        if fmt == "openvino":
            exported = self.model.export(format="openvino", int8=int8)
        else:
            exported = self.model.export(format=fmt, opset=19, simplify=True)
        return str(exported)


def main() -> None:
    parser = argparse.ArgumentParser(description="Детекция / обучение / экспорт YOLO26x")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_pred = sub.add_parser("predict", help="Инференс на одном фото")
    p_pred.add_argument("--weights", default="yolo26n.pt")
    p_pred.add_argument("--device", default="auto", help="Например: intel:npu, cpu, 0")
    p_pred.add_argument("--source", required=True)
    p_pred.add_argument("--conf", type=float, default=0.30)

    p_train = sub.add_parser("train", help="Дообучение YOLO26x на собранном датасете")
    p_train.add_argument("--weights", default="yolo26x.pt")
    p_train.add_argument("--data", required=True)
    p_train.add_argument("--epochs", type=int, default=50)

    p_exp = sub.add_parser("export", help="Экспорт в OpenVINO INT8 (Intel NPU) или ONNX")
    p_exp.add_argument("--weights", default="yolo26x.pt")
    p_exp.add_argument("--format", default="openvino", choices=("openvino", "onnx"))
    p_exp.add_argument("--no-int8", action="store_true")

    args = parser.parse_args()
    device = getattr(args, "device", "auto")
    detector = TrashDetectorYOLO26(args.weights, conf_threshold=getattr(args, "conf", 0.30), device=device)

    if args.cmd == "predict":
        dets = detector.predict_image(args.source)
        for d in dets:
            print(f"  [{d.class_name}] conf={d.confidence:.2f} bbox={[round(x, 1) for x in d.bbox_xyxy]}")
    elif args.cmd == "train":
        out = detector.train_custom(args.data, epochs=args.epochs)
        print(f"[OK] Обучение завершено: {out}")
    elif args.cmd == "export":
        path = detector.export_for_edge(args.format, int8=not args.no_int8)
        print(f"[OK] Экспортировано ({args.format}): {path}")


if __name__ == "__main__":
    main()
