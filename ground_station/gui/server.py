"""
Веб-сервис управления БПЛА «Геоскан Пионер Мини 2», живой камерой, YOLO26 и полётом по зонам.
Команда «Цундере» — tech-tsundere.

Страницы:
  1. Главная — Подключение дрона (сканирование Wi-Fi дронов, подключение, старт бортового агента)
  2. Режим полёта — Живой стрим камеры + Live YOLO26, управление подвесом, выбор зон клетки, СТАРТ / СТОП
  3. Архив вылетов — Сшитая карта mosaic.jpg, annotated_map.jpg, иконки-кропы и детекция по архиву

Запуск:
    ./.venv/bin/python ground_station/gui/server.py --port 8080
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import mimetypes
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from ground_station.gui.live_bridge import (  # noqa: E402
    DroneBridge,
    connect_wifi_network,
    get_current_wifi_info,
    scan_wifi_networks,
)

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
    "telemetry_summary": {"frames": 5, "battery_v": 8.4, "stage": "complete", "loop_closure_cm": 3.6},
    "images": {},
    "items": [
        {"id": 1, "class_name": "bottle", "x_m": -0.62, "y_m": -0.54, "confidence": 0.94, "observations": 3, "crop_icon": ""},
        {"id": 2, "class_name": "cup", "x_m": 0.58, "y_m": -0.49, "confidence": 0.91, "observations": 2, "crop_icon": ""},
        {"id": 3, "class_name": "handbag", "x_m": 0.64, "y_m": 0.61, "confidence": 0.88, "observations": 3, "crop_icon": ""},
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
            latest = m.get("latest") or {}
            batt = latest.get("battery")
            if batt and batt[0]:
                summary["battery_v"] = round(float(batt[0]), 2)
            elif latest.get("battery_v"):
                summary["battery_v"] = round(float(latest["battery_v"]), 2)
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
                summary["loop_closure_cm"] = round(math.hypot(pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1]) * 100.0, 1)
        except Exception:
            pass
    return summary


def list_runs(received_dir: Path) -> List[Dict]:
    if not received_dir.is_dir():
        return []
    runs = []
    for p in sorted(received_dir.iterdir(), reverse=True):
        if not p.is_dir() or p.name == "live_session":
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
        "camera": {"gsd_mm_per_px": None, "gimbal_deg": -80.0},
        "items": [],
        "telemetry_summary": summarize_telemetry(run_dir),
        "images": {},
    }
    for key, fname in (("annotated", "annotated_map.jpg"), ("room_map", "room_map.jpg"),
                       ("mosaic", "mosaic.jpg"), ("frame1", "frame_001.jpg")):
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
<title>Цундере | Центр управления Пионер Мини 2 + YOLO26</title>
<style>
  :root {
    --bg: #0a0d1f; --surface: #131836; --surface2: #192047; --border: #2a3469;
    --text: #eef1fc; --muted: #98a4d4; --blue: #3b63f6; --red: #d12d35;
    --green: #16a34a; --warn: #f59e0b;
  }
  * { box-sizing: border-box; font-family: 'Montserrat', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; }
  body { margin: 0; background: var(--bg); color: var(--text); }
  header {
    display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;
    padding: 12px 22px; background: linear-gradient(90deg, #1b102c 0%, #101533 55%, #16245c 100%);
    border-bottom: 1px solid var(--border);
  }
  .brand { font-size: 17px; font-weight: 800; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .pill { font-size: 11px; padding: 3px 9px; border-radius: 999px; font-weight: 700; background: rgba(59,99,246,0.2); border: 1px solid rgba(59,99,246,0.5); color: #a8bfff; }
  .pill.red { background: rgba(209,45,53,0.22); border-color: rgba(209,45,53,0.6); color: #ff9da2; }
  .pill.green { background: rgba(22,163,74,0.22); border-color: rgba(22,163,74,0.6); color: #86efac; }
  .nav-bar { display: flex; gap: 8px; padding: 10px 22px; background: #0d1129; border-bottom: 1px solid var(--border); align-items: center; justify-content: space-between; flex-wrap: wrap; }
  .tabs { display: flex; gap: 8px; flex-wrap: wrap; }
  .tab { background: transparent; color: var(--muted); border: 1px solid var(--border); padding: 8px 15px; border-radius: 8px; cursor: pointer; font-weight: 700; font-size: 13px; }
  .tab.active { background: var(--blue); color: #fff; border-color: var(--blue); }
  main { padding: 18px 22px; max-width: 1440px; margin: 0 auto; }
  .page { display: none; }
  .page.active { display: block; }
  .card { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 16px; }
  h2 { margin: 0 0 12px; font-size: 15px; letter-spacing: 0.2px; }
  .row { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
  .btn { background: var(--blue); color: #fff; border: none; padding: 9px 15px; border-radius: 8px; font-weight: 700; cursor: pointer; font-size: 13px; transition: opacity .15s; }
  .btn:hover { opacity: 0.92; }
  .btn:disabled { opacity: 0.45; cursor: not-allowed; }
  .btn.secondary { background: var(--surface2); border: 1px solid var(--border); color: var(--text); }
  .btn.green { background: var(--green); }
  .btn.red { background: var(--red); }
  .btn.big { padding: 14px 20px; font-size: 15px; flex: 1; min-width: 170px; }
  input, select { background: #0c1026; color: var(--text); border: 1px solid var(--border); padding: 8px 10px; border-radius: 7px; font-size: 13px; }
  label { font-size: 12px; color: var(--muted); display: flex; flex-direction: column; gap: 4px; }

  /* Page 1: Connect */
  .connect-grid { display: grid; grid-template-columns: 1.5fr 1fr; gap: 18px; }
  .wifi-list { display: flex; flex-direction: column; gap: 8px; max-height: 430px; overflow-y: auto; margin-top: 10px; }
  .wifi-item {
    display: flex; justify-content: space-between; align-items: center; gap: 10px;
    padding: 12px 14px; border-radius: 10px; background: var(--surface2); border: 1px solid var(--border);
  }
  .wifi-item.drone { border-color: #3b63f6; background: rgba(59,99,246,0.12); }

  /* Page 2: Live Flight + Camera + YOLO */
  .flight-grid { display: grid; grid-template-columns: 1.55fr 1fr; gap: 18px; align-items: start; }
  .video-box {
    position: relative; width: 100%; aspect-ratio: 16/10; background: #050712;
    border-radius: 10px; border: 1px solid var(--border); overflow: hidden;
    display: flex; align-items: center; justify-content: center;
  }
  .video-box img { width: 100%; height: 100%; object-fit: contain; display: block; }
  .tele-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-bottom: 12px; }
  .tele { background: #0d1129; border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px; }
  .tele b { display: block; font-size: 15px; color: #a8bfff; }
  .tele span { font-size: 10.5px; color: var(--muted); }

  /* 3x3 Cage Zone Selector */
  .zone-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 7px; margin: 10px 0; }
  .zone-btn {
    padding: 10px 6px; border-radius: 8px; border: 1px solid var(--border);
    background: #0e132c; color: var(--muted); cursor: pointer; text-align: center;
    font-size: 11.5px; font-weight: 700; transition: all .15s;
  }
  .zone-btn.selected { background: rgba(59,99,246,0.28); border-color: #5b82ff; color: #fff; }
  .zone-btn.active-now { background: rgba(22,163,74,0.35); border-color: #22c55e; color: #fff; box-shadow: 0 0 12px rgba(34,197,94,0.45); }
  .zone-btn small { display: block; font-weight: 500; font-size: 10px; opacity: 0.8; margin-top: 2px; }

  .det-list { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; min-height: 28px; }
  .det-chip { font-size: 12px; padding: 4px 9px; border-radius: 6px; background: rgba(245,158,11,0.18); border: 1px solid rgba(245,158,11,0.5); color: #fde68a; font-weight: 600; }
  .log-box { background: #080b1a; border: 1px solid var(--border); border-radius: 8px; padding: 9px; font-family: ui-monospace, monospace; font-size: 11px; color: #a9b8eb; height: 125px; overflow-y: auto; white-space: pre-wrap; margin-top: 10px; }
  .crops-strip { display: flex; gap: 8px; overflow-x: auto; padding-top: 8px; }
  .crop-card { flex: 0 0 auto; width: 105px; background: #0d1129; border: 1px solid var(--border); border-radius: 8px; padding: 5px; font-size: 10.5px; text-align: center; }
  .crop-card img { width: 93px; height: 68px; object-fit: cover; border-radius: 5px; display: block; margin-bottom: 4px; }

  /* Page 3: Archive */
  .archive-grid { display: grid; grid-template-columns: 1.7fr 1fr; gap: 18px; }
  .map-stage { position: relative; width: 100%; height: 460px; border-radius: 10px; background: #0e132d; border: 1px solid var(--border); display: flex; align-items: center; justify-content: center; overflow: hidden; }
  .map-stage img { max-width: 100%; max-height: 100%; object-fit: contain; }
  table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
  th, td { text-align: left; padding: 7px 6px; border-bottom: 1px solid var(--border); }
  @media (max-width: 980px) { .connect-grid, .flight-grid, .archive-grid { grid-template-columns: 1fr; } }
</style>
</head>
<body>
<header>
  <div class="brand">
    <span>ПИОНЕР МИНИ 2 · КОНТРОЛЬ И YOLO26</span>
    <span class="pill red">Команда «Цундере»</span>
    <span class="pill" id="hdrConn">Нет связи</span>
  </div>
  <div class="row">
    <span style="font-size:12.5px;color:var(--muted);" id="hdrStats">АКБ: — | Состояние: —</span>
    <button class="btn red" onclick="emergencyStop()" title="Горячая клавиша: Esc">⏹ ЭКСТРЕННЫЙ СТОП</button>
  </div>
</header>

<div class="nav-bar">
  <div class="tabs">
    <button class="tab active" id="tabBtn-connect" onclick="showPage('connect')">1. Подключение дрона (Wi-Fi)</button>
    <button class="tab" id="tabBtn-flight" onclick="showPage('flight')">2. Режим полёта · Камера · Live YOLO</button>
    <button class="tab" id="tabBtn-archive" onclick="showPage('archive')">3. Архив вылетов и Карта</button>
  </div>
  <div style="font-size:12px;color:var(--muted);">Клавиша <b>Esc</b> — мгновенный СТОП и посадка</div>
</div>

<main>
  <!-- ==================== PAGE 1: CONNECT DRONE ==================== -->
  <section id="page-connect" class="page active">
    <div class="connect-grid">
      <div class="card">
        <div class="row" style="justify-content:space-between;">
          <h2>Доступные дроны в Wi-Fi</h2>
          <div class="row">
            <label style="flex-direction:row;align-items:center;gap:6px;cursor:pointer;">
              <input type="checkbox" id="showAllWifi" onchange="renderWifi()"> Показать все Wi-Fi
            </label>
            <button class="btn" id="scanBtn" onclick="scanWifi()">↻ Сканировать Wi-Fi</button>
          </div>
        </div>
        <div class="row" style="margin-top:8px;">
          <label>Пароль Wi-Fi дрона<input type="text" id="wifiPass" value="geoscan123" style="width:160px;"></label>
          <label>IP дрона<input type="text" id="droneHost" value="10.42.0.1" style="width:130px;"></label>
          <label>SSH пароль<input type="text" id="sshPass" value="geoscan123" style="width:130px;"></label>
        </div>
        <div class="wifi-list" id="wifiList">
          <div style="color:var(--muted);font-size:13px;padding:12px;">Нажмите «Сканировать Wi-Fi», чтобы найти дроны PMINI2-* рядом...</div>
        </div>
      </div>

      <div class="card">
        <h2>Текущее подключение</h2>
        <div id="curNetBox" style="background:#0d1129;border:1px solid var(--border);border-radius:10px;padding:12px;font-size:13px;line-height:1.7;margin-bottom:14px;">
          Проверяю сеть Mac...
        </div>
        <button class="btn green big" style="width:100%;" id="directConnBtn" onclick="bootstrapAndEnter()">
          ⚡ Подключиться к 10.42.0.1 и перейти в полёт
        </button>
        <p style="font-size:12px;color:var(--muted);margin-top:10px;line-height:1.5;">
          При подключении сервис автоматически загрузит бортовой агент <code>drone_agent.py</code>, перезапустит <code>media-server</code>, поднимет живую трансляцию камеры <code>OV13B10</code> + <b>Live YOLO26</b> и откроет панель полёта по зонам.
        </p>
        <div class="log-box" id="connectLog">Готов к подключению...</div>
      </div>
    </div>
  </section>

  <!-- ==================== PAGE 2: FLIGHT + CAMERA + LIVE YOLO ==================== -->
  <section id="page-flight" class="page">
    <div class="flight-grid">
      <!-- LEFT: LIVE VIDEO + YOLO CONTROLS -->
      <div class="card">
        <div class="row" style="justify-content:space-between;margin-bottom:8px;">
          <h2>Живая трансляция камеры + YOLO26</h2>
          <div class="row">
            <span class="pill" id="camBadge">Камера: ожидание</span>
            <button class="btn secondary" onclick="reloadStream()">↻ Переподкл. стрим</button>
            <button class="btn" onclick="pinTrashNow()">📸 Снимок + на карту</button>
          </div>
        </div>

        <div class="video-box">
          <img id="liveImg" alt="Живой поток камеры дрона">
        </div>

        <!-- YOLO controls bar -->
        <div class="row" style="margin-top:12px;padding:10px;background:#0d1129;border:1px solid var(--border);border-radius:10px;">
          <label style="flex-direction:row;align-items:center;gap:6px;cursor:pointer;font-weight:700;color:#fff;">
            <input type="checkbox" id="yoloEnabled" checked onchange="pushYoloCfg()"> YOLO ВКЛ
          </label>
          <label>Модель
            <select id="yoloWeights" onchange="pushYoloCfg()">
              <option value="yolo26x.pt">yolo26x.pt (макс. точность)</option>
              <option value="yolo26n.pt">yolo26n.pt (быстрая 25+ FPS)</option>
            </select>
          </label>
          <label>Устройство
            <select id="yoloDevice" onchange="pushYoloCfg()">
              <option value="mps">Mac GPU (mps)</option>
              <option value="intel:npu">Intel NPU</option>
              <option value="cpu">CPU</option>
              <option value="auto">auto</option>
            </select>
          </label>
          <label>Порог conf: <b id="confVal">0.30</b>
            <input type="range" id="yoloConf" min="0.10" max="0.80" step="0.05" value="0.30" oninput="document.getElementById('confVal').textContent=this.value" onchange="pushYoloCfg()">
          </label>
          <label style="flex-direction:row;align-items:center;gap:6px;cursor:pointer;">
            <input type="checkbox" id="trashOnly" onchange="pushYoloCfg()"> Только мусор (COCO)
          </label>
        </div>

        <div style="margin-top:10px;">
          <div style="font-size:12px;color:var(--muted);font-weight:700;">Обнаружено в кадре сейчас:</div>
          <div class="det-list" id="liveDetList"><span style="font-size:12px;color:var(--muted);">Пока нет детекций</span></div>
        </div>

        <div style="margin-top:12px;">
          <div class="row" style="justify-content:space-between;">
            <div style="font-size:12px;color:var(--muted);font-weight:700;">Зафиксированные кропы на карте клетки:</div>
            <button class="btn secondary" style="padding:4px 9px;font-size:11px;" onclick="clearLiveMap()">Очистить</button>
          </div>
          <div class="crops-strip" id="cropsStrip">
            <span style="font-size:12px;color:var(--muted);">Нажмите «📸 Снимок + на карту», когда YOLO найдёт объект.</span>
          </div>
        </div>
      </div>

      <!-- RIGHT: TELEMETRY + GIMBAL + ZONE MISSION + START/STOP -->
      <div style="display:flex;flex-direction:column;gap:14px;">
        <!-- Telemetry + BIG START / STOP -->
        <div class="card">
          <div class="tele-grid">
            <div class="tele"><b id="tBatt">—</b><span>АКБ (В / °C)</span></div>
            <div class="tele"><b id="tState">—</b><span>Состояние</span></div>
            <div class="tele"><b id="tNav">—</b><span>Навигация</span></div>
            <div class="tele"><b id="tPos">—</b><span>XYZ отн. (м)</span></div>
          </div>
          <div class="row">
            <button class="btn green big" id="startBtn" onclick="startZoneMission()">▶ СТАРТ ПОЛЁТА ПО ЗОНАМ</button>
            <button class="btn red big" id="stopBtn" onclick="emergencyStop()">⏹ МЯГКАЯ ПОСАДКА (СТОП)</button>
          </div>
          <div style="margin-top:8px;font-size:12px;color:var(--muted);" id="missionStatus">Миссия: ожидание команды (посадка всегда мягкая: снижение до 0.55 м → LAND)</div>
        </div>

        <!-- Camera Gimbal Control -->
        <div class="card">
          <div class="row" style="justify-content:space-between;">
            <h2>Управление камерой (подвес)</h2>
            <span class="pill" id="gimbalBadge">−80°</span>
          </div>
          <div class="row" style="margin-bottom:8px;">
            <button class="btn secondary" onclick="setGimbal(-80)">−80° Надир</button>
            <button class="btn secondary" onclick="setGimbal(-45)">−45° Наклон</button>
            <button class="btn secondary" onclick="setGimbal(0)">0° Вперёд</button>
            <button class="btn secondary" onclick="setGimbal(20)">+20° Вверх</button>
          </div>
          <input type="range" id="gimbalSlider" min="-80" max="30" step="5" value="-80" style="width:100%;"
                 oninput="document.getElementById('gimbalBadge').textContent=this.value+'°'"
                 onchange="setGimbal(Number(this.value))">
        </div>

        <!-- Cage Zones 3x3 Selector -->
        <div class="card">
          <div class="row" style="justify-content:space-between;">
            <h2>Зоны облёта клетки (3 × 3 м)</h2>
            <div class="row" style="gap:5px;">
              <button class="btn secondary" style="padding:4px 8px;font-size:11px;" onclick="presetZones('five')">5 зон</button>
              <button class="btn secondary" style="padding:4px 8px;font-size:11px;" onclick="presetZones('nine')">Все 9</button>
              <button class="btn secondary" style="padding:4px 8px;font-size:11px;" onclick="presetZones('center')">Центр</button>
            </div>
          </div>
          <div class="zone-grid" id="zoneGrid"></div>
          <div class="row" style="margin-top:8px;">
            <label>Высота Z (м, ≤ 2.0)<input type="number" id="altInput" value="1.3" min="0.9" max="2.0" step="0.1" style="width:95px;"></label>
            <label>Пауза в зоне (сек)<input type="number" id="hoverInput" value="2.5" min="0.8" max="5.0" step="0.5" style="width:95px;"></label>
          </div>
          <div class="log-box" id="droneLogs">Ожидание подключения к бортовому агенту...</div>
        </div>
      </div>
    </div>
  </section>

  <!-- ==================== PAGE 3: ARCHIVE & MOSAIC MAP ==================== -->
  <section id="page-archive" class="page">
    <div class="archive-grid">
      <div class="card">
        <div class="row" style="justify-content:space-between;margin-bottom:10px;">
          <h2>Архив вылетов (received/)</h2>
          <div class="row">
            <select id="runSelect" onchange="loadSelectedRun()"></select>
            <select id="viewMode" onchange="renderArchive()">
              <option value="annotated">annotated_map.jpg</option>
              <option value="room_map">room_map.jpg</option>
              <option value="mosaic">mosaic.jpg</option>
              <option value="frame1">frame_001.jpg</option>
            </select>
            <button class="btn secondary" onclick="refreshRuns()">↻</button>
          </div>
        </div>
        <div class="map-stage" id="archiveStage"><span style="color:var(--muted);">Выберите вылет</span></div>
      </div>
      <div class="card">
        <h2>Реестр находок архива</h2>
        <table>
          <thead><tr><th>#</th><th>Класс</th><th>X, Y (м)</th><th>Conf</th></tr></thead>
          <tbody id="archiveTable"></tbody>
        </table>
      </div>
    </div>
  </section>
</main>

<script>
const ZONES = [
  {id: 'NW', name: 'СЗ', x: -0.55, y:  0.55}, {id: 'N', name: 'Север', x: 0.00, y:  0.55}, {id: 'NE', name: 'СВ', x: 0.55, y:  0.55},
  {id: 'W',  name: 'Запад', x: -0.55, y: 0.00}, {id: 'C', name: 'Центр', x: 0.00, y: 0.00}, {id: 'E', name: 'Восток', x: 0.55, y: 0.00},
  {id: 'SW', name: 'ЮЗ', x: -0.55, y: -0.55}, {id: 'S', name: 'Юг',    x: 0.00, y: -0.55}, {id: 'SE', name: 'ЮВ', x: 0.55, y: -0.55},
];
let SELECTED_ZONES = ['C'];
let WIFI_CACHE = [];
let ACTIVE_ZONE_NAME = '';
let ARCHIVE_RUN = null;
let STREAM_ATTACHED = false;
let LAST_CROPS_LEN = -1;

function showPage(name) {
  document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.getElementById('page-' + name).classList.add('active');
  document.getElementById('tabBtn-' + name).classList.add('active');
  if (name === 'flight' && !STREAM_ATTACHED) {
    reloadStream();
  }
  if (name === 'archive') refreshRuns();
}

function logConn(msg) {
  const el = document.getElementById('connectLog');
  el.textContent += '\\n' + msg;
  el.scrollTop = el.scrollHeight;
}

// --- Wi-Fi & Connect ---
async function refreshNetInfo() {
  try {
    const r = await fetch('/api/wifi/current');
    const d = await r.json();
    document.getElementById('curNetBox').innerHTML =
      `Текущая Wi-Fi сеть: <b>${d.ssid || 'не определена'}</b><br>` +
      `IP интерфейса Mac (en0): <b>${d.ip_en0 || 'нет'}</b><br>` +
      `Пинг дрона (10.42.0.1): <b style="color:${d.drone_reachable ? '#4ade80' : '#f87171'}">${d.drone_reachable ? 'ДОСТУПЕН ✓' : 'не отвечает ✗'}</b><br>` +
      `Бортовой агент (:8866): <b style="color:${d.agent_alive ? '#4ade80' : '#fbbf24'}">${d.agent_alive ? 'ЗАПУЩЕН ✓' : 'не запущен'}</b>`;
  } catch (e) {}
}

async function scanWifi() {
  const btn = document.getElementById('scanBtn');
  btn.disabled = true; btn.textContent = 'Сканирую...';
  try {
    const r = await fetch('/api/wifi/scan');
    const d = await r.json();
    WIFI_CACHE = d.networks || [];
    renderWifi();
  } finally {
    btn.disabled = false; btn.textContent = '↻ Сканировать Wi-Fi';
  }
}

function renderWifi() {
  const showAll = document.getElementById('showAllWifi').checked;
  const list = document.getElementById('wifiList');
  const filtered = showAll ? WIFI_CACHE : WIFI_CACHE.filter(n => n.is_drone);
  if (!filtered.length) {
    list.innerHTML = `<div style="color:var(--muted);font-size:13px;padding:10px;">Дроны PMINI2-* не найдены в скане. Включите дрон или отметьте «Показать все Wi-Fi».</div>`;
    return;
  }
  list.innerHTML = '';
  filtered.forEach(n => {
    const div = document.createElement('div');
    div.className = 'wifi-item' + (n.is_drone ? ' drone' : '');
    const left = document.createElement('div');
    const title = document.createElement('div');
    title.style.cssText = 'font-weight:700;font-size:13.5px;';
    title.textContent = (n.is_drone ? '🛸 ' : '📶 ') + n.ssid;
    const sub = document.createElement('div');
    sub.style.cssText = 'font-size:11px;color:var(--muted);';
    sub.textContent = `Сигнал: ${n.rssi} dBm` + (n.is_drone ? ' · Геоскан Пионер' : '');
    left.appendChild(title);
    left.appendChild(sub);
    const btn = document.createElement('button');
    btn.className = 'btn ' + (n.is_drone ? 'green' : 'secondary');
    btn.textContent = 'Подключиться';
    btn.onclick = () => connectWifiAndEnter(n.ssid);
    div.appendChild(left);
    div.appendChild(btn);
    list.appendChild(div);
  });
}

async function connectWifiAndEnter(ssid) {
  logConn(`Подключаю Mac к Wi-Fi "${ssid}"...`);
  const r = await fetch('/api/wifi/connect', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ssid, password: document.getElementById('wifiPass').value}),
  });
  const d = await r.json();
  if (!d.ok) { logConn('Ошибка Wi-Fi: ' + (d.error || 'unknown')); return; }
  logConn('Wi-Fi подключён! Запускаю бортовой агент на дроне...');
  await bootstrapAndEnter();
}

async function bootstrapAndEnter() {
  const btn = document.getElementById('directConnBtn');
  btn.disabled = true; btn.textContent = 'Запуск камеры и агента на дроне...';
  logConn('Поднимаю drone_agent.py + камеру MAIN на ' + document.getElementById('droneHost').value + '...');
  try {
    const r = await fetch('/api/drone/connect', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        host: document.getElementById('droneHost').value,
        ssh_pass: document.getElementById('sshPass').value,
      }),
    });
    const d = await r.json();
    if (!d.ok) {
      logConn('Ошибка: ' + (d.error || 'не удалось подключиться'));
      return;
    }
    logConn('ГОТОВО! Бортовой агент и камера запущены. Переход в режим полёта...');
    reloadStream();
    showPage('flight');
  } finally {
    btn.disabled = false; btn.textContent = '⚡ Подключиться к 10.42.0.1 и перейти в полёт';
  }
}

// --- Zones UI ---
function renderZones() {
  const g = document.getElementById('zoneGrid');
  g.innerHTML = '';
  ZONES.forEach(z => {
    const idx = SELECTED_ZONES.indexOf(z.id);
    const b = document.createElement('button');
    b.className = 'zone-btn' + (idx >= 0 ? ' selected' : '') + (ACTIVE_ZONE_NAME === z.name ? ' active-now' : '');
    b.innerHTML = `${z.name}${idx >= 0 ? ' #' + (idx + 1) : ''}<small>(${z.x.toFixed(2)}, ${z.y.toFixed(2)})</small>`;
    b.onclick = () => {
      if (idx >= 0) SELECTED_ZONES.splice(idx, 1);
      else SELECTED_ZONES.push(z.id);
      renderZones();
    };
    g.appendChild(b);
  });
}

function presetZones(mode) {
  if (mode === 'five') SELECTED_ZONES = ['C', 'SW', 'SE', 'NE', 'NW'];
  else if (mode === 'nine') SELECTED_ZONES = ['C', 'SW', 'S', 'SE', 'E', 'NE', 'N', 'NW', 'W'];
  else if (mode === 'center') SELECTED_ZONES = ['C'];
  renderZones();
}

// --- Flight & Gimbal & YOLO controls ---
async function setGimbal(angle) {
  document.getElementById('gimbalBadge').textContent = angle + '°';
  document.getElementById('gimbalSlider').value = angle;
  await fetch('/api/drone/gimbal', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({angle}),
  });
}

async function startZoneMission() {
  if (!SELECTED_ZONES.length) { alert('Выберите хотя бы 1 зону!'); return; }
  const zones = SELECTED_ZONES.map(id => ZONES.find(z => z.id === id));
  const r = await fetch('/api/drone/mission/start', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({
      zones,
      altitude_m: Number(document.getElementById('altInput').value),
      hover_s: Number(document.getElementById('hoverInput').value),
      gimbal_deg: Number(document.getElementById('gimbalSlider').value),
    }),
  });
  const d = await r.json();
  if (!d.ok) alert('Не удалось запустить полёт: ' + (d.error || 'ошибка'));
}

async function emergencyStop() {
  await fetch('/api/drone/mission/stop', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'});
}

async function pushYoloCfg() {
  await fetch('/api/vision/config', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({
      enabled: document.getElementById('yoloEnabled').checked,
      weights: document.getElementById('yoloWeights').value,
      device: document.getElementById('yoloDevice').value,
      conf: Number(document.getElementById('yoloConf').value),
      trash_only: document.getElementById('trashOnly').checked,
    }),
  });
}

function reloadStream() {
  STREAM_ATTACHED = true;
  document.getElementById('liveImg').src = '/stream/video?t=' + Date.now();
}

async function pinTrashNow() {
  const r = await fetch('/api/vision/pin', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'});
  const d = await r.json();
  if (d.ok) renderCrops(d.items || []);
}

async function clearLiveMap() {
  await fetch('/api/vision/clear', {method: 'POST'});
  renderCrops([]);
}

function renderCrops(items) {
  const el = document.getElementById('cropsStrip');
  if (!items.length) {
    el.innerHTML = '<span style="font-size:12px;color:var(--muted);">Нажмите «📸 Снимок + на карту», когда YOLO найдёт объект.</span>';
    return;
  }
  el.innerHTML = items.map(it => `
    <div class="crop-card">
      <img src="${it.crop_url}" alt="${it.class}">
      <b>#${it.id} ${it.class}</b><br>
      (${it.x_m.toFixed(2)}, ${it.y_m.toFixed(2)}) м
    </div>`).join('');
}

// --- Live status polling (every 1s) ---
let MODELS_INIT = false;
async function pollStatus() {
  try {
    const r = await fetch('/api/live/state');
    const d = await r.json();
    const st = d.drone;
    const vis = d.vision;

    if (vis && !MODELS_INIT && vis.available_models) {
      const sel = document.getElementById('yoloWeights');
      sel.innerHTML = vis.available_models.map(m => `<option value="${m}" ${m === vis.yolo_weights ? 'selected' : ''}>${m}</option>`).join('');
      document.getElementById('yoloDevice').value = vis.yolo_device;
      MODELS_INIT = true;
    }

    const hdrConn = document.getElementById('hdrConn');
    if (st && st.fly_state) {
      hdrConn.textContent = 'Дрон подключён (' + d.host + ')';
      hdrConn.className = 'pill green';
      const battStr = st.battery_v ? `${st.battery_v.toFixed(2)}V / ${st.battery_temp_c ?? '?'}°C` : '—';
      document.getElementById('hdrStats').textContent = `АКБ: ${battStr} | ${st.fly_state} | ${st.nav_system}:${st.nav_status}`;
      document.getElementById('tBatt').textContent = battStr;
      document.getElementById('tState').textContent = st.fly_state;
      document.getElementById('tNav').textContent = `${st.nav_system} (${st.nav_status})`;
      const p = st.rel_position || st.position;
      document.getElementById('tPos').textContent = p ? `${p[0].toFixed(2)}, ${p[1].toFixed(2)}, ${p[2].toFixed(2)}` : '—';
      document.getElementById('missionStatus').textContent =
        `Статус: ${st.mission_stage} | Зона: ${st.current_zone || '—'} (${st.zones_done}/${st.zones_total})` +
        (st.last_error ? ` | ⚠ ${st.last_error}` : '');
      if (st.current_zone !== ACTIVE_ZONE_NAME) {
        ACTIVE_ZONE_NAME = st.current_zone || '';
        renderZones();
      }
      if (st.logs && st.logs.length) {
        const lb = document.getElementById('droneLogs');
        lb.textContent = st.logs.join('\\n');
        lb.scrollTop = lb.scrollHeight;
      }
    } else {
      hdrConn.textContent = 'Бортовой агент не запущен';
      hdrConn.className = 'pill';
    }

    if (vis) {
      const cb = document.getElementById('camBadge');
      cb.textContent = vis.stream_connected ? `LIVE · ${vis.vision_fps} FPS · YOLO ${vis.yolo_ms} мс` : (vis.stream_error || 'Нет видеопотока');
      cb.className = vis.stream_connected ? 'pill green' : 'pill';
      const dl = document.getElementById('liveDetList');
      if (vis.detections && vis.detections.length) {
        dl.innerHTML = vis.detections.map(x => `<span class="det-chip">${x.class} ${(x.conf*100).toFixed(0)}%</span>`).join('');
      } else {
        dl.innerHTML = '<span style="font-size:12px;color:var(--muted);">Объекты не найдены</span>';
      }
      if (vis.live_map_items && vis.live_map_items.length !== LAST_CROPS_LEN) {
        LAST_CROPS_LEN = vis.live_map_items.length;
        renderCrops(vis.live_map_items);
      }
    }
  } catch (e) {}
}

// --- Archive page ---
async function refreshRuns() {
  const r = await fetch('/api/runs');
  const d = await r.json();
  const sel = document.getElementById('runSelect');
  sel.innerHTML = '';
  (d.runs || []).forEach(x => {
    const o = document.createElement('option');
    o.value = x.run; o.textContent = x.run;
    sel.appendChild(o);
  });
  const demo = document.createElement('option');
  demo.value = 'DEMO_PREVIEW'; demo.textContent = 'Демо-вылет';
  sel.appendChild(demo);
  await loadSelectedRun();
}

async function loadSelectedRun() {
  const r = await fetch('/api/runs/' + encodeURIComponent(document.getElementById('runSelect').value));
  ARCHIVE_RUN = await r.json();
  renderArchive();
}

function renderArchive() {
  if (!ARCHIVE_RUN) return;
  const view = document.getElementById('viewMode').value;
  const url = (ARCHIVE_RUN.images || {})[view];
  document.getElementById('archiveStage').innerHTML = url
    ? `<img src="${url}?t=${Date.now()}" alt="${view}">`
    : `<span style="color:var(--muted);">Файл ${view} отсутствует для вылета ${ARCHIVE_RUN.run}</span>`;
  document.getElementById('archiveTable').innerHTML = (ARCHIVE_RUN.items || []).map(i =>
    `<tr><td>#${i.id}</td><td>${i.class_name}</td><td>(${i.x_m.toFixed(2)}, ${i.y_m.toFixed(2)})</td><td>${(i.confidence*100).toFixed(0)}%</td></tr>`
  ).join('');
}

document.addEventListener('keydown', e => { if (e.key === 'Escape') emergencyStop(); });

renderZones();
refreshNetInfo();
scanWifi();
setInterval(pollStatus, 1000);
setInterval(refreshNetInfo, 4000);
</script>
</body>
</html>
"""


