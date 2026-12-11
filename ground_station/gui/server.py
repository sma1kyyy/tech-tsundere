"""
Веб-сервис V3 управления БПЛА «Геоскан Пионер Мини 2», двухкамерным видеопотоком (MAIN + OPT),
асинхронным детектором Ultralytics YOLO26, облачным ретранслятором Tailscale и 3D-симулятором.
Команда «Цундере» — tech-tsundere.

Вкладки интерфейса (ground_station/gui/ui_template.py):
  1. Подключение и Облако — Wi-Fi радар дронов, SSH-деплой v3-dualcam-softland, Tailscale Relay, 3D-симулятор
  2. Полёт · 2 Камеры · Live YOLO26 — Split/PiP MAIN + OPT (-90° Надир), сервоподвес, 2D радар клетки 3×3 м
  3. Карта мусора · Архив — Сшивка ортофотоплана (stitch.py), инференс YOLO26x, Spatial NMS, GeoJSON/CSV
  4. Калибровка · Датасет ИИ — Калькулятор GSD и пятна покрытия двух камер, студия нарезки резких кадров

Запуск:
    ./.venv/bin/python ground_station/gui/server.py --host 0.0.0.0 --port 8080
    ./.venv/bin/python ground_station/gui/server.py --host 0.0.0.0 --port 8080 --sim
"""

from __future__ import annotations

import argparse
import csv
import gzip
import inspect
import io
import json
import math
import mimetypes
from pathlib import Path
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ground_station.gui.live_bridge import (  # noqa: E402
    DroneBridge,
    connect_wifi_network,
    discover_public_urls,
    get_current_wifi_info,
    scan_wifi_networks,
)
from ground_station.gui.ui_template import HTML_PAGE  # noqa: E402  (legacy: /legacy)

WEB_DIR = Path(__file__).resolve().parent / "web"
from ground_station.mapping.mapper import CameraModel  # noqa: E402

DEFAULT_RECEIVED = ROOT / "pioneer_kit" / "received"

DEMO_RUN: Dict[str, Any] = {
    "run": "DEMO_PREVIEW",
    "is_demo": True,
    "mode": "mosaic",
    "model": "yolo26x_int8_openvino_model",
    "device": "intel:npu",
    "inference_ms_total": 184.0,
    "altitude_m": 2.0,
    "camera": {"gsd_mm_per_px": 1.6, "gimbal_deg": -80.0, "profile": "fov 70 deg"},
    "telemetry_summary": {"frames": 5, "battery_v": 8.4, "stage": "complete", "loop_closure_cm": 3.6},
    "images": {},
    "items": [
        {"id": 1, "class_name": "bottle", "x_m": -0.62, "y_m": -0.54, "confidence": 0.94, "observations": 3, "crop_icon": ""},
        {"id": 2, "class_name": "cup", "x_m": 0.58, "y_m": -0.49, "confidence": 0.91, "observations": 2, "crop_icon": ""},
        {"id": 3, "class_name": "handbag", "x_m": 0.64, "y_m": 0.61, "confidence": 0.88, "observations": 3, "crop_icon": ""},
    ],
}


# --------------------------------------------------------------------------- Archive & Telemetry Helpers
def summarize_telemetry(run_dir: Path) -> Dict[str, Any]:
    summary: Dict[str, Any] = {"frames": 0, "battery_v": None, "stage": "unknown", "loop_closure_cm": None}
    manifest_path = run_dir / "run.json"
    if manifest_path.is_file():
        try:
            m = json.loads(manifest_path.read_text(encoding="utf-8"))
            summary["frames"] = len(m.get("frames") or [])
            summary["stage"] = m.get("stage", "unknown")
            latest = m.get("latest") or {}
            batt = latest.get("battery")
            if batt and batt[0]:
                summary["battery_v"] = round(float(batt[0]), 2)
            elif latest.get("battery_v"):
                summary["battery_v"] = round(float(latest["battery_v"]), 2)
        except Exception:
            pass
    if not summary["frames"]:
        summary["frames"] = len(list(run_dir.glob("frame_*.jpg")))

    csv_path = run_dir / "telemetry.csv"
    if csv_path.is_file():
        try:
            pts = []
            with csv_path.open("r", encoding="utf-8") as fh:
                for row in csv.DictReader(fh):
                    if row.get("flight_state") == "IN_SKY" and row.get("x") and row.get("y"):
                        pts.append((float(row["x"]), float(row["y"])))
            if len(pts) >= 2:
                summary["loop_closure_cm"] = round(
                    math.hypot(pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1]) * 100.0,
                    1,
                )
        except Exception:
            pass
    return summary


def list_runs(received_dir: Path) -> List[Dict[str, Any]]:
    if not received_dir.is_dir():
        return []
    runs: List[Dict[str, Any]] = []
    for p in sorted(received_dir.iterdir(), reverse=True):
        if not p.is_dir() or p.name == "live_session":
            continue
        has_mosaic = (
            (p / "mosaic.jpg").is_file()
            or (p / "floor_mosaic.jpg").is_file()
            or (p / "mosaic_telemetry.jpg").is_file()
        )
        has_artifacts = (
            (p / "run.json").is_file()
            or has_mosaic
            or (p / "detections.json").is_file()
            or any(p.glob("frame_*.jpg"))
        )
        if not has_artifacts:
            continue
        items_count = 0
        det_p = p / "detections.json"
        if det_p.is_file():
            try:
                items_count = len(json.loads(det_p.read_text(encoding="utf-8")).get("items") or [])
            except Exception:
                items_count = 0
        runs.append({
            "run": p.name,
            "has_mosaic": has_mosaic,
            "has_detections": det_p.is_file(),
            "has_3d": (p / "cage_3d.json").is_file(),
            "items_count": items_count,
            "telemetry": summarize_telemetry(p),
        })
    return runs


