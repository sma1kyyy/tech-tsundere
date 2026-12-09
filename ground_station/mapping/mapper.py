"""
Картографический движок: проекция детекций в локальные метры (X, Y),
пространственная дедупликация (Spatial NMS) и генерация карты с иконками-кропами мусора.
Команда «Цундере» — кейс «Обнаружение и картографирование мусора» (tech-tsundere).
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Tuple


@dataclass
class RawDetectionRecord:
    frame_id: int
    frame_x_m: float
    frame_y_m: float
    frame_z_m: float
    yaw_deg: float
    class_name: str
    confidence: float
    bbox_xyxy: List[float]
    image_width: int
    image_height: int
    crop_path: str = ""


@dataclass
class MappedTrashItem:
    item_id: int
    class_name: str
    x_m: float
    y_m: float
    confidence: float
    observations: int
    best_crop_path: str


def pixel_to_world_xy(
    u_px: float,
    v_px: float,
    img_w: int,
    img_h: int,
    drone_x_m: float,
    drone_y_m: float,
    altitude_m: float,
    yaw_deg: float,
    fov_h_deg: float = 70.0,
) -> Tuple[float, float]:
    """Переводит пиксель (u, v) надирного кадра в глобальные координаты полигона (X, Y) в метрах."""
    fx = img_w / (2.0 * math.tan(math.radians(fov_h_deg / 2.0)))
    dx_cam = ((u_px - img_w / 2.0) / fx) * altitude_m
    dy_cam = -((v_px - img_h / 2.0) / fx) * altitude_m

    rad = math.radians(yaw_deg)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    world_x = drone_x_m + dx_cam * cos_a - dy_cam * sin_a
    world_y = drone_y_m + dx_cam * sin_a + dy_cam * cos_a
    return round(world_x, 3), round(world_y, 3)


def spatial_deduplicate(
    records: List[RawDetectionRecord],
    merge_radius_m: float = 0.25,
    fov_h_deg: float = 70.0,
) -> List[MappedTrashItem]:
    """
    Объединяет повторные детекции одного и того же объекта на перекрывающихся кадрах.
    Для каждого кластера усредняет (X, Y) и выбирает кроп с максимальной уверенностью
    и минимальным удалением от центра кадра (наименьшая дисторсия).
    """
    projected = []
    for rec in records:
        x1, y1, x2, y2 = rec.bbox_xyxy
        u_c = (x1 + x2) / 2.0
        v_c = (y1 + y2) / 2.0
        wx, wy = pixel_to_world_xy(
            u_c, v_c,
            rec.image_width, rec.image_height,
            rec.frame_x_m, rec.frame_y_m, rec.frame_z_m,
            rec.yaw_deg, fov_h_deg,
        )
        # Штраф за близость к краю кадра (0 в центре, 1 в углу)
        dist_from_center = math.hypot(
            (u_c - rec.image_width / 2.0) / (rec.image_width / 2.0),
            (v_c - rec.image_height / 2.0) / (rec.image_height / 2.0),
        )
        quality_score = rec.confidence * (1.0 - 0.25 * min(dist_from_center, 1.0))
        projected.append((rec, wx, wy, quality_score))

    clusters: List[List[Tuple[RawDetectionRecord, float, float, float]]] = []
    for entry in sorted(projected, key=lambda item: item[3], reverse=True):
        rec, wx, wy, _ = entry
        matched = False
        for cluster in clusters:
            c_rec = cluster[0][0]
            cx = sum(p[1] for p in cluster) / len(cluster)
            cy = sum(p[2] for p in cluster) / len(cluster)
            if c_rec.class_name == rec.class_name and math.hypot(wx - cx, wy - cy) <= merge_radius_m:
                cluster.append(entry)
                matched = True
                break
        if not matched:
            clusters.append([entry])

    mapped: List[MappedTrashItem] = []
    for idx, cluster in enumerate(clusters, start=1):
        avg_x = round(sum(p[1] for p in cluster) / len(cluster), 3)
        avg_y = round(sum(p[2] for p in cluster) / len(cluster), 3)
        best = max(cluster, key=lambda p: p[3])
        mapped.append(
            MappedTrashItem(
                item_id=idx,
                class_name=best[0].class_name,
                x_m=avg_x,
                y_m=avg_y,
                confidence=round(best[0].confidence, 3),
                observations=len(cluster),
                best_crop_path=best[0].crop_path,
            )
        )
    return mapped


def export_map_report(items: List[MappedTrashItem], out_path: Path) -> Dict:
    """Сохраняет итоговый реестр находок в JSON + GeoJSON-совместимом формате."""
    payload = {
        "project": "tech-tsundere (Команда Цундере)",
        "total_unique_objects": len(items),
        "items": [asdict(i) for i in items],
        "geojson": {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [i.x_m, i.y_m]},
                    "properties": {
                        "id": i.item_id,
                        "class": i.class_name,
                        "confidence": i.confidence,
                        "observations": i.observations,
                        "icon_crop": i.best_crop_path,
                    },
                }
                for i in items
            ],
        },
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload
