"""Portable field survey map, local CSV and georeferenced GeoJSON."""
from __future__ import annotations

import base64
import csv
import io
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

TEMPLATE = Path(__file__).with_name("survey_map.html")
COLUMNS = ("id", "class_name", "confidence", "x_m", "y_m", "fwd_m", "right_m", "camera", "observations", "time", "source")
EXPORTS = {"/map", "/api/map/export.html", "/api/map/export.csv", "/api/map/export.geojson",
           "/api/vision/export.csv", "/api/vision/export.geojson"}


def finite(value):
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError, OverflowError):
        return None


@dataclass(frozen=True)
class Anchor:
    lat: float
    lon: float
    heading: float

    @classmethod
    def from_query(cls, query):
        values = [finite(query.get(key, [""])[0]) for key in ("lat", "lon", "heading")]
        if None in values:
            raise ValueError("Введите широту, долготу точки старта и азимут оси +Y.")
        lat, lon, heading = values
        if not (-90 <= lat <= 90 and -180 <= lon <= 180 and 0 <= heading <= 360):
            raise ValueError("Допустимая широта ±90°, долгота ±180°, азимут от 0° до 360°.")
        return cls(lat, lon, heading % 360)

    def coordinates(self, x, y):
        """Rotate local metres into ENU, translate in WGS84 ECEF, return [longitude, latitude]."""
        phi, lam, az = map(math.radians, (self.lat, self.lon, self.heading))
        east = x * math.cos(az) + y * math.sin(az)
        north = y * math.cos(az) - x * math.sin(az)
        a = 6378137.0
        e2 = 6.6943799901413165e-3
        sin_phi, cos_phi = math.sin(phi), math.cos(phi)
        n = a / math.sqrt(1 - e2 * sin_phi**2)
        radial = n * cos_phi - north * sin_phi
        xx = radial * math.cos(lam) - east * math.sin(lam)
        yy = radial * math.sin(lam) + east * math.cos(lam)
        zz = n * (1 - e2) * sin_phi + north * cos_phi
        horizontal = math.hypot(xx, yy)
        for _ in range(5):
            n = a / math.sqrt(1 - e2 * math.sin(phi)**2)
            phi = math.atan2(zz + e2 * n * math.sin(phi), horizontal)
        return [round(math.degrees(math.atan2(yy, xx)), 9), round(math.degrees(phi), 9)]


def survey_items(items):
    result = []
    for item in items:
        coords = item.get("coords_room_m") or {}
        x = finite(item.get("x_m", item.get("right_m", coords.get("x"))))
        y = finite(item.get("y_m", item.get("fwd_m", coords.get("y"))))
        result.append({
            "id": item.get("id"), "class_name": str(item.get("class_name") or item.get("class") or "—"),
            "confidence": finite(item.get("confidence", item.get("conf"))),
            "x_m": x, "y_m": y, "fwd_m": finite(item.get("fwd_m")), "right_m": finite(item.get("right_m")),
            "observations": item.get("observations", 1),
            "source": str(item.get("source") or ""), "camera": str(item.get("camera") or ""),
            "time": str(item.get("time") or ""), "crop": item.get("crop_url") or item.get("crop_icon") or "",
        })
    return result


def feature_collection(rows, name, anchor):
    features = []
    for row in rows:
        geom = None
        if row["x_m"] is not None and row["y_m"] is not None:
            geom = {"type": "Point", "coordinates": anchor.coordinates(row["x_m"], row["y_m"])}
        features.append({"type": "Feature", "geometry": geom, "properties": {k: row[k] for k in COLUMNS}})
    return {"type": "FeatureCollection", "name": name,
            "georeference": {"origin_lat": anchor.lat, "origin_lon": anchor.lon, "y_azimuth_deg": anchor.heading},
            "features": features}


def survey_csv(rows):
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    for row in rows:
        writer.writerow([row[key] for key in COLUMNS])
    return out.getvalue()