def make_handler(received_dir: Path, bridge: DroneBridge):
    received_root = received_dir.resolve()

    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, payload: Dict, status: int = 200) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _read_body(self) -> Dict:
            length = int(self.headers.get("Content-Length", "0"))
            return json.loads(self.rfile.read(length) or b"{}")

        def do_GET(self) -> None:
            path = unquote(urlparse(self.path).path)
            if path in ("/", "/index.html"):
                raw = HTML_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            if path == "/api/wifi/current":
                info = get_current_wifi_info()
                info["agent_alive"] = bridge.is_agent_alive()
                self._send_json(info)
                return

            if path == "/api/wifi/scan":
                self._send_json({"networks": scan_wifi_networks()})
                return

            if path == "/api/live/state":
                drone_st = None
                try:
                    drone_st = bridge.agent_get_json("/status", timeout=1.2)
                    bridge.ensure_vision_running()
                except Exception:
                    pass
                self._send_json({"host": bridge.host, "drone": drone_st, "vision": bridge.vision_state()})
                return

            if path == "/stream/video":
                bridge.ensure_vision_running()
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
                self.end_headers()
                try:
                    while True:
                        jpg = bridge.get_mjpeg_frame()
                        if jpg:
                            self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n"
                                             + f"Content-Length: {len(jpg)}\r\n\r\n".encode()
                                             + jpg + b"\r\n")
                            self.wfile.flush()
                            time.sleep(0.05 if bridge._stream_connected else 0.5)
                        else:
                            time.sleep(0.25)
                except (BrokenPipeError, ConnectionResetError, OSError):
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
            path = unquote(urlparse(self.path).path)
            body = self._read_body()
            try:
                if path == "/api/wifi/connect":
                    self._send_json(connect_wifi_network(str(body.get("ssid", "")), str(body.get("password", ""))))
                elif path == "/api/drone/connect":
                    res = bridge.bootstrap_agent(
                        host=str(body.get("host", "10.42.0.1")),
                        ssh_pass=str(body.get("ssh_pass", "geoscan123")),
                    )
                    self._send_json(res, 200 if res.get("ok") else 400)
                elif path == "/api/drone/gimbal":
                    self._send_json(bridge.agent_post_json("/gimbal", {"angle": body.get("angle", -80)}))
                elif path == "/api/drone/led":
                    self._send_json(bridge.agent_post_json("/led", body))
                elif path == "/api/drone/mission/start":
                    self._send_json(bridge.agent_post_json("/mission/start", body))
                elif path == "/api/drone/mission/stop":
                    self._send_json(bridge.agent_post_json("/mission/stop", {}))
                elif path == "/api/vision/config":
                    self._send_json(bridge.configure_yolo(
                        enabled=body.get("enabled"),
                        weights=body.get("weights"),
                        device=body.get("device"),
                        conf=body.get("conf"),
                        trash_only=body.get("trash_only"),
                    ))
                elif path == "/api/vision/pin":
                    self._send_json(bridge.capture_and_pin_detections())
                elif path == "/api/vision/clear":
                    bridge.clear_live_map()
                    self._send_json({"ok": True})
                elif path == "/api/detect":
                    run_name = str(body.get("run", ""))
                    run_dir = (received_root / run_name).resolve()
                    if not run_dir.is_dir() or run_dir.parent != received_root:
                        self._send_json({"error": "Invalid run"}, 400)
                        return
                    script = ROOT / "ground_station" / "vision" / "detect_mosaic.py"
                    cmd = [sys.executable, str(script), str(run_dir),
                           "--weights", str(body.get("weights", "yolo26x.pt")),
                           "--device", str(body.get("device", "auto")),
                           "--mode", str(body.get("mode", "auto"))]
                    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
                    self._send_json({"returncode": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr})
                else:
                    self.send_error(404)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, 500)

        def log_message(self, format: str, *args) -> None:
            return

    return Handler


class ReusableHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True


def main() -> None:
    parser = argparse.ArgumentParser(description="Веб-сервис управления Пионер Мини 2 + Live YOLO26")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--received", type=Path, default=DEFAULT_RECEIVED)
    args = parser.parse_args()

    bridge = DroneBridge()
    server = ReusableHTTPServer((args.host, args.port), make_handler(args.received, bridge))
    print(f"[tech-tsundere | Цундере] Веб-сервис запущен: http://{args.host}:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