def load_run_payload(received_dir: Path, run_name: str) -> Optional[Dict[str, Any]]:
    if run_name == "DEMO_PREVIEW":
        return DEMO_RUN
    received_root = received_dir.resolve()
    run_dir = (received_root / run_name).resolve()
    if not run_dir.is_dir() or run_dir.parent != received_root:
        return None

    mosaic_file = (
        "mosaic.jpg" if (run_dir / "mosaic.jpg").is_file()
        else ("floor_mosaic.jpg" if (run_dir / "floor_mosaic.jpg").is_file()
              else ("mosaic_telemetry.jpg" if (run_dir / "mosaic_telemetry.jpg").is_file() else ""))
    )
    payload: Dict[str, Any] = {
        "run": run_name,
        "is_demo": False,
        "mode": "mosaic" if mosaic_file else "frames",
        "model": "не запускалась",
        "device": "—",
        "inference_ms_total": None,
        "altitude_m": 2.0,
        "camera": {"gsd_mm_per_px": None, "gimbal_deg": -80.0},
        "items": [],
        "telemetry_summary": summarize_telemetry(run_dir),
        "images": {},
    }
    image_mappings = (
        ("annotated", "annotated_map.jpg"),
        ("annotated_map", "annotated_map.jpg"),
        ("room_map", "room_map.jpg"),
        ("mosaic", mosaic_file or "mosaic.jpg"),
        ("floor_mosaic", "floor_mosaic.jpg"),
        ("frame1", "frame_001.jpg"),
        ("frame_001", "frame_001.jpg"),
        ("opt1", "opt_001.jpg"),
        ("opt_001", "opt_001.jpg"),
        ("wall_north", "wall_north.jpg"),
    )
    for key, fname in image_mappings:
        if (run_dir / fname).is_file():
            payload["images"][key] = f"/files/{run_name}/{fname}"

    det_path = run_dir / "detections.json"
    if det_path.is_file():
        try:
            det = json.loads(det_path.read_text(encoding="utf-8"))
            for k in ("mode", "model", "device", "inference_ms_total", "altitude_m", "camera", "items", "geojson"):
                if k in det:
                    payload[k] = det[k]
            # Приводим пути кропов к абсолютным HTTP URL /files/<run>/crops/...
            norm_items = []
            for item in payload.get("items") or []:
                if isinstance(item, dict):
                    it_copy = dict(item)
                    crop_ref = str(it_copy.get("crop_icon") or it_copy.get("crop_url") or "").strip()
                    if crop_ref and not crop_ref.startswith(("/", "http://", "https://")):
                        full_url = f"/files/{run_name}/{crop_ref.lstrip('/')}"
                        it_copy["crop_icon"] = full_url
                        it_copy["crop_url"] = full_url
                    norm_items.append(it_copy)
            payload["items"] = norm_items
        except Exception:
            pass
    return payload


# --------------------------------------------------------------------------- Export, Stitching & GSD Optics
def build_live_geojson(items: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    features = []
    for it in items:
        fwd = float(it.get("fwd_m", it.get("y_m", 0.0)) or 0.0)
        right = float(it.get("right_m", it.get("x_m", 0.0)) or 0.0)
        x_m = float(it.get("x_m", right) or 0.0)
        y_m = float(it.get("y_m", fwd) or 0.0)
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [round(x_m, 3), round(y_m, 3)]},
            "properties": {
                "id": it.get("id"),
                "class_name": it.get("class") or it.get("class_name") or "waste",
                "confidence": round(float(it.get("conf") or it.get("confidence") or 0.0), 3),
                "fwd_m": round(fwd, 3),
                "right_m": round(right, 3),
                "camera": it.get("camera") or it.get("source") or "main",
                "observations": int(it.get("observations") or 1),
                "crop_url": it.get("crop_url") or it.get("crop_icon") or "",
                "time": it.get("time") or "",
            },
        })
    return {
        "type": "FeatureCollection",
        "name": "tsundere_waste_map_live_session",
        "crs_note": "local nose-aligned cage frame, meters (x=right_m, y=fwd_m)",
        "features": features,
    }


def build_live_csv(items: Sequence[Dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "class_name", "confidence", "x_m", "y_m", "fwd_m", "right_m", "camera", "observations", "time"])
    for it in items:
        fwd = float(it.get("fwd_m", it.get("y_m", 0.0)) or 0.0)
        right = float(it.get("right_m", it.get("x_m", 0.0)) or 0.0)
        x_m = float(it.get("x_m", right) or 0.0)
        y_m = float(it.get("y_m", fwd) or 0.0)
        cls_name = str(it.get("class") or it.get("class_name") or "waste")
        conf = float(it.get("conf") or it.get("confidence") or 0.0)
        cam = str(it.get("camera") or it.get("source") or "main")
        obs = int(it.get("observations") or 1)
        writer.writerow([
            it.get("id", ""),
            cls_name,
            f"{conf:.3f}",
            f"{x_m:.3f}",
            f"{y_m:.3f}",
            f"{fwd:.3f}",
            f"{right:.3f}",
            cam,
            obs,
            it.get("time") or "",
        ])
    return buf.getvalue()


