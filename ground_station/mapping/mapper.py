"""
Геометрия камеры и картографирование: пиксель -> координаты комнаты (X, Y) в метрах,
пространственная дедупликация (Spatial NMS) и экспорт GeoJSON.
Команда «Цундере» — кейс «Обнаружение и картографирование мусора» (tech-tsundere).

Модель камеры (pinhole, без учёта дисторсии):
- Камера на высоте h над полом, наклонена вниз на угол pitch (gimbal -80° -> pitch 80°;
  -90° = строго в надир). Верх кадра смотрит «вперёд» по курсу дрона.
- Луч через пиксель (u, v) пересекается с плоскостью пола:
      a = (u - cx) / fx,  b = (v - cy) / fy
      t = h / (b*cos(p) + sin(p))
      вперёд  = t * (cos(p) - b*sin(p))
      вправо  = t * a
- Оси дрона переводятся в оси комнаты углом forward_deg — направление «вперёд»
  камеры, отсчитанное против часовой стрелки от оси +X комнаты.
  По умолчанию forward_deg = 90: «вправо по кадру» = +X, «вверх по кадру» = +Y.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple


@dataclass
class CameraModel:
    width: int
    height: int
    fx: float
    fy: float
    cx: float
    cy: float
    gimbal_deg: float = -80.0
    forward_deg: float = 90.0
    dist_coeffs: Tuple[float, ...] = ()

    @classmethod
    def from_fov(cls, width: int, height: int, fov_h_deg: float = 70.0,
                 gimbal_deg: float = -80.0, forward_deg: float = 90.0) -> "CameraModel":
        fx = width / (2.0 * math.tan(math.radians(fov_h_deg / 2.0)))
        return cls(width, height, fx, fx, width / 2.0, height / 2.0, gimbal_deg, forward_deg)

    @classmethod
    def from_profile(cls, profile_path: Path, width: int, height: int,
                     gimbal_deg: float = -80.0, forward_deg: float = 90.0) -> "CameraModel":
        """Загружает camera_profile.json (camera_calib.py) с сохранением квадратного пикселя."""
        p = json.loads(Path(profile_path).read_text(encoding="utf-8"))
        sx = width / float(p["image_width"])
        same_aspect = abs((width / float(height)) - (float(p["image_width"]) / float(p["image_height"]))) < 0.03
        dist = tuple(float(v) for v in (p.get("dist_coeffs") or ())) if same_aspect else ()
        return cls(width, height, p["fx"] * sx, p["fy"] * sx, width / 2.0, height / 2.0,
                   gimbal_deg, forward_deg, dist)

    @property
    def pitch_rad(self) -> float:
        # На Пионере Мини 2: -80° (или -90° для нижней OPT) = строго вниз (90° депрессии),
        # 0° = 10° ниже горизонта, +10° = строго горизонт (0°), +30° = 20° выше горизонта.
        # Документация Геоскан: 0 = 10° ниже горизонта, +10 = горизонт, -80 = строго вниз (надир).
        # Нижняя фиксированная камера OPT передаётся как gimbal_deg = -90 (тоже надир).
        dep_deg = max(-45.0, min(90.0, 10.0 - self.gimbal_deg))
        return math.radians(dep_deg)

    def _normalized_ray(self, u: float, v: float) -> Tuple[float, float]:
        if self.dist_coeffs and any(abs(c) > 1e-12 for c in self.dist_coeffs):
            import cv2
            import numpy as np

            mtx = np.array([[self.fx, 0.0, self.cx], [0.0, self.fy, self.cy], [0.0, 0.0, 1.0]], dtype=np.float64)
            dist = np.array(self.dist_coeffs, dtype=np.float64)
            pts = np.array([[[float(u), float(v)]]], dtype=np.float64)
            undist = cv2.undistortPoints(pts, mtx, dist)
            return float(undist[0, 0, 0]), float(undist[0, 0, 1])
        return (u - self.cx) / self.fx, (v - self.cy) / self.fy

    def pixel_to_offset(self, u: float, v: float, altitude_m: float,
                        max_slant_m: float = 6.0) -> Optional[Tuple[float, float]]:
        """Смещение точки пола (вперёд, вправо) в метрах относительно точки под камерой."""
        a, b = self._normalized_ray(u, v)
        p = self.pitch_rad
        denom = b * math.cos(p) + math.sin(p)
        if denom <= 0.06:
            return None  # Луч выше или слишком близко к горизонту — не пересекает пол клетки.
        t = altitude_m / denom
        fwd_m = t * (math.cos(p) - b * math.sin(p))
        right_m = t * a
        if math.hypot(fwd_m, right_m) > max_slant_m:
            return None
        return fwd_m, right_m

    def offset_to_room(self, forward_m: float, right_m: float) -> Tuple[float, float]:
        phi = math.radians(self.forward_deg)
        x = forward_m * math.cos(phi) + right_m * math.sin(phi)
        y = forward_m * math.sin(phi) - right_m * math.cos(phi)
        return x, y

    def pixel_to_room(self, u: float, v: float, drone_x_m: float, drone_y_m: float,
                      altitude_m: float) -> Optional[Tuple[float, float]]:
        off = self.pixel_to_offset(u, v, altitude_m)
        if off is None:
            return None
        dx, dy = self.offset_to_room(*off)
        return round(drone_x_m + dx, 3), round(drone_y_m + dy, 3)

    def gsd_m_per_px(self, altitude_m: float) -> float:
        """Размер пикселя на полу в центре кадра (м/пикс)."""
        s = math.sin(self.pitch_rad)
        if s <= 0.08:
            return 0.0
        return altitude_m / (self.fx * s)


@dataclass
class Observation:
    """Одна детекция в одном кадре, уже переведённая в координаты комнаты."""
    class_name: str
    confidence: float
    x_m: float
    y_m: float
    source: str                  # Имя кадра / mosaic.jpg
    bbox_px: List[int]
    quality: float               # Уверенность с поправкой на удалённость от центра кадра
    crop_path: str = ""


@dataclass
class MappedTrashItem:
    id: int
    class_name: str
    x_m: float
    y_m: float
    confidence: float
    observations: int
    source: str
    bbox_px: List[int]
    crop_icon: str
    sources: List[str] = field(default_factory=list)


def center_quality(confidence: float, u: float, v: float, width: int, height: int) -> float:
    """Чем ближе объект к центру кадра, тем меньше искажения — такой кроп лучше для иконки."""
    d = math.hypot((u - width / 2.0) / (width / 2.0), (v - height / 2.0) / (height / 2.0))
    return confidence * (1.0 - 0.25 * min(d, 1.0))


def spatial_deduplicate(observations: Sequence[Observation],
                        merge_radius_m: float = 0.25) -> List[MappedTrashItem]:
    """
    Объединяет повторные детекции одного объекта с перекрывающихся кадров.
    Детекции одного класса ближе merge_radius_m сливаются в одну запись; координаты
    усредняются с весом quality, иконкой становится кроп с максимальным quality.
    """
    clusters: List[List[Observation]] = []
    for obs in sorted(observations, key=lambda o: o.quality, reverse=True):
        for cluster in clusters:
            if cluster[0].class_name != obs.class_name:
                continue
            w = sum(o.quality for o in cluster)
            cx = sum(o.x_m * o.quality for o in cluster) / w
            cy = sum(o.y_m * o.quality for o in cluster) / w
            if math.hypot(obs.x_m - cx, obs.y_m - cy) <= merge_radius_m:
                cluster.append(obs)
                break
        else:
            clusters.append([obs])

    items: List[MappedTrashItem] = []
    for idx, cluster in enumerate(clusters, start=1):
        w = sum(o.quality for o in cluster) or 1.0
        best = cluster[0]
        items.append(MappedTrashItem(
            id=idx,
            class_name=best.class_name,
            x_m=round(sum(o.x_m * o.quality for o in cluster) / w, 3),
            y_m=round(sum(o.y_m * o.quality for o in cluster) / w, 3),
            confidence=round(max(o.confidence for o in cluster), 4),
            observations=len(cluster),
            source=best.source,
            bbox_px=best.bbox_px,
            crop_icon=best.crop_path,
            sources=sorted({o.source for o in cluster}),
        ))
    return items


def geojson(items: Sequence[MappedTrashItem]) -> Dict:
    """Unlocated GeoJSON features retain measured room coordinates in properties."""
    return {
        "type": "FeatureCollection",
        "crs_note": "Local metres in properties. Geographic geometry requires a surveyed origin and orientation.",
        "features": [
            {
                "type": "Feature",
                "geometry": None,
                "properties": {
                    "id": i.id, "class": i.class_name, "confidence": i.confidence,
                    "x_m": i.x_m, "y_m": i.y_m,
                    "observations": i.observations, "icon_crop": i.crop_icon,
                },
            }
            for i in items
        ],
    }


def items_to_dicts(items: Sequence[MappedTrashItem]) -> List[Dict]:
    out = []
    for i in items:
        d = asdict(i)
        d["coords_room_m"] = {"x": i.x_m, "y": i.y_m}
        out.append(d)
    return out
