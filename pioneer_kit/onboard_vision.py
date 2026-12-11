"""Offline, onboard OPT-camera detection and local-coordinate mapping.

No network calls are made by this module. A calibrated camera and a model file
must already exist on the aircraft. The resulting map uses the autopilot's
local FLU frame in metres; it is not a geographic WGS84 map or a terrain mesh.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import threading
import time
from typing import Any, Callable, Optional


@dataclass(frozen=True)
class NadirCalibration:
    width: int
    height: int
    fx: float
    fy: float
    cx: float
    cy: float
    # Image orientation must be measured on the real OPT camera.
    forward_sign: int
    right_sign: int
    yaw_offset_deg: float = 0.0
    camera_forward_m: float = 0.0
    camera_right_m: float = 0.0
    dist_coeffs: tuple[float, ...] = ()

    @classmethod
    def load(cls, path: str | Path) -> "NadirCalibration":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        required = ("image_width", "image_height", "fx", "fy", "cx", "cy",
                    "forward_sign", "right_sign")
        missing = [key for key in required if key not in data]
        if missing:
            raise ValueError(f"OPT calibration missing: {', '.join(missing)}")
        cal = cls(
            width=int(data["image_width"]), height=int(data["image_height"]),
            fx=float(data["fx"]), fy=float(data["fy"]),
            cx=float(data["cx"]), cy=float(data["cy"]),
            forward_sign=int(data["forward_sign"]), right_sign=int(data["right_sign"]),
            yaw_offset_deg=float(data.get("yaw_offset_deg", 0.0)),
            camera_forward_m=float(data.get("camera_forward_m", 0.0)),
            camera_right_m=float(data.get("camera_right_m", 0.0)),
            dist_coeffs=tuple(float(v) for v in data.get("dist_coeffs", ())),
        )
        vals = (cal.fx, cal.fy, cal.cx, cal.cy, cal.yaw_offset_deg,
                cal.camera_forward_m, cal.camera_right_m, *cal.dist_coeffs)
        if (cal.width <= 0 or cal.height <= 0 or cal.fx <= 0 or cal.fy <= 0
                or not all(math.isfinite(v) for v in vals)
                or cal.forward_sign not in (-1, 1) or cal.right_sign not in (-1, 1)):
            raise ValueError("Invalid OPT camera calibration")
        return cal

    def project(self, u: float, v: float, pose: dict[str, Any],
                frame_width: int, frame_height: int, *,
                captured_at: Optional[float] = None) -> Optional[tuple[float, float]]:
        """Project one ground pixel into the autopilot local FLU frame."""
        try:
            position = pose["position"]
            x, y = float(position[0]), float(position[1])
            yaw = float(pose["yaw_deg"]) + self.yaw_offset_deg
            altitude = float(pose["dist_m"])
            age = (time.time() if captured_at is None else captured_at) - float(pose["time"])
        except (KeyError, IndexError, TypeError, ValueError):
            return None
        if (str(pose.get("nav_status")) != "OK" or str(pose.get("fly_state")) != "IN_SKY"
                or not all(math.isfinite(n) for n in (x, y, yaw, altitude, age))
                or age < -0.5 or age > 0.75 or not 0.06 <= altitude <= 4.0
                or frame_width <= 0 or frame_height <= 0):
            return None
        sx = frame_width / self.width
        sy = frame_height / self.height
        if self.dist_coeffs and any(abs(v) > 1e-12 for v in self.dist_coeffs):
            import cv2
            import numpy as np
            matrix = np.array([[self.fx * sx, 0.0, self.cx * sx],
                               [0.0, self.fy * sy, self.cy * sy],
                               [0.0, 0.0, 1.0]], dtype=np.float64)
            xy = cv2.undistortPoints(np.array([[[u, v]]], dtype=np.float64), matrix,
                                     np.array(self.dist_coeffs, dtype=np.float64))[0, 0]
            norm_right, norm_forward = float(xy[0]), float(xy[1])
        else:
            norm_right = (u - self.cx * sx) / (self.fx * sx)
            norm_forward = (v - self.cy * sy) / (self.fy * sy)
        right = self.right_sign * norm_right * altitude + self.camera_right_m
        forward = self.forward_sign * norm_forward * altitude + self.camera_forward_m
        rad = math.radians(yaw)
        return (round(x + forward * math.cos(rad) + right * math.sin(rad), 3),
                round(y + forward * math.sin(rad) - right * math.cos(rad), 3))


class OnboardVision:
    """Processes the latest OPT frame at a bounded rate, independently of flight."""

    def __init__(self, weights: str | Path, calibration: NadirCalibration,
                 output_dir: str | Path,
                 frame_source: Callable[[int, float], tuple[Optional[bytes], int, dict[str, Any]]],
                 *, device: str = "auto",
                 interval_s: float = 0.7, confidence: float = 0.35,
                 model: Any = None, decoder: Optional[Callable[[bytes], Any]] = None) -> None:
        self.weights = Path(weights).expanduser().resolve()
        if not self.weights.exists():
            raise FileNotFoundError(f"Onboard model is missing: {self.weights}")
        if not self.weights.is_file() and not self.weights.is_dir():
            raise ValueError("Onboard model must be a file or model directory")
        if not 0.2 <= interval_s <= 10.0 or not 0 < confidence <= 1:
            raise ValueError("Invalid vision interval or confidence")
        self.calibration = calibration
        self.output_dir = Path(output_dir).expanduser().resolve()
        self._root_output_dir = self.output_dir
        self.frame_source = frame_source
        self.device = device
        self.interval_s = interval_s
        self.confidence = confidence
        self._model = model
        self._decoder = decoder
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._items: list[dict[str, Any]] = []
        self._frames = 0
        self._last_error = ""
        self._last_frame_at: Optional[str] = None
        self._started_at = datetime.now(timezone.utc).isoformat()

    def start(self) -> None:
        if self._thread is not None:
            return
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._thread = threading.Thread(target=self._run, name="onboard-opt-yolo", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    def begin_sortie(self) -> None:
        """Keep separate local coordinate origins and maps for each takeoff."""
        run = datetime.now(timezone.utc).strftime("sortie_%Y%m%d_%H%M%S_%f")
        with self._lock:
            self._items = []
            self._frames = 0
            self._last_error = ""
            self._last_frame_at = None
            self._started_at = datetime.now(timezone.utc).isoformat()
            self.output_dir = self._root_output_dir / run
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {"enabled": True, "running": bool(self._thread and self._thread.is_alive()),
                    "frames": self._frames, "items": len(self._items),
                    "last_frame_at": self._last_frame_at, "error": self._last_error,
                    "coordinate_frame": "autopilot_local_flu_m", "model": self.weights.name,
                    "run": self.output_dir.name}

    def build_map_payload(self, *, as_geojson: bool = False) -> dict[str, Any]:
        with self._lock:
            items = [dict(item) for item in self._items]
            started_at = self._started_at
            run = self.output_dir.name
        metadata = {"coordinate_frame": "autopilot_local_flu_m",
                    "georeferenced": False, "terrain_3d": False, "units": "m",
                    "origin": "autopilot local origin", "started_at": started_at, "run": run}
        if not as_geojson:
            return {"metadata": metadata, "items": items}

        return {"type": "FeatureCollection", "metadata": metadata,
                "features": [{"type": "Feature", "id": item["id"], "geometry": None,
                              "properties": item} for item in items]}

    def _load_model(self) -> Any:
        if self._model is None:
            from ultralytics import YOLO
            self._model = YOLO(str(self.weights), task="detect")
        return self._model

    def _decode(self, jpg: bytes) -> Any:
        if self._decoder is not None:
            return self._decoder(jpg)
        import cv2
        import numpy as np
        return cv2.imdecode(np.frombuffer(jpg, dtype=np.uint8), cv2.IMREAD_COLOR)

    def process(self, jpg: bytes, pose: dict[str, Any]) -> int:
        """Process one frame; callable directly for hardware-free integration tests."""
        captured_at = float(pose.get("captured_at", time.time()))
        with self._lock:
            output_dir = self.output_dir
        frame = self._decode(jpg)
        if frame is None:
            raise ValueError("Cannot decode OPT frame")
        height, width = frame.shape[:2]
        if self.calibration.project(width / 2, height / 2, pose, width, height, captured_at=captured_at) is None:
            raise ValueError("Fresh position and altitude are required; mapping paused")
        kwargs = {"source": frame, "conf": self.confidence, "imgsz": 640, "verbose": False}
        if self.device != "auto":
            kwargs["device"] = self.device
        results = self._load_model().predict(**kwargs)
        observations = []
        if results:
            result = results[0]
            for box in result.boxes:
                cls_id = int(box.cls[0].item())
                class_name = str(result.names.get(cls_id, f"class_{cls_id}"))
                conf = float(box.conf[0].item())
                x1, y1, x2, y2 = (float(v) for v in box.xyxy[0].tolist())
                xy = self.calibration.project((x1 + x2) / 2, (y1 + y2) / 2,
                                              pose, width, height, captured_at=captured_at)
                if xy is None or not 0 <= x1 < x2 <= width or not 0 <= y1 < y2 <= height:
                    continue
                observations.append((class_name, conf, *xy))

        with self._lock:
            if output_dir != self.output_dir:
                return 0
            for observation in observations:
                self._merge(*observation)
            self._frames += 1
            self._last_frame_at = datetime.now(timezone.utc).isoformat()
            self._last_error = ""
            if observations:
                self._persist()
        return len(observations)

    def _merge(self, class_name: str, conf: float, x: float, y: float) -> None:
        for item in self._items:
            if item["class"] == class_name and math.hypot(item["x_m"] - x, item["y_m"] - y) <= 0.30:
                n = item["observations"]
                item["x_m"] = round((item["x_m"] * n + x) / (n + 1), 3)
                item["y_m"] = round((item["y_m"] * n + y) / (n + 1), 3)
                item["observations"] = n + 1
                item["confidence"] = max(item["confidence"], round(conf, 4))
                return
        self._items.append({"id": len(self._items) + 1, "class": class_name,
                            "confidence": round(conf, 4), "x_m": x, "y_m": y,
                            "observations": 1})

    def _persist(self) -> None:
        with self._lock:
            output_dir = self.output_dir
        output_dir.mkdir(parents=True, exist_ok=True)
        target = output_dir / "detections.local.json"
        temp = output_dir / f".{target.name}.{os.getpid()}.tmp"
        temp.write_text(json.dumps(self.build_map_payload(), ensure_ascii=False), encoding="utf-8")
        os.replace(temp, target)

    def _run(self) -> None:
        seq = -1
        last_processed = 0.0
        while not self._stop.is_set():
            try:
                jpg, frame_sequence, pose = self.frame_source(seq, 0.5)
                if frame_sequence == seq:
                    continue
                seq = frame_sequence
                if jpg is None or time.monotonic() - last_processed < self.interval_s:
                    continue
                if pose.get("fly_state") != "IN_SKY":
                    continue
                last_processed = time.monotonic()
                self.process(jpg, pose)
            except Exception as exc:
                with self._lock:
                    self._last_error = f"{type(exc).__name__}: {exc}"
                self._stop.wait(1.0)