def _compute_single_camera_gsd(
    width: int,
    height: int,
    fov_h_deg: float,
    altitude_m: float,
    gimbal_deg: float,
) -> Dict[str, Any]:
    alt = max(0.20, float(altitude_m))
    cam = CameraModel.from_fov(width, height, fov_h_deg=fov_h_deg, gimbal_deg=gimbal_deg, forward_deg=90.0)
    gsd_m = cam.gsd_m_per_px(alt)
    gsd_mm = round(gsd_m * 1000.0, 2)

    p = cam.pitch_rad
    sin_p = math.sin(p)
    if sin_p <= 0.08:
        foot_w = 0.0
        foot_l = 0.0
    else:
        fov_h_rad = math.radians(fov_h_deg)
        fov_v_rad = 2.0 * math.atan(height / (2.0 * cam.fx))
        slant_m = alt / sin_p
        foot_w = round(2.0 * slant_m * math.tan(fov_h_rad / 2.0), 3)
        half_v = fov_v_rad / 2.0
        if (p + half_v) < (math.pi / 2.0):
            near_m = alt / math.tan(min(math.radians(89.5), p + half_v))
        else:
            near_m = -alt * math.tan(p + half_v - (math.pi / 2.0))
        far_m = alt / math.tan(max(math.radians(8.0), p - half_v))
        foot_l = round(min(6.0, abs(far_m - near_m)), 3)

    return {
        "width_px": width,
        "height_px": height,
        "fov_h_deg": fov_h_deg,
        "gimbal_deg": gimbal_deg,
        "fx": round(cam.fx, 2),
        "gsd_mm_per_px": gsd_mm,
        "footprint_w_m": foot_w,
        "footprint_l_m": foot_l,
    }


def compute_dual_gsd_payload(altitude_m: float, gimbal_deg: float) -> Dict[str, Any]:
    main_metrics = _compute_single_camera_gsd(1080, 720, fov_h_deg=70.0, altitude_m=altitude_m, gimbal_deg=gimbal_deg)
    opt_metrics = _compute_single_camera_gsd(1280, 800, fov_h_deg=84.0, altitude_m=altitude_m, gimbal_deg=-90.0)
    return {
        "ok": True,
        "altitude_m": round(float(altitude_m), 3),
        "gimbal_deg": round(float(gimbal_deg), 1),
        "gsd_mm_per_px": main_metrics["gsd_mm_per_px"],
        "footprint_w_m": main_metrics["footprint_w_m"],
        "footprint_l_m": main_metrics["footprint_l_m"],
        "main": main_metrics,
        "opt": opt_metrics,
    }


