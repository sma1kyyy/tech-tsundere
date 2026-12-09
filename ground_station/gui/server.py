"""
Интерактивная наземная станция (Web GUI) — Команда «Цундере» (tech-tsundere).
Работает на реальных вылетах из pioneer_kit/received/<run>/ (run.json, telemetry.csv,
mosaic.jpg, annotated_map.jpg, room_map.jpg, detections.json, crops/item_XXX.jpg).
Если папка received/ пока пуста, автоматически показывает демонстрационный вылет.

Запуск:
    python3 ground_station/gui/server.py --received pioneer_kit/received --port 8080
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import mimetypes
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RECEIVED = ROOT / "pioneer_kit" / "received"

DEMO_RUN = {
    "run": "DEMO_PREVIEW",
    "is_demo": True,
    "mode": "mosaic",
    "model": "yolo26x_int8_openvino_model",
    "device": "intel:npu",
    "inference_ms_total": 184.0,
    "altitude_m": 2.0,
    "camera": {"gsd_mm_per_px": 1.6, "gimbal_deg": -80.0, "profile": "fov 70 deg"},
    "telemetry_summary": {"frames": 5, "battery_v": 7.68, "stage": "complete", "loop_closure_cm": 4.2},
    "images": {},
    "items": [
        {"id": 1, "class_name": "plastic_bottle", "x_m": -0.62, "y_m": -0.54, "confidence": 0.94, "observations": 3, "crop_icon": ""},
        {"id": 2, "class_name": "aluminum_can", "x_m": 0.58, "y_m": -0.49, "confidence": 0.91, "observations": 2, "crop_icon": ""},
        {"id": 3, "class_name": "plastic_bag", "x_m": 0.64, "y_m": 0.61, "confidence": 0.88, "observations": 3, "crop_icon": ""},
        {"id": 4, "class_name": "paper_cup", "x_m": -0.55, "y_m": 0.52, "confidence": 0.86, "observations": 2, "crop_icon": ""},
        {"id": 5, "class_name": "bottle_cap", "x_m": 0.08, "y_m": 0.12, "confidence": 0.83, "observations": 4, "crop_icon": ""},
    ],
}


def summarize_telemetry(run_dir: Path) -> Dict:
    summary: Dict = {"frames": 0, "battery_v": None, "stage": "unknown", "loop_closure_cm": None}
    manifest_path = run_dir / "run.json"
    if manifest_path.is_file():
        try:
            m = json.loads(manifest_path.read_text(encoding="utf-8"))
            summary["frames"] = len(m.get("frames") or [])
            summary["stage"] = m.get("stage", "unknown")
            batt = (m.get("latest") or {}).get("battery")
            if batt and batt[0]:
                summary["battery_v"] = round(float(batt[0]), 2)
        except Exception:
            pass

    csv_path = run_dir / "telemetry.csv"
    if csv_path.is_file():
        try:
            pts = []
            with csv_path.open("r", encoding="utf-8") as fh:
                for row in csv.DictReader(fh):
                    if row.get("flight_state") == "IN_SKY" and row.get("x") and row.get("y"):
                        pts.append((float(row["x"]), float(row["y"])))
            if len(pts) >= 2:
                err_m = math.hypot(pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1])
                summary["loop_closure_cm"] = round(err_m * 100.0, 1)
        except Exception:
            pass
    return summary


def list_runs(received_dir: Path) -> List[Dict]:
    if not received_dir.is_dir():
        return []
    runs = []
    for p in sorted(received_dir.iterdir(), reverse=True):
        if not p.is_dir():
            continue
        if not ((p / "run.json").is_file() or (p / "mosaic.jpg").is_file() or (p / "detections.json").is_file()):
            continue
        runs.append({
            "run": p.name,
            "has_mosaic": (p / "mosaic.jpg").is_file(),
            "has_detections": (p / "detections.json").is_file(),
            "telemetry": summarize_telemetry(p),
        })
    return runs


def load_run_payload(received_dir: Path, run_name: str) -> Optional[Dict]:
    if run_name == "DEMO_PREVIEW":
        return DEMO_RUN
    run_dir = (received_dir / run_name).resolve()
    if not run_dir.is_dir() or run_dir.parent != received_dir.resolve():
        return None

    payload: Dict = {
        "run": run_name,
        "is_demo": False,
        "mode": "mosaic" if (run_dir / "mosaic.jpg").is_file() else "frames",
        "model": "не запускалась",
        "device": "—",
        "inference_ms_total": None,
        "altitude_m": 2.0,
        "camera": {"gsd_mm_per_px": None, "gimbal_deg": -80.0, "profile": "fov 70 deg"},
        "items": [],
        "telemetry_summary": summarize_telemetry(run_dir),
        "images": {},
    }

    for key, fname in (
        ("annotated", "annotated_map.jpg"),
        ("room_map", "room_map.jpg"),
        ("mosaic", "mosaic.jpg"),
        ("frame1", "frame_001.jpg"),
    ):
        if (run_dir / fname).is_file():
            payload["images"][key] = f"/files/{run_name}/{fname}"

    det_path = run_dir / "detections.json"
    if det_path.is_file():
        det = json.loads(det_path.read_text(encoding="utf-8"))
        for k in ("mode", "model", "device", "inference_ms_total", "altitude_m", "camera", "items", "geojson"):
            if k in det:
                payload[k] = det[k]
    return payload


HTML_PAGE = """<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Обнаружение и картографирование мусора — Команда «Цундере»</title>
<style>
  :root {
    --bg: #0c0e22; --card: #151936; --border: #2b3466;
    --text: #eef1fc; --muted: #9aa6d1; --accent: #4f77ff;
    --red: #d12d35; --ok: #22c55e; --warn: #f59e0b;
  }
  * { box-sizing: border-box; font-family: 'Montserrat', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; }
  body { margin: 0; background: var(--bg); color: var(--text); }
  header {
    display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;
    padding: 14px 24px; background: #10132b; border-bottom: 1px solid var(--border);
  }
  .brand { font-size: 17px; font-weight: 700; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .badge { font-size: 11.5px; padding: 3px 9px; border-radius: 999px; background: rgba(79,119,255,0.18); color: #9db6ff; border: 1px solid rgba(79,119,255,0.45); }
  .badge.red { background: rgba(209,45,53,0.2); color: #ff8e94; border-color: rgba(209,45,53,0.5); }
  nav { display: flex; gap: 8px; padding: 12px 24px; background: #0e1127; border-bottom: 1px solid var(--border); flex-wrap: wrap; align-items: center; justify-content: space-between; }
  .tabs { display: flex; gap: 8px; flex-wrap: wrap; }
  .tab { background: transparent; color: var(--muted); border: 1px solid var(--border); padding: 8px 14px; border-radius: 8px; cursor: pointer; font-weight: 600; font-size: 13px; }
  .tab.active { background: var(--accent); color: #fff; border-color: var(--accent); }
  main { padding: 20px 24px; max-width: 1360px; margin: 0 auto; }
  .panel { display: none; }
  .panel.active { display: grid; grid-template-columns: 2fr 1fr; gap: 20px; }
  .card { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 18px; }
  h2 { margin: 0 0 12px; font-size: 15.5px; }
  .map-stage {
    position: relative; width: 100%; height: 470px; border-radius: 10px;
    background: linear-gradient(rgba(79,119,255,0.12) 1px, transparent 1px),
                linear-gradient(90deg, rgba(79,119,255,0.12) 1px, transparent 1px), #10142d;
    background-size: 46px 46px; border: 1px solid var(--border); overflow: hidden;
    display: flex; align-items: center; justify-content: center;
  }
  .map-stage img.bg-map { max-width: 100%; max-height: 100%; object-fit: contain; display: block; }
  .marker {
    position: absolute; transform: translate(-50%, -50%); width: 58px; height: 58px;
    border-radius: 10px; border: 2px solid var(--warn); background: #1a2146; cursor: pointer;
    overflow: hidden; display: flex; flex-direction: column; align-items: center; justify-content: center;
    box-shadow: 0 4px 16px rgba(0,0,0,0.55); transition: transform .15s;
  }
  .marker img { width: 100%; height: 100%; object-fit: cover; }
  .marker:hover, .marker.selected { transform: translate(-50%, -50%) scale(1.16); border-color: #fff; z-index: 6; }
  .marker small { position: absolute; bottom: 2px; left: 2px; font-size: 9.5px; background: rgba(0,0,0,0.75); color: #fff; padding: 1px 4px; border-radius: 4px; }
  .axis { position: absolute; font-size: 11px; color: var(--muted); padding: 4px 8px; pointer-events: none; }
  table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
  th, td { text-align: left; padding: 7px 6px; border-bottom: 1px solid var(--border); }
  th { color: var(--muted); }
  tr:hover { background: rgba(79,119,255,0.12); cursor: pointer; }
  .btn { background: var(--accent); color: #fff; border: none; padding: 8px 13px; border-radius: 8px; font-weight: 600; cursor: pointer; font-size: 12.5px; }
  .btn.secondary { background: transparent; color: var(--text); border: 1px solid var(--border); }
  .btn.red { background: var(--red); }
  .row { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; margin-bottom: 12px; }
  label { font-size: 12px; color: var(--muted); display: flex; flex-direction: column; gap: 4px; }
  input, select { background: #0d1026; color: var(--text); border: 1px solid var(--border); padding: 7px 10px; border-radius: 6px; font-size: 12.5px; }
  .metrics { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-bottom: 12px; }
  .metric { background: #0e122a; border: 1px solid var(--border); border-radius: 8px; padding: 9px; }
  .metric b { font-size: 17px; display: block; color: #9db6ff; }
  .metric span { font-size: 11px; color: var(--muted); }
  .crop-preview { width: 84px; height: 84px; object-fit: cover; border-radius: 8px; border: 1px solid var(--border); background: #0b0e20; }
  @media (max-width: 920px) { .panel.active { grid-template-columns: 1fr; } }
</style>
</head>
<body>
<header>
  <div class="brand">
    <span>Обнаружение и картографирование мусора</span>
    <span class="badge red">Команда «Цундере»</span>
    <span class="badge">Пионер Мини 2 + YOLO26x</span>
  </div>
  <div class="row" style="margin:0;">
    <select id="runSelect" onchange="loadSelectedRun()"></select>
    <button class="btn secondary" onclick="refreshRuns()">Обновить вылеты</button>
  </div>
</header>

<nav>
  <div class="tabs">
    <button class="tab active" onclick="showTab('map', this)">1. Карта мусора (Иконки-кропы)</button>
    <button class="tab" onclick="showTab('flight', this)">2. Вылет и Телеметрия</button>
    <button class="tab" onclick="showTab('camera', this)">3. Мастер камер (Camera-Agnostic)</button>
    <button class="tab" onclick="showTab('studio', this)">4. Студия YOLO26x</button>
  </div>
  <div style="font-size:12px;color:var(--muted);" id="runStatusBar">Загрузка...</div>
</nav>

<main>
  <!-- TAB 1: MAP -->
  <section id="tab-map" class="panel active">
    <div class="card">
      <div class="row" style="justify-content:space-between;">
        <h2 id="mapTitle">Карта площадки (3.0 × 3.0 м)</h2>
        <div class="row" style="margin:0;">
          <select id="viewMode" onchange="renderRun()">
            <option value="interactive">Интерактивная сетка с кропами</option>
            <option value="annotated">Фото: annotated_map.jpg</option>
            <option value="room_map">Схема: room_map.jpg</option>
            <option value="mosaic">Чистая мозаика: mosaic.jpg</option>
          </select>
          <button class="btn secondary" onclick="exportJSON()">Экспорт JSON</button>
        </div>
      </div>
      <div class="map-stage" id="mapStage"></div>
    </div>
    <div class="card">
      <h2>Реестр находок (YOLO26x)</h2>
      <div class="metrics">
        <div class="metric"><b id="mCount">0</b><span>Найдено объектов</span></div>
        <div class="metric"><b id="mGsd">—</b><span>GSD (мм/пикс)</span></div>
        <div class="metric"><b id="mTime">—</b><span>Инференс (мс)</span></div>
      </div>
      <div id="detailBox" style="background:#0e122a;border:1px solid var(--border);border-radius:8px;padding:10px;margin-bottom:12px;font-size:12.5px;display:flex;gap:12px;align-items:center;">
        <div>Нажмите на любую иконку-кроп на карте или строку в таблице.</div>
      </div>
      <table>
        <thead><tr><th>#</th><th>Класс</th><th>X, Y (м)</th><th>Conf</th></tr></thead>
        <tbody id="trashTable"></tbody>
      </table>
    </div>
  </section>

  <!-- TAB 2: FLIGHT & TELEMETRY -->
  <section id="tab-flight" class="panel">
    <div class="card">
      <h2>Параметры вылета и запуск детекции по вылету</h2>
      <div class="row">
        <label>Веса YOLO26x<input type="text" id="detWeights" value="yolo26x_int8_openvino_model" style="width:240px;"></label>
        <label>Устройство
          <select id="detDevice">
            <option value="auto">auto</option>
            <option value="intel:npu">intel:npu (OpenVINO)</option>
            <option value="cpu">cpu</option>
            <option value="0">CUDA GPU (0)</option>
          </select>
        </label>
        <label>Режим
          <select id="detMode">
            <option value="auto">auto (mosaic -> frames)</option>
            <option value="mosaic">mosaic</option>
            <option value="frames">frames (Spatial NMS)</option>
          </select>
        </label>
      </div>
      <div class="row">
        <button class="btn" onclick="triggerDetect()">Запустить YOLO26x на выбранном вылете</button>
      </div>
      <pre id="detectLog" style="background:#0a0d1f;border:1px solid var(--border);border-radius:8px;padding:10px;font-size:11.5px;color:#b8c7ff;max-height:240px;overflow:auto;">Выберите реальный вылет в шапке и нажмите кнопку запуска детекции.</pre>
    </div>
    <div class="card">
      <h2>Телеметрия вылета</h2>
      <ul id="telemetryList" style="font-size:13px;line-height:1.8;padding-left:18px;"></ul>
      <p style="font-size:12px;color:var(--muted);">
        Борт: <code>pioneer_kit/start.py</code> (подвес −80°, геофенсинг |X|,|Y|≤1.01 м, Z≤2.20 м).<br>
        Приём + сшивка: <code>pioneer_kit/transfer.py watch --detect</code>.
      </p>
    </div>
  </section>

  <!-- TAB 3: CAMERA CALIBRATION -->
  <section id="tab-camera" class="panel">
    <div class="card">
      <h2>Мастер калибровки под разные камеры (Camera-Agnostic)</h2>
      <div class="row">
        <label>Профиль камеры
          <select id="camSel" onchange="recalcGsd()">
            <option value="70,1920">Пионер Мини 2 (OV13B10 1080p, FOV 70°)</option>
            <option value="70,1280">Пионер Мини 2 (720p стрим, FOV 70°)</option>
            <option value="90,1920">Широкоугольная USB-камера (FOV 90°)</option>
            <option value="58,3840">Промышленный БПЛА 4K (FOV 58°)</option>
          </select>
        </label>
        <label>Высота Z (м)<input type="number" id="calibZ" value="2.0" step="0.1" onchange="recalcGsd()"></label>
        <label>Угол подвеса (°)<input type="number" id="calibGimbal" value="-80" step="5" onchange="recalcGsd()"></label>
      </div>
      <div id="gsdResult" style="background:#0e122a;border:1px solid var(--border);padding:12px;border-radius:8px;font-size:13px;line-height:1.6;"></div>
    </div>
    <div class="card">
      <h2>Калибровка по шахматной доске (фото или видео)</h2>
      <pre style="background:#0a0d1f;border:1px solid var(--border);border-radius:8px;padding:10px;font-size:11.5px;color:#b8c7ff;overflow:auto;">python3 ground_station/calibration/camera_calib.py \\
  --video calib_board.mp4 \\
  --altitude 2.0 --gimbal -80 \\
  --out camera_profile.json</pre>
      <p style="font-size:12px;color:var(--muted);">
        Профиль автоматически учитывает матрицу K, дисторсию и наклон подвеса −80° (убирает ~35 см смещения на высоте 2 м).
      </p>
    </div>
  </section>

  <!-- TAB 4: AI STUDIO -->
  <section id="tab-studio" class="panel">
    <div class="card">
      <h2>Конвейер сбора датасета с дрона и дообучения YOLO26x</h2>
      <pre style="background:#0a0d1f;border:1px solid var(--border);border-radius:8px;padding:12px;font-size:12px;color:#b8c7ff;overflow:auto;"># 1. Нарезка резких кадров с видео дрона (фильтр Лапласиана)
python3 ground_station/vision/dataset_builder.py \\
  --video drone_video.mp4 --out datasets/raw_frames

# 2. Дообучение YOLO26x с 360° аугментацией под вид сверху
python3 ground_station/vision/detector_yolo26.py train \\
  --weights yolo26x.pt --data datasets/trash/data.yaml --epochs 50

# 3. Экспорт в OpenVINO INT8 для запуска на Intel NPU
python3 ground_station/vision/detector_yolo26.py export \\
  --weights runs/tech_tsundere/yolo26x_trash/weights/best.pt --format openvino</pre>
    </div>
    <div class="card">
      <h2>Спецификации YOLO26x</h2>
      <ul style="font-size:13px;line-height:1.8;padding-left:18px;">
        <li>Параметры: <b>55.7M</b> | <b>193.9 GFLOPs</b></li>
        <li>Точность (COCO): <b>57.5 mAP50-95</b></li>
        <li>Инференс на ПК: <b>OpenVINO INT8 (Intel NPU)</b></li>
        <li>Архитектура: <b>NMS-free, без DFL, STAL + ProgLoss</b></li>
        <li>Бортовой резерв: <b>YOLO26n</b> (2.4M, RK3576 NPU 6 TOPS)</li>
      </ul>
    </div>
  </section>
</main>

<script>
let CURRENT = null;

async function refreshRuns() {
  const res = await fetch('/api/runs');
  const data = await res.json();
  const sel = document.getElementById('runSelect');
  sel.innerHTML = '';
  if (data.runs.length === 0) {
    const opt = document.createElement('option');
    opt.value = 'DEMO_PREVIEW';
    opt.textContent = 'Демо-вылет (received/ пока пуста)';
    sel.appendChild(opt);
  } else {
    data.runs.forEach(r => {
      const opt = document.createElement('option');
      opt.value = r.run;
      const tags = [r.has_mosaic ? 'mosaic' : 'frames', r.has_detections ? 'YOLO OK' : 'без детекции'].join(', ');
      opt.textContent = `${r.run} (${tags})`;
      sel.appendChild(opt);
    });
    const demo = document.createElement('option');
    demo.value = 'DEMO_PREVIEW';
    demo.textContent = '— Демо-вылет (превью) —';
    sel.appendChild(demo);
  }
  await loadSelectedRun();
}

async function loadSelectedRun() {
  const run = document.getElementById('runSelect').value;
  const res = await fetch('/api/runs/' + encodeURIComponent(run));
  CURRENT = await res.json();
  renderRun();
}

function renderRun() {
  if (!CURRENT) return;
  const items = CURRENT.items || [];
  document.getElementById('mCount').textContent = items.length;
  document.getElementById('mGsd').textContent = (CURRENT.camera && CURRENT.camera.gsd_mm_per_px) ? CURRENT.camera.gsd_mm_per_px : '—';
  document.getElementById('mTime').textContent = CURRENT.inference_ms_total != null ? Math.round(CURRENT.inference_ms_total) : '—';
  document.getElementById('runStatusBar').textContent =
    `Вылет: ${CURRENT.run} | Режим: ${CURRENT.mode} | Модель: ${CURRENT.model} (${CURRENT.device})`;

  const t = CURRENT.telemetry_summary || {};
  document.getElementById('telemetryList').innerHTML = `
    <li>Вылет: <b>${CURRENT.run}</b> ${CURRENT.is_demo ? '(демо)' : '(реальный)'}</li>
    <li>Снято кадров: <b>${t.frames ?? 0}</b> | Статус: <b>${t.stage ?? '—'}</b></li>
    <li>АКБ: <b>${t.battery_v ? t.battery_v + ' В' : 'нет данных'}</b></li>
    <li>Ошибка возврата (Loop Closure): <b>${t.loop_closure_cm != null ? t.loop_closure_cm + ' см' : 'нет telemetry.csv'}</b></li>
    <li>Высота съёмки: <b>${CURRENT.altitude_m} м</b> | Подвес: <b>${CURRENT.camera?.gimbal_deg ?? -80}°</b></li>`;

  const stage = document.getElementById('mapStage');
  const view = document.getElementById('viewMode').value;
  stage.innerHTML = '';

  if (view !== 'interactive') {
    const url = (CURRENT.images || {})[view];
    if (url) {
      stage.innerHTML = `<img class="bg-map" src="${url}?t=${Date.now()}" alt="${view}">`;
    } else {
      stage.innerHTML = `<div style="color:var(--muted);font-size:13px;">Файл ${view} отсутствует для вылета ${CURRENT.run}. Переключитесь на «Интерактивная сетка» или запустите YOLO26x.</div>`;
    }
  } else {
    const extent = Math.max(1.5, ...items.map(i => Math.max(Math.abs(i.x_m), Math.abs(i.y_m)) + 0.35));
    stage.innerHTML = `
      <div class="axis" style="top:4px;left:8px;">+Y (+${extent.toFixed(1)} м)</div>
      <div class="axis" style="bottom:4px;left:8px;">(${(-extent).toFixed(1)}, ${(-extent).toFixed(1)})</div>
      <div class="axis" style="bottom:4px;right:8px;">+X (+${extent.toFixed(1)} м)</div>
      <div class="axis" style="left:50%;top:50%;transform:translate(-50%,-50%);color:#22c55e;">✚ (0, 0)</div>`;
    items.forEach(item => {
      const m = document.createElement('div');
      m.className = 'marker';
      const px = ((item.x_m + extent) / (2 * extent)) * 100;
      const py = ((extent - item.y_m) / (2 * extent)) * 100;
      m.style.left = px + '%';
      m.style.top = py + '%';
      const cropUrl = (!CURRENT.is_demo && item.crop_icon) ? `/files/${encodeURIComponent(CURRENT.run)}/${item.crop_icon}` : '';
      m.innerHTML = cropUrl
        ? `<img src="${cropUrl}" alt="#${item.id}"><small>#${item.id}</small>`
        : `<span style="font-size:12px;font-weight:700;">#${item.id}</span><small>${item.class_name.slice(0,6)}</small>`;
      m.onclick = () => selectItem(item, m);
      stage.appendChild(m);
    });
  }

  const tbody = document.getElementById('trashTable');
  tbody.innerHTML = '';
  items.forEach(item => {
    const tr = document.createElement('tr');
    tr.innerHTML = `<td>#${item.id}</td><td>${item.class_name}</td><td>(${item.x_m.toFixed(2)}, ${item.y_m.toFixed(2)})</td><td>${(item.confidence*100).toFixed(0)}%</td>`;
    tr.onclick = () => selectItem(item, null);
    tbody.appendChild(tr);
  });
}

function selectItem(item, markerEl) {
  document.querySelectorAll('.marker').forEach(el => el.classList.remove('selected'));
  if (markerEl) markerEl.classList.add('selected');
  const cropUrl = (!CURRENT.is_demo && item.crop_icon) ? `/files/${encodeURIComponent(CURRENT.run)}/${item.crop_icon}` : '';
  document.getElementById('detailBox').innerHTML =
    (cropUrl ? `<img class="crop-preview" src="${cropUrl}" alt="crop">` : '') +
    `<div><b>Объект #${item.id}: ${item.class_name}</b><br>` +
    `Координаты комнаты: <b>X = ${item.x_m.toFixed(2)} м, Y = ${item.y_m.toFixed(2)} м</b><br>` +
    `Уверенность: <b>${(item.confidence*100).toFixed(1)}%</b> | Наблюдений (Spatial NMS): <b>${item.observations}</b></div>`;
}

async function triggerDetect() {
  if (!CURRENT || CURRENT.is_demo) {
    document.getElementById('detectLog').textContent = 'Нельзя запустить детекцию на демо-вылете. Положите реальный вылет в received/.';
    return;
  }
  const log = document.getElementById('detectLog');
  log.textContent = 'Запуск detect_mosaic.py... Подождите...';
  const res = await fetch('/api/detect', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({
      run: CURRENT.run,
      weights: document.getElementById('detWeights').value,
      device: document.getElementById('detDevice').value,
      mode: document.getElementById('detMode').value,
    }),
  });
  const data = await res.json();
  log.textContent = (data.stdout || '') + (data.stderr ? '\nSTDERR:\n' + data.stderr : '');
  await refreshRuns();
}

function showTab(name, btn) {
  document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.getElementById('tab-' + name).classList.add('active');
  btn.classList.add('active');
}

function recalcGsd() {
  const [fov, wPx] = document.getElementById('camSel').value.split(',').map(Number);
  const z = Number(document.getElementById('calibZ').value);
  const pitchDeg = Math.min(90, Math.max(10, Math.abs(Number(document.getElementById('calibGimbal').value))));
  const p = pitchDeg * Math.PI / 180;
  const slant = z / Math.sin(p);
  const wM = 2 * slant * Math.tan((fov / 2) * Math.PI / 180);
  const gsdMm = (wM * 1000) / wPx;
  const shiftCm = (z / Math.tan(p)) * 100;
  document.getElementById('gsdResult').innerHTML =
    `Высота <b>${z.toFixed(1)} м</b>, подвес <b>−${pitchDeg}°</b>:<br>` +
    `Ширина захвата на полу: <b>${wM.toFixed(2)} м</b> | Разрешение (GSD): <b>${gsdMm.toFixed(2)} мм/пикс</b><br>` +
    `Смещение центра кадра вперёд от точки под дроном: <b>+${shiftCm.toFixed(1)} см</b> (компенсируется 3D-проекцией CameraModel).`;
}

function exportJSON() {
  if (!CURRENT) return;
  const blob = new Blob([JSON.stringify(CURRENT, null, 2)], { type: 'application/json' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `tsundere_${CURRENT.run}_map.json`;
  a.click();
}

recalcGsd();
refreshRuns();
</script>
</body>
</html>
"""


def make_handler(received_dir: Path):
    received_root = received_dir.resolve()

    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, payload: Dict, status: int = 200) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            if path == "/" or path == "/index.html":
                raw = HTML_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            if path == "/api/runs":
                self._send_json({"received_dir": str(received_root), "runs": list_runs(received_root)})
                return

            if path.startswith("/api/runs/"):
                run_name = path[len("/api/runs/"):].strip("/")
                data = load_run_payload(received_root, run_name)
                if data is None:
                    self._send_json({"error": "Run not found"}, 404)
                else:
                    self._send_json(data)
                return

            if path.startswith("/files/"):
                rel = path[len("/files/"):].lstrip("/")
                target = (received_root / rel).resolve()
                if not str(target).startswith(str(received_root)) or not target.is_file():
                    self.send_error(404)
                    return
                ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
                raw = target.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            self.send_error(404)

        def do_POST(self) -> None:
            if urlparse(self.path).path != "/api/detect":
                self.send_error(404)
                return
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length) or b"{}")
            run_name = str(body.get("run", ""))
            run_dir = (received_root / run_name).resolve()
            if not run_dir.is_dir() or run_dir.parent != received_root:
                self._send_json({"error": "Invalid run"}, 400)
                return
            script = ROOT / "ground_station" / "vision" / "detect_mosaic.py"
            cmd = [
                sys.executable, str(script), str(run_dir),
                "--weights", str(body.get("weights", "yolo26x.pt")),
                "--device", str(body.get("device", "auto")),
                "--mode", str(body.get("mode", "auto")),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            self._send_json({"returncode": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr})

        def log_message(self, format: str, *args) -> None:
            return

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="Запуск Web-GUI наземной станции (Команда Цундере)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--received", type=Path, default=DEFAULT_RECEIVED,
                        help="Папка с вылетами (по умолчанию pioneer_kit/received)")
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), make_handler(args.received))
    print(f"[tech-tsundere | Цундере] GUI запущен: http://{args.host}:{args.port} (вылеты: {args.received})")
    server.serve_forever()


if __name__ == "__main__":
    main()