def _local_photo(root, run_name, url, embed):
    if not url or not isinstance(url, str):
        return ""
    parsed = urlsplit(url)
    if parsed.scheme or parsed.netloc:
        return ""
    path = unquote(parsed.path)
    if not path.startswith("/files/"):
        return ""
    run_dir = (root / run_name).resolve()
    target = (root / path[len("/files/"):]).resolve()
    if (run_dir.parent != root or run_dir not in target.parents or target.suffix.lower() not in (".jpg", ".jpeg")
            or not target.is_file()):
        return ""
    if not embed:
        return "/files/" + quote(target.relative_to(root).as_posix(), safe="/")
    return "data:image/jpeg;base64," + base64.b64encode(target.read_bytes()).decode("ascii")


def _map_html(root, name, payload, rows, portable, anchor):
    for row in rows:
        row["crop"] = _local_photo(root, name, row["crop"], portable)
    images = payload.get("images") or {}
    photo = _local_photo(root, name, images.get("mosaic") or images.get("annotated") or images.get("room_map") or images.get("frame1"), portable)
    data = {"name": name, "rows": rows, "photo": photo, "portable": portable,
            "demo": bool(payload.get("is_demo")) or name == "live_simulator", "csv": survey_csv(rows),
            "geojson": feature_collection(rows, name, anchor) if anchor else None,
            "anchor": [anchor.lat, anchor.lon, anchor.heading] if anchor else None}
    encoded = json.dumps(data, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    return TEMPLATE.read_text(encoding="utf-8").replace("__SURVEY_DATA__", encoded)


def serve_survey_map(handler, received_root, bridge, load_run_payload):
    request = urlsplit(handler.path)
    if request.path not in EXPORTS:
        return False
    query = parse_qs(request.query, keep_blank_values=True)
    name = query.get("run", [bridge.live_session_name])[0]
    root = Path(received_root).resolve()
    if not name or "\x00" in name or Path(name).name != name or name in (".", ".."):
        handler._send_json({"error": "Некорректное имя вылета"}, 400)
        return True
    if name == bridge.live_session_name:
        with bridge._map_lock:
            payload = {"items": [dict(row) for row in bridge.live_map_items], "is_demo": name == "live_simulator"}
    elif (root / name).resolve().parent == root:
        payload = load_run_payload(root, name)
    else:
        payload = None
    if payload is None:
        handler._send_json({"error": "Вылет отсутствует"}, 404)
        return True
    rows = survey_items(payload.get("items") or [])
    fmt = request.path.rsplit(".", 1)[-1]
    anchor = None
    if fmt == "geojson" or any(key in query for key in ("lat", "lon", "heading")):
        try:
            anchor = Anchor.from_query(query)
        except ValueError as exc:
            handler._send_json({"error": str(exc)}, 400)
            return True
    filename = "survey_" + (re.sub(r"[^a-zA-Z0-9_-]+", "_", name).strip("_")[:90] or "map")
    if fmt == "csv":
        handler._send_download(survey_csv(rows).encode("utf-8-sig"), "text/csv; charset=utf-8", filename + ".csv")
    elif fmt == "geojson":
        raw = json.dumps(feature_collection(rows, name, anchor), ensure_ascii=False, indent=2, allow_nan=False)
        handler._send_download(raw.encode(), "application/geo+json", filename + ".geojson")
    else:
        raw = _map_html(root, name, payload, rows, fmt == "html", anchor).encode()
        if fmt == "html":
            handler._send_download(raw, "text/html; charset=utf-8", filename + ".html")
        else:
            handler.send_response(200)
            handler.send_header("Content-Type", "text/html; charset=utf-8")
            handler.send_header("Content-Length", str(len(raw)))
            handler.send_header("Cache-Control", "no-store")
            handler.end_headers()
            handler.wfile.write(raw)
    return True