def stitch_run_directory(run_dir: Path, run_name: str) -> Dict[str, Any]:
    """
    Запускает pioneer_kit/stitch.py, а если run.json не в режиме 'survey' (или вылет частичный/ручной),
    напрямую сшивает найденные кадры frame_*.jpg через pioneer_kit.stitch.mosaic() в Python.
    """
    script = ROOT / "pioneer_kit" / "stitch.py"
    manifest_path = run_dir / "run.json"
    manifest: Dict[str, Any] = {}
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifest = {}

    is_survey_ready = (
        manifest.get("mode") == "survey"
        and bool(manifest.get("frames"))
        and bool(manifest.get("capture_complete", manifest.get("finished") and manifest.get("stage") == "complete"))
    )

    if is_survey_ready and script.is_file():
        proc = subprocess.run(
            [sys.executable, str(script), str(run_dir)],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if proc.returncode == 0 and (run_dir / "mosaic.jpg").is_file():
            return {
                "ok": True,
                "returncode": 0,
                "mosaic": f"/files/{run_name}/mosaic.jpg",
                "stdout": proc.stdout,
                "stderr": proc.stderr,
            }

    # Python fallback via pioneer_kit.stitch.mosaic() on frame_*.jpg (or opt_*.jpg)
    import cv2
    import numpy as np
    from pioneer_kit.stitch import mosaic

    frame_paths: List[Path] = []
    if isinstance(manifest.get("frames"), list):
        for f_entry in manifest["frames"]:
            if isinstance(f_entry, dict) and f_entry.get("file"):
                cand = run_dir / str(f_entry["file"])
                if cand.is_file():
                    frame_paths.append(cand)
    if not frame_paths:
        frame_paths = sorted(run_dir.glob("frame_*.jpg"))
    if not frame_paths:
        frame_paths = sorted(run_dir.glob("opt_*.jpg"))

    if not frame_paths:
        return {"ok": False, "returncode": 1, "error": f"В папке {run_name} нет кадров frame_*.jpg для сшивки"}

    images = [cv2.imdecode(np.fromfile(str(p), dtype=np.uint8), cv2.IMREAD_COLOR) for p in frame_paths]
    images = [im for im in images if im is not None]
    if not images:
        return {"ok": False, "returncode": 1, "error": "Не удалось декодировать JPEG-кадры вылета"}

    info: Dict[str, Any] = {}
    stitched = mosaic(images, info)
    ok, encoded = cv2.imencode(".jpg", stitched, [cv2.IMWRITE_JPEG_QUALITY, 95])
    if not ok:
        return {"ok": False, "returncode": 1, "error": "Ошибка кодирования mosaic.jpg"}

    result_path = run_dir / "mosaic.jpg"
    tmp_path = result_path.with_suffix(".tmp")
    tmp_path.write_bytes(encoded.tobytes())
    tmp_path.replace(result_path)

    if isinstance(manifest.get("frames"), list) and manifest["frames"]:
        first_meta = manifest["frames"][0]
        if isinstance(first_meta, dict):
            info["reference_target_room_m"] = first_meta.get("target_room_m")
    (run_dir / "mosaic.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "ok": True,
        "returncode": 0,
        "fallback": True,
        "frames_used": len(images),
        "mosaic": f"/files/{run_name}/mosaic.jpg",
    }


# --------------------------------------------------------------------------- Preflight & Health Helpers
def _resolve_bridge_mode(bridge: DroneBridge, drone_status: Optional[Dict[str, Any]]) -> str:
    """Возвращает активный режим моста без повторного TCP-опроса /status при уже известном offline."""
    if bridge.sim_enabled or bridge.is_relay_receiving() or drone_status is not None or not hasattr(bridge, "_direct_last_ts"):
        return bridge.get_mode()
    if (time.time() - float(getattr(bridge, "_direct_last_ts", 0.0))) < 3.5:
        return "direct"
    return "offline"


def _build_preflight_summary(
    bridge: DroneBridge,
    mode: str,
    drone_status: Optional[Dict[str, Any]],
    vision: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Формирует единую сводку предполётной готовности БПЛА (связь, АКБ, оптическая навигация, камеры)
    для GET /api/health и GET /api/live/state.
    """
    bridge_fn = getattr(bridge, "get_preflight_summary", None)
    if callable(bridge_fn):
        try:
            sig = inspect.signature(bridge_fn)
            params = list(sig.parameters.values())
            accepts_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params)
            kw: Dict[str, Any] = {}
            for key, val in (
                ("mode", mode),
                ("drone_status", drone_status),
                ("status", drone_status),
                ("vision", vision),
                ("vision_state", vision),
            ):
                if accepts_var_kw or key in sig.parameters:
                    kw[key] = val
            res = bridge_fn(**kw) if kw else bridge_fn()
            if (
                isinstance(res, dict)
                and isinstance(res.get("checks"), dict)
                and isinstance(res.get("blockers"), list)
                and "ready_to_fly" in res
            ):
                raw_checks = res["checks"]
                norm_checks = {
                    "link": bool(raw_checks.get("link", False)),
                    "battery": bool(raw_checks.get("battery", False)),
                    "nav_opt": bool(raw_checks.get("nav_opt", raw_checks.get("nav", False))),
                    "cameras": bool(raw_checks.get("cameras", raw_checks.get("camera", False))),
                }
                return {
                    **res,
                    "mode": str(res.get("mode") or mode),
                    "checks": norm_checks,
                    "blockers": [str(b) for b in res["blockers"] if str(b).strip()],
                    "ready_to_fly": bool(res["ready_to_fly"]),
                }
        except Exception:
            pass

    if mode == "simulator":
        mission_active = bool((drone_status or {}).get("mission_active"))
        sim_blockers: List[str] = ["Полётная миссия уже выполняется в 3D-симуляторе"] if mission_active else []
        return {
            "mode": mode,
            "ready_to_fly": not mission_active,
            "checks": {
                "link": True,
                "battery": True,
                "nav_opt": True,
                "cameras": True,
            },
            "blockers": sim_blockers,
        }

    if drone_status is None:
        return {
            "mode": mode,
            "ready_to_fly": False,
            "checks": {
                "link": False,
                "battery": False,
                "nav_opt": False,
                "cameras": False,
            },
            "blockers": ["Нет связи с бортом 10.42.0.1 (подключите Wi-Fi дрона PMINI2-*)"],
        }

    link_ok = True
    bv = drone_status.get("battery_v")
    has_bv = isinstance(bv, (int, float))
    batt_ok = bool(has_bv and float(bv) >= 7.42)

    nav_val = drone_status.get("nav_status")
    nav_raw = str(nav_val or "").strip()
    nav_ok = nav_raw.upper() == "OK"

    has_cam_fields = ("camera_ok" in drone_status) or ("opt_camera_ok" in drone_status)
    cam_ok = bool(
        drone_status.get("camera_ok")
        or drone_status.get("opt_camera_ok")
        or vision.get("stream_connected")
    )
    mission_active = bool(drone_status.get("mission_active"))

    raw_blockers = drone_status.get("preflight_blockers")
    if isinstance(raw_blockers, list):
        blockers = [str(item).strip() for item in raw_blockers if str(item).strip()]
        if mission_active and not any("мисси" in b.lower() for b in blockers):
            blockers.append("Полётная миссия уже выполняется")
        if not has_bv:
            batt_ok = not any(k in b.lower() for b in blockers for k in ("акб", "батар", "заряд"))
        if nav_val is None:
            nav_ok = not any(k in b.lower() for b in blockers for k in ("навиг", "opt", "поток"))
        if not has_cam_fields and not vision.get("stream_connected"):
            cam_ok = not any(k in b.lower() for b in blockers for k in ("камер", "видео"))
        ready_to_fly = bool(link_ok and not mission_active and len(blockers) == 0)
    else:
        blockers = []
        if not batt_ok:
            if has_bv:
                blockers.append(f"Низкий заряд АКБ {float(bv):.2f} В (нужно ≥ 7.42 В)")
            else:
                blockers.append("Нет данных напряжения АКБ с борта")
        if not nav_ok:
            blockers.append(f"Оптическая навигация не готова (статус: {nav_raw or 'NO_DATA'}, нужен OK)")
        if not cam_ok:
            blockers.append("Камеры MAIN / OPT ещё не передают видеокадры")
        if mission_active:
            blockers.append("Полётная миссия уже выполняется")
        ready_to_fly = bool(link_ok and batt_ok and nav_ok and cam_ok and not mission_active)

    return {
        "mode": mode,
        "ready_to_fly": ready_to_fly,
        "checks": {
            "link": link_ok,
            "battery": batt_ok,
            "nav_opt": nav_ok,
            "cameras": cam_ok,
        },
        "blockers": blockers,
    }


# --------------------------------------------------------------------------- HTTP Request Handler
def make_handler(received_dir: Path, bridge: DroneBridge, demo_only: bool = False):
    received_root = received_dir.resolve()

    class Handler(BaseHTTPRequestHandler):
        def _send_cors(self) -> None:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Relay-Token")

        def _send_json(self, payload: Dict[str, Any], status: int = 200) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self._send_cors()
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _send_download(self, raw: bytes, content_type: str, filename: str) -> None:
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Cache-Control", "no-store")
            self._send_cors()
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _serve_file(self, target: Path, content_type: str) -> None:
            raw = target.read_bytes()
            compressible = target.suffix.lower() in {".html", ".js", ".mjs", ".css", ".svg", ".json"}
            use_gzip = compressible and len(raw) > 1024 and "gzip" in self.headers.get("Accept-Encoding", "").lower()
            if use_gzip:
                raw = gzip.compress(raw, compresslevel=6)
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "public, max-age=300" if target.suffix.lower() != ".html" else "no-cache")
            if compressible:
                self.send_header("Vary", "Accept-Encoding")
            if use_gzip:
                self.send_header("Content-Encoding", "gzip")
            self._send_cors()
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _read_body(self) -> Dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            data = json.loads(raw or b"{}")
            return data if isinstance(data, dict) else {}

        def _serve_mjpeg(self, stream: str) -> None:
            bridge.ensure_vision_running()
            compact = parse_qs(urlparse(self.path).query).get("compact") == ["1"]
            if compact:
                try:
                    import cv2
                    import numpy as np
                except ImportError:
                    compact = False
            self.send_response(200)
            self.send_header("Age", "0")
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
            self.send_header("Pragma", "no-cache")
            self._send_cors()
            self.send_header("Connection", "close")
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.end_headers()

            seq = -1
            try:
                while not bridge._closed:
                    t0 = time.monotonic()
                    jpg, seq, is_live = bridge.wait_mjpeg_frame(stream, seq, timeout=0.35)
                    if jpg:
                        if compact:
                            frame = cv2.imdecode(np.frombuffer(jpg, dtype=np.uint8), cv2.IMREAD_COLOR)
                            if frame is not None:
                                height, width = frame.shape[:2]
                                scale = min(1.0, 640 / max(width, 1))
                                if scale < 1:
                                    frame = cv2.resize(frame, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA)
                                ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 58])
                                if ok:
                                    jpg = encoded.tobytes()
                        header = (
                            b"--frame\r\n"
                            b"Content-Type: image/jpeg\r\n"
                            + f"Content-Length: {len(jpg)}\r\n\r\n".encode("ascii")
                        )
                        self.wfile.write(header)
                        self.wfile.write(jpg)
                        self.wfile.write(b"\r\n")
                        self.wfile.flush()
                    if is_live:
                        elapsed = time.monotonic() - t0
                        min_interval = 0.25 if compact else 0.045
                        if elapsed < min_interval:
                            time.sleep(min_interval - elapsed)
                    else:
                        time.sleep(0.45)
            except (BrokenPipeError, ConnectionResetError, OSError):
                return

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self._send_cors()
            self.end_headers()

        def do_GET(self) -> None:
            path = unquote(urlparse(self.path).path)
            if demo_only and path in {"/api/wifi/current", "/api/wifi/scan"}:
                self._send_json({"ok": False, "error": "Недоступно в публичном демо"}, 403)
                return

            if path in ("/", "/index.html"):
                index = WEB_DIR / "index.html"
                if index.is_file():
                    self._serve_file(index, "text/html; charset=utf-8")
                    return
                raw = HTML_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            if path == "/legacy":
                raw = HTML_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            if path in ("/3d", "/3d/"):
                v3d_file = WEB_DIR / "viewer3d.html"
                if v3d_file.is_file():
                    self._serve_file(v3d_file, "text/html; charset=utf-8")
                    return
                self.send_error(404)
                return

            if path in ("/map", "/map/"):
                q = parse_qs(urlparse(self.path).query)
                run_q = (q.get("run") or [""])[0].strip()
                runs_all = list_runs(received_root)
                if not run_q and runs_all:
                    best_r = next((r for r in runs_all if r.get("has_mosaic")), runs_all[0])
                    run_q = str(best_r.get("run") or "")
                img_u = f"/files/{run_q}/annotated_map.jpg" if (run_q and (received_root / run_q / "annotated_map.jpg").is_file()) else (f"/files/{run_q}/mosaic.jpg" if run_q else "/api/vision/live_mosaic.jpg")
                html_map = (
                    "<!doctype html><html lang='ru'><head><meta charset='utf-8'><title>Цундере · Сшитый ортофотоплан</title>"
                    "<style>body{margin:0;background:#d5d2cb;color:#302e2a;font:14px/1.4 -apple-system,sans-serif;display:flex;flex-direction:column;align-items:center;padding:18px;gap:12px}"
                    "img{max-width:min(92vw,860px);max-height:80vh;border-radius:8px;box-shadow:0 12px 34px rgba(0,0,0,.15);background:#bcb8af}"
                    ".bar{display:flex;gap:10px;flex-wrap:wrap;align-items:center}a{padding:7px 13px;background:#ece9e3;color:#302e2a;text-decoration:none;border-radius:6px;border:1px solid #c9c4bb;font-weight:500}</style></head><body>"
                    f"<div class='bar'><b>Ортофотоплан: {run_q or 'живая сессия'}</b>"
                    f"<a href='/'>← Станция</a><a href='/3d'>3D-сцена</a>"
                    f"<a href='{img_u}' download>Скачать JPG</a>"
                    f"<a href='/api/vision/export.geojson' download>GeoJSON</a><a href='/api/vision/export.csv' download>CSV</a></div>"
                    f"<img src='{img_u}' alt='Stitched Floor Map'></body></html>"
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_map)))
                self.end_headers()
                self.wfile.write(html_map)
                return

            if path.startswith(("/css/", "/js/", "/fonts/", "/vendor/", "/textures/", "/assets/")):
                target = (WEB_DIR / path.lstrip("/")).resolve()
                if WEB_DIR.resolve() in target.parents and target.is_file():
                    ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
                    self._serve_file(target, ctype)
                    return
                self.send_error(404)
                return

            if path == "/api/wifi/current":
                info = bridge.get_effective_wifi_current()
                pub_urls = discover_public_urls()
                relay_st = bridge.relay_client.get_status()
                info["local_ip"] = info.get("local_ip") or info.get("ip_en0")
                info["mode"] = bridge.get_mode()
                info["sim_enabled"] = bridge.sim_enabled
                info["relay_active"] = bridge.is_relay_receiving()
                info["relay_client"] = relay_st
                info["public_urls"] = pub_urls
                info["public_url"] = pub_urls[0] if pub_urls else ""
                self._send_json(info)
                return

            if path == "/api/wifi/scan":
                q = urlparse(self.path).query
                force = "force=1" in q or "refresh=1" in q
                src = "mac_relay" if bridge.is_relay_receiving() else "local"
                self._send_json({"networks": bridge.get_effective_wifi_networks(force_refresh=force), "source": src})
                return

            if path == "/api/health":
                drone_st = bridge.get_drone_status()
                mode = _resolve_bridge_mode(bridge, drone_st)
                vision_st = bridge.vision_state()
                relay_st = bridge.relay_client.get_status()
                preflight_summary = _build_preflight_summary(bridge, mode, drone_st, vision_st)
                self._send_json({
                    "ok": True,
                    "mode": mode,
                    "preflight": preflight_summary,
                    "vision": {
                        "main_connected": vision_st.get("main_connected", False),
                        "opt_connected": vision_st.get("opt_connected", False),
                        "forward_guard": vision_st.get("forward_guard"),
                    },
                    "vision_fps": vision_st.get("vision_fps", 0.0),
                    "main_fps": vision_st.get("main_fps", 0.0),
                    "opt_fps": vision_st.get("opt_fps", 0.0),
                    "yolo_device": vision_st.get("yolo_device", bridge.yolo_device),
                    "yolo_weights": vision_st.get("yolo_weights", bridge.yolo_weights),
                    "relay_receiving": bridge.is_relay_receiving(),
                    "uplink_relay": relay_st,
                })
                return

            if path == "/api/live/state":
                drone_st = bridge.get_drone_status()
                mode = _resolve_bridge_mode(bridge, drone_st)
                relay_st = bridge.relay_client.get_status()
                pub_urls = discover_public_urls()
                vision_st = bridge.vision_state()
                preflight_summary = _build_preflight_summary(bridge, mode, drone_st, vision_st)
                self._send_json({
                    "host": bridge.host,
                    "mode": mode,
                    "sim_enabled": bridge.sim_enabled,
                    "sim": {"enabled": bridge.sim_enabled},
                    "relay_active": bridge.is_relay_receiving(),
                    "relay": {
                        **relay_st,
                        "enabled": relay_st["running"],
                        "receiving": bridge.is_relay_receiving(),
                    },
                    "public_urls": pub_urls,
                    "public_url": pub_urls[0] if pub_urls else "",
                    "drone": drone_st,
                    "vision": vision_st,
                    "preflight": preflight_summary,
                    "explorer": bridge.explorer.get_status(),
                })
                return

            if path == "/api/explore/status":
                self._send_json(bridge.explorer.get_status())
                return

            if path == "/api/explore/scene3d":
                qs = parse_qs(urlparse(self.path).query)
                req_run = (qs.get("run") or [""])[0].strip()
                if req_run:
                    rdir = (received_root / req_run).resolve()
                    s3d = rdir / "cage_3d.json"
                    if rdir.parent == received_root and s3d.is_file():
                        self._send_json(json.loads(s3d.read_text(encoding="utf-8")))
                        return
                    self._send_json({"ok": False, "error": f"3D-сцена для {req_run} не найдена"}, 404)
                    return
                self._send_json(bridge.explorer.get_scene3d())
                return

            if path == "/api/explore/floor.jpg":
                qs = parse_qs(urlparse(self.path).query)
                req_run = (qs.get("run") or [""])[0].strip()
                if req_run:
                    rdir = (received_root / req_run).resolve()
                    fp = rdir / "floor_mosaic.jpg"
                    if rdir.parent == received_root and fp.is_file():
                        self._serve_file(fp, "image/jpeg")
                        return
                import cv2 as _cv2

                fimg = bridge.explorer.mapper.render_floor_mosaic()
                ok_f, buf_f = _cv2.imencode(".jpg", fimg, [_cv2.IMWRITE_JPEG_QUALITY, 86])
                if not ok_f:
                    self.send_error(503)
                    return
                raw_f = buf_f.tobytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Cache-Control", "no-store")
                self._send_cors()
                self.send_header("Content-Length", str(len(raw_f)))
                self.end_headers()
                self.wfile.write(raw_f)
                return

            if path in ("/stream/main", "/stream/video"):
                self._serve_mjpeg("main")
                return

            if path == "/stream/opt":
                self._serve_mjpeg("opt")
                return

            if path == "/api/vision/live_mosaic.jpg":
                raw_m = bridge.get_live_mosaic_jpeg()
                if not raw_m:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Cache-Control", "no-store")
                self._send_cors()
                self.send_header("Content-Length", str(len(raw_m)))
                self.end_headers()
                self.wfile.write(raw_m)
                return

            if path == "/api/vision/export.geojson":
                with bridge._map_lock:
                    items = list(bridge.live_map_items)
                raw = json.dumps(build_live_geojson(items), ensure_ascii=False, indent=2).encode("utf-8")
                self._send_download(raw, "application/geo+json; charset=utf-8", "tsundere_live_map.geojson")
                return

            if path == "/api/vision/export.csv":
                with bridge._map_lock:
                    items = list(bridge.live_map_items)
                raw = build_live_csv(items).encode("utf-8")
                self._send_download(raw, "text/csv; charset=utf-8", "tsundere_live_map.csv")
                return

            if path == "/api/runs":
                self._send_json({"received_dir": str(received_root), "runs": list_runs(received_root)})
                return

            if path.startswith("/api/runs/"):
                run_name = path[len("/api/runs/"):].strip("/")
                data = load_run_payload(received_root, run_name)
                self._send_json(data if data is not None else {"error": "Not found"}, 200 if data else 404)
                return

            if path.startswith("/files/"):
                rel = path[len("/files/"):].lstrip("/")
                target = (received_root / rel).resolve()
                if received_root not in target.parents or not target.is_file():
                    self.send_error(404)
                    return
                ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
                raw = target.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self._send_cors()
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            self.send_error(404)

        def do_POST(self) -> None:
            path = unquote(urlparse(self.path).path)
            if demo_only and path in {
                "/api/wifi/connect", "/api/drone/connect", "/api/drone/quick_reconnect",
                "/api/relay/client", "/api/relay/push", "/api/vision/config",
                "/api/stitch", "/api/detect", "/api/studio/extract",
            }:
                self._send_json({"ok": False, "error": "Недоступно в публичном демо"}, 403)
                return
            try:
                body = self._read_body()
            except Exception as exc:
                self._send_json({"ok": False, "error": f"Некорректный JSON: {exc}"}, 400)
                return

            if demo_only and (path == "/api/sim/toggle" and not bool(body.get("enabled", True))):
                self._send_json({"ok": False, "error": "Публичное демо работает только в симуляторе"}, 403)
                return

            try:
                if path == "/api/wifi/connect":
                    self._send_json(bridge.connect_effective_wifi(str(body.get("ssid", "")), str(body.get("password", ""))))

                elif path == "/api/drone/connect":
                    res = bridge.connect_effective_drone(
                        host=str(body.get("host", "10.42.0.1")),
                        ssh_user=str(body.get("ssh_user", "pioneermini")),
                        ssh_pass=str(body.get("ssh_pass", "geoscan123")),
                    )
                    self._send_json(res, 200 if res.get("ok") else 400)

                elif path == "/api/drone/quick_reconnect":
                    res = bridge.quick_reconnect_effective(
                        wifi_pass=str(body.get("wifi_pass", "geoscan123") or "geoscan123"),
                        ssh_pass=str(body.get("ssh_pass", "geoscan123") or "geoscan123"),
                        ssid=str(body.get("ssid", "") or ""),
                    )
                    self._send_json(res, 200 if res.get("ok") else 400)

                elif path == "/api/drone/gimbal":
                    self._send_json(bridge.command_drone("/gimbal", {"angle": body.get("angle", 10)}))

                elif path == "/api/drone/flight/obstacle_brake":
                    self._send_json(bridge.command_drone("/flight/obstacle_brake", body))

                elif path == "/api/drone/gimbal/sweep":
                    self._send_json(bridge.command_drone("/gimbal/sweep", body))

                elif path == "/api/drone/led":
                    self._send_json(bridge.command_drone("/led", body))

                elif path == "/api/drone/flight/start_point":
                    self._send_json(bridge.command_drone("/flight/start_point", body))

                elif path == "/api/drone/flight/takeoff":
                    self._send_json(bridge.command_drone("/flight/takeoff", body))

                elif path == "/api/drone/flight/nudge":
                    self._send_json(bridge.command_drone("/flight/nudge", body))

                elif path == "/api/drone/mission/start":
                    self._send_json(bridge.command_drone("/mission/start", body))

                elif path == "/api/drone/mission/stop":
                    self._send_json(bridge.command_drone("/mission/stop", body))

                elif path == "/api/explore/start":
                    res = bridge.explorer.start(
                        altitude_m=float(body.get("altitude_m", 1.50)),
                        stop_dist_m=float(body.get("stop_dist_m", 0.82)),
                        step_m=float(body.get("step_m", 0.28)),
                        max_legs=int(body.get("max_legs", 5)),
                        target_coverage_pct=float(body.get("target_coverage_pct", 88.0)),
                        min_battery_v=float(body.get("min_battery_v", 7.46)),
                        turn_direction=str(body.get("turn_direction", "auto")),
                        return_to_center=bool(body.get("return_to_center", True)),
                        gimbal_deg=float(body.get("gimbal_deg", 10.0)),
                        prefer_onboard=bool(body.get("prefer_onboard", True)),
                        vision_weights=str(body.get("vision_weights", "")),
                        yolo_conf=float(body.get("yolo_conf", 0.30)),
                    )
                    self._send_json(res, 200 if res.get("ok", True) else 400)

                elif path == "/api/explore/stop":
                    self._send_json(bridge.explorer.stop())

                elif path == "/api/sim/toggle":
                    self._send_json(bridge.toggle_simulator(bool(body.get("enabled", True))))

                elif path == "/api/replay/config":
                    res = bridge.configure_replay(str(body.get("source", "none")))
                    self._send_json(res, 200 if res.get("ok") else 400)

                elif path == "/api/relay/client":
                    res = bridge.configure_relay_client(
                        bool(body.get("enabled")),
                        str(body.get("server_url", "")),
                    )
                    self._send_json(res, 200 if res.get("ok", True) else 400)

                elif path == "/api/relay/push":
                    self._send_json(bridge.ingest_relay_push(body))

                elif path == "/api/vision/config":
                    self._send_json(bridge.configure_yolo(
                        enabled=body.get("enabled"),
                        weights=body.get("weights"),
                        device=body.get("device"),
                        conf=body.get("conf"),
                        trash_only=body.get("trash_only"),
                        target=body.get("target"),
                        camera_target=body.get("camera_target"),
                        auto_pin=body.get("auto_pin"),
                    ))

                elif path == "/api/vision/pin":
                    self._send_json(bridge.capture_and_pin_detections(str(body.get("camera", "auto"))))

                elif path == "/api/vision/clear":
                    bridge.clear_live_map()
                    self._send_json({"ok": True})

                elif path == "/api/stitch":
                    run_name = str(body.get("run", "")).strip()
                    run_dir = (received_root / run_name).resolve()
                    if not run_name or not run_dir.is_dir() or run_dir.parent != received_root:
                        self._send_json({"ok": False, "error": "Некорректное имя вылета"}, 400)
                        return
                    try:
                        res = stitch_run_directory(run_dir, run_name)
                        self._send_json(res, 200 if res.get("ok") else 400)
                    except Exception as exc:
                        self._send_json({"ok": False, "returncode": 1, "error": str(exc)}, 400)

                elif path == "/api/detect":
                    run_name = str(body.get("run", "")).strip()
                    run_dir = (received_root / run_name).resolve()
                    if not run_name or not run_dir.is_dir() or run_dir.parent != received_root:
                        self._send_json({"ok": False, "error": "Invalid run"}, 400)
                        return
                    raw_weights = str(body.get("weights") or bridge.yolo_weights or "yolo26x.pt").strip()
                    raw_device = str(body.get("device") or "auto").strip()
                    norm_device = "cpu" if raw_device == "openvino:cpu" else raw_device
                    if norm_device.startswith("intel:") and raw_weights.endswith(".pt"):
                        stem = Path(raw_weights).stem
                        for cand in (f"{stem}_int8_openvino_model", f"{stem}_openvino_model"):
                            if (ROOT / cand).is_dir():
                                raw_weights = cand
                                break
                        else:
                            norm_device = "cpu"

                    script = ROOT / "ground_station" / "vision" / "detect_mosaic.py"
                    cmd = [
                        sys.executable,
                        str(script),
                        str(run_dir),
                        "--weights",
                        raw_weights,
                        "--device",
                        norm_device,
                        "--mode",
                        str(body.get("mode", "auto")),
                    ]
                    if body.get("conf") is not None:
                        cmd += ["--conf", str(float(body["conf"]))]
                    if body.get("gimbal") is not None:
                        cmd += ["--gimbal", str(float(body["gimbal"]))]

                    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
                    resp_payload: Dict[str, Any] = {
                        "ok": proc.returncode == 0,
                        "returncode": proc.returncode,
                        "stdout": proc.stdout,
                        "stderr": proc.stderr,
                    }
                    if proc.returncode != 0:
                        resp_payload["error"] = (proc.stderr or proc.stdout or "Ошибка детекции")[-400:].strip()
                    self._send_json(resp_payload)

                elif path == "/api/calibration/gsd":
                    altitude_m = float(body.get("altitude_m", 1.5))
                    gimbal_deg = float(body.get("gimbal_deg", -80.0))
                    self._send_json(compute_dual_gsd_payload(altitude_m, gimbal_deg))

                elif path == "/api/studio/extract":
                    from ground_station.vision.dataset_builder import extract_sharp_frames

                    raw_video = str(body.get("video") or body.get("video_path") or "").strip()
                    raw_out = str(body.get("out") or body.get("out_dir") or "datasets/raw_frames").strip()
                    if not raw_video:
                        self._send_json({"ok": False, "error": "Не указан путь к видеофайлу"}, 400)
                        return

                    video_path = Path(raw_video) if Path(raw_video).is_absolute() else (ROOT / raw_video)
                    out_path = Path(raw_out) if Path(raw_out).is_absolute() else (ROOT / raw_out)
                    min_sharpness = float(body.get("min_sharpness", 120.0))
                    min_diff = float(body.get("min_diff", 12.0))
                    stride = max(1, int(body.get("stride", 10)))

                    try:
                        saved = extract_sharp_frames(video_path, out_path, min_sharpness, min_diff, stride)
                        self._send_json({"ok": True, "saved": saved, "frames": saved, "out_dir": str(out_path)})
                    except FileNotFoundError as exc:
                        self._send_json({"ok": False, "error": str(exc)}, 400)

                else:
                    self.send_error(404)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, 500)

        def log_message(self, format: str, *args: Any) -> None:
            return

    return Handler


class ReusableHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Веб-сервис V3 управления Пионер Мини 2 + Dual-Cam Live YOLO26 + Cloud Relay + 3D Sim"
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--received", type=Path, default=DEFAULT_RECEIVED)
    parser.add_argument("--demo-only", action="store_true", help="Публичное демо без доступа к физическому борту и Wi-Fi")
    parser.add_argument(
        "--sim",
        "--sim-default",
        dest="sim",
        action="store_true",
        help="Включить интерактивный 3D-симулятор двух камер БПЛА сразу при старте",
    )
    parser.add_argument(
        "--relay-to",
        default="",
        help="Автоматически запустить полевой ретранслятор (Wi-Fi Mac + камеры дрона) на удалённый сервер",
    )
    args = parser.parse_args()
    if args.demo_only and not args.sim:
        parser.error("--demo-only требует --sim")

    bridge = DroneBridge(received_dir=args.received, sim_enabled=args.sim)
    if args.relay_to.strip():
        r_res = bridge.configure_relay_client(True, args.relay_to.strip())
        print(f"[tech-tsundere | Mac Relay] Автоподключение к облаку {args.relay_to.strip()}: {r_res.get('ok')}", flush=True)
    server = ReusableHTTPServer((args.host, args.port), make_handler(args.received, bridge, demo_only=args.demo_only))
    sim_tag = " [3D-SIM ACTIVE]" if args.sim else ""
    print(f"[tech-tsundere | Цундере V3] Веб-сервис запущен: http://{args.host}:{args.port}{sim_tag}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        bridge.close()


if __name__ == "__main__":
    main()
