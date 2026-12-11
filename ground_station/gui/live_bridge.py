"""
Мост реального времени V3 между веб-сервисом на ПК/Mac/облаке и БПЛА «Геоскан Пионер Мини 2»:
- Сканирование Wi-Fi сетей дронов (macOS CoreWLAN / Windows netsh / Linux nmcli) и подключение
- Автодеплой и контроль бортового агента pioneer_kit/drone_agent.py (v3-dualcam-softland)
- Фоновая синхронизация вылетов (/runs -> pioneer_kit/received/<run_id>/) после реальных полётов
- 4 режима работы: simulator (3D двухкамерный) | relay (приём/передача Tailscale/Cloud) | direct | offline
- Развязанный высокочастотный двухкамерный видеопоток (MAIN OV13B10 + OPT OV9281 -90° Надир)
  и асинхронный инференс Ultralytics YOLO26 (MPS / CUDA / OpenVINO / NPU / CPU) без блокировки MJPEG
- Camera-Agnostic 3D-проекция находок на пол клетки с пространственной дедупликацией (Spatial NMS 0.28 м)
"""

from __future__ import annotations

import base64
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import http.client
import importlib.util
import json
import math
import os
import platform
import re
import shlex
import socket
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.error import URLError

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ground_station.gui.sim_engine import PioneerSimulator  # noqa: E402
from ground_station.gui.uplink_relay import UplinkRelayClient, normalize_server_url  # noqa: E402
from ground_station.gui.vision_explorer import VisionExplorer  # noqa: E402
from ground_station.mapping.mapper import CameraModel  # noqa: E402
from ground_station.vision.forward_net_scanner import ForwardNetScanner  # noqa: E402

DEFAULT_RECEIVED_DIR = ROOT / "pioneer_kit" / "received"
LIVE_CAPTURES_DIR = DEFAULT_RECEIVED_DIR / "live_session"

AGENT_REQUIRED_VERSION = "v3-dualcam-softland"
MIN_PREFLIGHT_BATTERY_V = 7.42
RELAY_ACTIVE_TTL_S = 4.5
AUTO_PIN_INTERVAL_S = 0.9
SPATIAL_NMS_RADIUS_M = 0.28

DRONE_SSID_RE = re.compile(r"(pmini2|mini2|pioneer|geoscan)", re.IGNORECASE)

COCO_TRASH = {
    "bottle", "cup", "wine glass", "bowl", "fork", "knife", "spoon", "banana", "apple",
    "orange", "sandwich", "pizza", "donut", "cake", "book", "scissors", "toothbrush",
    "cell phone", "remote", "handbag", "backpack", "umbrella", "sports ball", "frisbee",
    "vase", "teddy bear", "mouse", "keyboard", "tie", "suitcase", "broccoli", "carrot", "hot dog",
}

_TAILSCALE_URL_CACHE: Tuple[float, List[str]] = (0.0, [])
_TAILSCALE_CACHE_LOCK = threading.Lock()


def _detect_local_ip() -> Optional[str]:
    """Определяет локальный IPv4 станции без внешних сетевых пакетов."""
    for target in (("10.42.0.1", 80), ("8.8.8.8", 80)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.settimeout(0.2)
            sock.connect(target)
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
        except Exception:
            pass
        finally:
            sock.close()
    return None


def _macos_wifi_device() -> str:
    try:
        out = subprocess.check_output(
            ["networksetup", "-listallhardwareports"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=3,
        )
        m = re.search(r"Hardware Port:\s*(?:Wi-Fi|AirPort)\s*\nDevice:\s*(\w+)", out)
        if m:
            return m.group(1)
    except Exception:
        pass
    return "en0"


# --------------------------------------------------------------------------- Public URL & Wi-Fi Discovery
def discover_public_urls() -> List[str]:
    """
    Обнаруживает активные публичные URL веб-сервиса:
    1. Строки из ROOT / 'public_url.txt' (записывается deploy_tailscale.py / Cloudflare Tunnel).
    2. Self.DNSName из `tailscale status --json`, если Tailscale / Funnel активен (с кэшем 20 с).
    """
    urls: List[str] = []
    pub_file = ROOT / "public_url.txt"
    if pub_file.is_file():
        try:
            for line in pub_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                cleaned = line.strip()
                if not cleaned or cleaned.startswith("#"):
                    continue
                norm = normalize_server_url(cleaned)
                if norm and norm not in urls:
                    urls.append(norm)
        except Exception:
            pass

    now = time.monotonic()
    with _TAILSCALE_CACHE_LOCK:
        cached_ts, cached_ts_urls = _TAILSCALE_URL_CACHE
    if now - cached_ts < 20.0:
        for u in cached_ts_urls:
            if u not in urls:
                urls.append(u)
        return urls

    ts_urls: List[str] = []
    try:
        out = subprocess.check_output(
            ["tailscale", "status", "--json"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=1.5,
        )
        data = json.loads(out)
        backend_state = str(data.get("BackendState") or "")
        self_node = data.get("Self") or {}
        dns_name = str(self_node.get("DNSName") or "").strip().rstrip(".")
        if backend_state == "Running" and dns_name and self_node.get("Online", True) is not False:
            candidate = f"https://{dns_name}"
            ts_urls.append(candidate)
    except Exception:
        pass

    with _TAILSCALE_CACHE_LOCK:
        globals()["_TAILSCALE_URL_CACHE"] = (now, ts_urls)

    for u in ts_urls:
        if u not in urls:
            urls.append(u)
    return urls


def _macos_preferred_all_ssids(dev: Optional[str] = None) -> List[str]:
    """Возвращает список всех ранее подключавшихся на этом Mac Wi-Fi сетей (в порядке недавности)."""
    if platform.system() != "Darwin":
        return []
    wdev = dev or _macos_wifi_device()
    out_ssids: List[str] = []
    try:
        out = subprocess.check_output(
            ["networksetup", "-listpreferredwirelessnetworks", wdev],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=3,
        )
        for line in out.splitlines()[1:]:
            s = line.strip()
            if s:
                out_ssids.append(s)
    except Exception:
        pass
    return out_ssids


def _macos_preferred_drone_ssids(dev: Optional[str] = None) -> List[str]:
    """Возвращает список ранее подключавшихся на этом Mac Wi-Fi сетей дронов (в порядке недавности)."""
    return [s for s in _macos_preferred_all_ssids(dev) if DRONE_SSID_RE.search(s)]


def ping_host(host: str) -> bool:
    sys_name = platform.system()
    if sys_name == "Darwin" and host.startswith("10.42.0."):
        # ЗАЩИТА ОТ ЛОЖНОГО ПИНГА ЧЕРЕЗ СОТОВЫЙ CGNAT (iPhone USB en7 10.0.0.0/8):
        # Пингуем 10.42.0.1 ТОЛЬКО если Wi-Fi интерфейс en0 реально находится в подсети 10.42.0.x!
        dev = _macos_wifi_device()
        try:
            out = subprocess.check_output(["ifconfig", dev], text=True, stderr=subprocess.DEVNULL, timeout=2)
            if "inet 10.42.0." not in out:
                return False
        except Exception:
            return False
        try:
            res = subprocess.run(
                ["ping", "-c", "1", "-W", "800", "-b", dev, host],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2.2,
            )
            return res.returncode == 0
        except Exception:
            return False

    flag = "-n" if sys_name == "Windows" else "-c"
    w_flag = "-w" if sys_name == "Windows" else "-W"
    timeout_val = "800" if sys_name in ("Darwin", "Windows") else "1"
    try:
        res = subprocess.run(
            ["ping", flag, "1", w_flag, timeout_val, host],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=2.2,
        )
        return res.returncode == 0
    except Exception:
        return False


def get_current_wifi_info() -> Dict[str, Any]:
    sys_name = platform.system()
    info: Dict[str, Any] = {
        "ssid": None,
        "ip_en0": None,
        "local_ip": None,
        "wifi_dev": "en0",
        "drone_reachable": False,
        "platform": sys_name,
    }
    if sys_name == "Darwin":
        dev = _macos_wifi_device()
        info["wifi_dev"] = dev
        try:
            out = subprocess.check_output(["ifconfig", dev], text=True, stderr=subprocess.DEVNULL, timeout=2)
            m = re.search(r"inet\s+(\d+\.\d+\.\d+\.\d+)", out)
            if m:
                info["ip_en0"] = m.group(1)
        except Exception:
            pass
        try:
            out = subprocess.check_output(
                ["networksetup", "-getairportnetwork", dev],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=2,
            )
            if "Current Wi-Fi Network:" in out:
                raw_ssid = out.split("Current Wi-Fi Network:", 1)[1].strip()
                if raw_ssid and "<redacted>" not in raw_ssid.lower():
                    info["ssid"] = raw_ssid
        except Exception:
            pass
        if not info["ssid"] and str(info.get("ip_en0") or "").startswith("10.42.0."):
            prefs = _macos_preferred_drone_ssids(dev)
            info["ssid"] = prefs[0] if prefs else "PMINI2 (10.42.0.x)"
    elif sys_name == "Linux":
        try:
            out = subprocess.check_output(
                ["nmcli", "-t", "-f", "ACTIVE,SSID", "dev", "wifi"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=2,
            )
            for line in out.splitlines():
                if line.startswith(("yes:", "да:")):
                    info["ssid"] = line.split(":", 1)[1].strip() or None
                    break
        except Exception:
            pass

    info["local_ip"] = info["ip_en0"] or _detect_local_ip()
    info["drone_reachable"] = ping_host("10.42.0.1")
    return info


def scan_wifi_networks() -> List[Dict[str, Any]]:
    """Возвращает список Wi-Fi сетей рядом, с приоритетом дронов Геоскан Пионер Мини 2."""
    found: Dict[str, int] = {}
    sys_name = platform.system()

    if sys_name == "Darwin":
        swift_code = (
            "import CoreWLAN; "
            "if let i = CWWiFiClient.shared().interface(), "
            "let nets = try? i.scanForNetworks(withName: nil) { "
            'for n in nets { if let s = n.ssid { print("\\(s)\\t\\(n.rssiValue)") } } }'
        )
        try:
            out = subprocess.check_output(["swift", "-e", swift_code], text=True, stderr=subprocess.DEVNULL, timeout=12)
            for line in out.splitlines():
                if "\t" not in line:
                    continue
                ssid, rssi_s = line.rsplit("\t", 1)
                ssid = ssid.strip()
                if not ssid:
                    continue
                try:
                    rssi = int(rssi_s.strip())
                except ValueError:
                    rssi = -90
                if ssid not in found or rssi > found[ssid]:
                    found[ssid] = rssi
        except Exception:
            pass
    elif sys_name == "Windows":
        try:
            out = subprocess.check_output(
                ["netsh", "wlan", "show", "networks", "mode=bssid"],
                text=True,
                errors="ignore",
                timeout=8,
            )
            cur_ssid = None
            for line in out.splitlines():
                m_s = re.search(r"SSID\s+\d+\s*:\s*(.+)", line)
                if m_s:
                    cur_ssid = m_s.group(1).strip()
                    if cur_ssid:
                        found.setdefault(cur_ssid, -70)
                m_q = re.search(r"(Signal|Сигнал)\s*:\s*(\d+)%", line)
                if m_q and cur_ssid:
                    pct = int(m_q.group(2))
                    found[cur_ssid] = max(found.get(cur_ssid, -100), int(-100 + pct * 0.6))
        except Exception:
            pass
    else:
        try:
            out = subprocess.check_output(
                ["nmcli", "-t", "-f", "SSID,SIGNAL", "dev", "wifi", "list"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=8,
            )
            for line in out.splitlines():
                if ":" in line:
                    ssid, sig = line.rsplit(":", 1)
                    if ssid:
                        found[ssid] = max(found.get(ssid, -100), int(-100 + int(sig or 0) * 0.6))
        except Exception:
            pass

    items = []
    for ssid, rssi in found.items():
        is_drone = bool(DRONE_SSID_RE.search(ssid))
        items.append({"ssid": ssid, "rssi": rssi, "is_drone": is_drone})
    items.sort(key=lambda x: (not x["is_drone"], -x["rssi"], x["ssid"].lower()))
    return items


def _macos_corewlan_associate(ssid: str, password: str) -> Tuple[bool, str]:
    """Запасной способ подключения к Wi-Fi через CoreWLAN Swift (обходит networksetup -3938 после скана)."""
    swift_code = (
        "import Foundation; import CoreWLAN; "
        "let args = CommandLine.arguments; "
        "guard args.count >= 2, let iface = CWWiFiClient.shared().interface() else { fputs(\"NO_IFACE\\n\", stderr); exit(2) }; "
        "let target = args[1]; let pwd: String? = (args.count >= 3 && !args[2].isEmpty) ? args[2] : nil; "
        "do { "
        "let nets = try iface.scanForNetworks(withName: target); "
        "guard let net = nets.first else { fputs(\"NOT_FOUND\\n\", stderr); exit(3) }; "
        "try iface.associate(to: net, password: pwd); "
        "print(\"OK\") "
        "} catch { fputs(\"\\(error.localizedDescription)\\n\", stderr); exit(1) }"
    )
    try:
        proc = subprocess.run(
            ["swift", "-e", swift_code, "--", ssid, password],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if proc.returncode == 0 and "OK" in proc.stdout:
            return True, ""
        return False, (proc.stderr or proc.stdout or "").strip()
    except Exception as exc:
        return False, str(exc)


def connect_wifi_network(ssid: str, password: str = "") -> Dict[str, Any]:
    """Подключает Mac/ПК к Wi-Fi сети дрона (с поддержкой связки ключей macOS и CoreWLAN fallback)."""
    ssid = (ssid or "").strip()
    password = password or ""
    if not ssid:
        return {"ok": False, "error": "Не указан SSID сети Wi-Fi"}
    sys_name = platform.system()
    if sys_name == "Darwin":
        cur = get_current_wifi_info()
        if cur.get("ssid") == ssid and (ping_host("10.42.0.1") or not DRONE_SSID_RE.search(ssid)):
            return {
                "ok": True,
                "already_connected": True,
                "ssid": ssid,
                "host": "10.42.0.1",
                "local_ip": cur.get("local_ip"),
                "drone_reachable": bool(cur.get("drone_reachable")),
            }

        dev = _macos_wifi_device()
        preferred_saved = ssid in _macos_preferred_all_ssids(dev)
        cmd_variants: List[List[str]] = []
        if not password:
            cmd_variants.append(["networksetup", "-setairportnetwork", dev, ssid])
        elif preferred_saved and password == "geoscan123":
            cmd_variants.append(["networksetup", "-setairportnetwork", dev, ssid])
            cmd_variants.append(["networksetup", "-setairportnetwork", dev, ssid, password])
        else:
            cmd_variants.append(["networksetup", "-setairportnetwork", dev, ssid, password])
            if preferred_saved:
                cmd_variants.append(["networksetup", "-setairportnetwork", dev, ssid])

        last_err = ""
        connected = False
        for attempt, cmd in enumerate(cmd_variants):
            if attempt > 0:
                time.sleep(1.0)
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=22)
                combined = (proc.stdout + " " + proc.stderr).strip()
                if proc.returncode == 0 and not any(k in proc.stdout for k in ("Failed", "Could not find", "Error")):
                    connected = True
                    last_err = ""
                    break
                last_err = combined or "Ошибка подключения Wi-Fi"
            except Exception as exc:
                last_err = str(exc)

        if not connected:
            time.sleep(0.8)
            cw_ok, cw_err = _macos_corewlan_associate(ssid, password)
            if cw_ok:
                connected = True
                last_err = ""
            elif cw_err and "NOT_FOUND" in cw_err:
                last_err = f"Сеть «{ssid}» не найдена в эфире. Проверьте питание дрона и повторите скан."
            elif cw_err:
                last_err = f"{last_err or cw_err}"

        if not connected:
            if "-3938" in last_err or "-3900" in last_err or "password" in last_err.lower() or "auth" in last_err.lower():
                last_err = (
                    f"Не удалось подключиться к «{ssid}»: неверный пароль Wi-Fi или сеть занята. "
                    "Нажмите значок глаза рядом с паролем, чтобы проверить введённые символы (у каждого PMINI2-* свой пароль на QR-наклейке; оставьте поле пустым для сохранённой сети Mac)."
                )
            return {"ok": False, "error": last_err or f"Не удалось подключиться к «{ssid}»"}

        for _ in range(16):
            if ping_host("10.42.0.1"):
                cur_after = get_current_wifi_info()
                return {
                    "ok": True,
                    "ssid": ssid,
                    "host": "10.42.0.1",
                    "local_ip": cur_after.get("local_ip"),
                    "drone_reachable": True,
                }
            time.sleep(0.5)
        cur_after = get_current_wifi_info()
        return {
            "ok": True,
            "ssid": ssid,
            "host": "10.42.0.1",
            "local_ip": cur_after.get("local_ip"),
            "drone_reachable": False,
            "note": "Wi-Fi подключён, ожидаем отклик борта 10.42.0.1",
        }
    elif sys_name == "Linux":
        cmd = ["nmcli", "dev", "wifi", "connect", ssid]
        if password:
            cmd += ["password", password]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        return {"ok": proc.returncode == 0, "error": proc.stderr.strip(), "ssid": ssid, "host": "10.42.0.1"}
    return {"ok": False, "error": f"Автоподключение Wi-Fi на {sys_name} не поддержано — подключитесь вручную."}


def _bbox_iou(a: Sequence[float], b: Sequence[float]) -> float:
    x1 = max(float(a[0]), float(b[0]))
    y1 = max(float(a[1]), float(b[1]))
    x2 = min(float(a[2]), float(b[2]))
    y2 = min(float(a[3]), float(b[3]))
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, float(a[2]) - float(a[0])) * max(0.0, float(a[3]) - float(a[1]))
    area_b = max(0.0, float(b[2]) - float(b[0])) * max(0.0, float(b[3]) - float(b[1]))
    return inter / max(1e-6, area_a + area_b - inter)


def _ensure_bgr(img: Any) -> Any:
    if img is None:
        return None
    import cv2

    if img.ndim == 2:
        return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    if img.ndim == 3 and img.shape[2] == 1:
        return cv2.cvtColor(img[:, :, 0], cv2.COLOR_GRAY2BGR)
    return img


# --------------------------------------------------------------------------- Live V3 Drone + Dual-Cam YOLO26 Bridge
class DroneBridge:
    def __init__(self, received_dir: Optional[Path] = None, sim_enabled: bool = False) -> None:
        self.received_dir = (received_dir or DEFAULT_RECEIVED_DIR).resolve()
        self.live_captures_dir = self.received_dir / "live_session"

        self.host = "10.42.0.1"
        self.agent_port = 8866
        self.ssh_user = "pioneermini"
        self.ssh_pass = "geoscan123"
        self._last_wifi_ssid: str = ""
        self._last_wifi_pass: str = "geoscan123"
        self._agent_proc: Optional[subprocess.Popen] = None
        self._agent_tail: deque[str] = deque(maxlen=40)
        self._lock = threading.Lock()

        # 1. Interactive 3D Dual-Camera Simulator
        self.sim = PioneerSimulator()
        self.sim_enabled: bool = bool(sim_enabled)

        # 2. Cloud Relay Receiver (public server accepting POST /api/relay/push)
        self._relay_lock = threading.Lock()
        self._relay_cmd_cond = threading.Condition(self._relay_lock)
        self._relay_last_ts: float = 0.0
        self._relay_status: Optional[Dict[str, Any]] = None
        self._relay_main_bgr: Any = None
        self._relay_opt_bgr: Any = None
        self._relay_main_ts: float = 0.0
        self._relay_opt_ts: float = 0.0
        self._relay_cmd_queue: deque[Dict[str, Any]] = deque(maxlen=50)
        self._relay_cmd_results: Dict[str, Any] = {}
        self._relay_wifi_current: Optional[Dict[str, Any]] = None
        self._relay_wifi_networks: Optional[List[Dict[str, Any]]] = None
        self._relay_wifi_scan_ts: float = 0.0

        # 3. Cloud Relay Client (field laptop streaming up to public server)
        self.relay_client = UplinkRelayClient(
            host_command_handler=self._execute_local_host_command,
            host_state_provider=self._collect_local_host_state,
        )

        # Direct physical drone status cache & background outbox sync
        self._direct_last_ts: float = 0.0
        self._direct_fail_ts: float = 0.0
        self._direct_status: Optional[Dict[str, Any]] = None
        self._prev_mission_active: bool = False
        self._outbox_wake = threading.Event()
        self._closed = False
        self._auto_bootstrapping = False
        self._last_auto_bootstrap_ts: float = -100.0
        self._outbox_thread = threading.Thread(target=self._outbox_sync_loop, name="bridge-outbox-sync", daemon=True)
        self._outbox_thread.start()
        self._autoboot_thread = threading.Thread(target=self._auto_bootstrap_loop, name="bridge-auto-bootstrap", daemon=True)
        self._autoboot_thread.start()

        # Live Vision + Async YOLO26 state
        self._cached_devices: Optional[List[str]] = None
        self.yolo_enabled: bool = True
        self.yolo_target: str = "both"  # "main" | "opt" | "both"
        self.yolo_weights: str = self._pick_default_weights()
        self.yolo_device: str = self._pick_default_device()
        self.yolo_conf: float = 0.30
        self.trash_only: bool = False
        self.auto_pin: bool = True
        self._last_auto_pin_ts: float = 0.0

        self._model: Any = None
        self._model_key: Tuple[str, str] = ("", "")
        self._model_is_openvino: bool = False
        self._model_lock = threading.Lock()

        self._frame_lock = threading.Lock()
        self._main_cond = threading.Condition(self._frame_lock)
        self._opt_cond = threading.Condition(self._frame_lock)
        self._main_seq: int = 0
        self._opt_seq: int = 0

        self._latest_main_mjpeg: Optional[bytes] = None
        self._latest_mjpeg: Optional[bytes] = None
        self._latest_opt_mjpeg: Optional[bytes] = None
        self._raw_main_bgr: Any = None
        self._raw_opt_bgr: Any = None
        self._latest_raw_bgr: Any = None
        self._sim_main_dets: List[Dict[str, Any]] = []
        self._sim_opt_dets: List[Dict[str, Any]] = []
        self._detections_main: List[Dict[str, Any]] = []
        self._detections_opt: List[Dict[str, Any]] = []
        self._yolo_ready: bool = False
        self._last_stream_view_ts: float = 0.0

        self._main_fps: float = 0.0
        self._opt_fps: float = 0.0
        self._vision_fps: float = 0.0
        self._yolo_ms: float = 0.0
        self._main_connected: bool = False
        self._opt_connected: bool = False
        self._stream_connected: bool = False
        self._stream_error: str = ""
        self._forward_guard: Dict[str, Any] = {
            "net_ahead_m": None,
            "status": "clear",
            "obstacle_ahead": False,
            "obstacles": [],
        }

        self._placeholder_main_jpeg: Optional[bytes] = None
        self._placeholder_opt_jpeg: Optional[bytes] = None

        self._vision_running: bool = False
        self._capture_thread: Optional[threading.Thread] = None
        self._yolo_thread: Optional[threading.Thread] = None

        # Зафиксированные на карте объекты в текущей живой сессии (с Spatial NMS)
        self._map_lock = threading.Lock()
        self.live_map_items: List[Dict[str, Any]] = []
        self._live_mosaic_canvas: Any = None
        self._live_mosaic_dist: Any = None
        self._live_mosaic_jpeg: Optional[bytes] = None
        self._live_mosaic_frames: int = 0
        self._last_mosaic_ts: float = 0.0

        # Визуальный сканер сетки/препятствий передней камеры MAIN и автономный исследователь + 3D-карта
        self._net_scanner = ForwardNetScanner()
        self.explorer = VisionExplorer(self, self.received_dir)

        # Офлайн демо-воспроизведение реальных полётов и датасета команды для защиты проекта
        self._replay_lock = threading.Lock()
        self.replay_source: str = "none"  # "none" | "team_nadir" | "team_wide" | "drone_dualcam" | "dataset_gallery"
        self._replay_cap: Any = None
        self._replay_cap_path: str = ""
        self._replay_gallery_paths: List[Path] = []
        self._replay_gallery_idx: int = 0
        self._replay_gallery_ts: float = 0.0
        self._replay_last_frame: Any = None

        if self.sim_enabled:
            self.ensure_vision_running()

    def _load_control_token(self) -> str:
        tok = os.environ.get("DRONE_CONTROL_TOKEN", "").strip()
        if tok:
            return tok
        tok_file = os.environ.get("DRONE_CONTROL_TOKEN_FILE", "").strip()
        if tok_file:
            p = Path(tok_file).expanduser()
            if p.is_file():
                try:
                    return p.read_text(encoding="utf-8").strip()
                except Exception:
                    pass
        return ""

    def close(self) -> None:
        self._closed = True
        self._vision_running = False
        try:
            if self.explorer.active:
                self.explorer.stop()
        except Exception:
            pass
        self.sim._running = False
        with self._replay_lock:
            if self._replay_cap is not None:
                try:
                    self._replay_cap.release()
                except Exception:
                    pass
                self._replay_cap = None
        self._outbox_wake.set()
        try:
            self.relay_client.stop()
        except Exception:
            pass
        with self._frame_lock:
            self._main_cond.notify_all()
            self._opt_cond.notify_all()
        with self._relay_cmd_cond:
            self._relay_cmd_cond.notify_all()

    # ------------------------------------------------------------------ Hardware & Models Discovery
    def available_devices(self) -> List[str]:
        if self._cached_devices is not None:
            return list(self._cached_devices)

        has_ov = False
        try:
            has_ov = importlib.util.find_spec("openvino") is not None
        except Exception:
            has_ov = False

        devices: List[str] = ["openvino:cpu", "intel:npu", "cpu", "auto"] if has_ov else ["cpu", "auto"]
        try:
            import torch

            if platform.system() == "Linux" and not torch.cuda.is_available():
                opt_threads = int(os.environ.get("TORCH_NUM_THREADS") or max(2, os.cpu_count() or 4))
                torch.set_num_threads(max(1, opt_threads))

            if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
                devices = (["openvino:cpu", "mps", "cpu", "auto"] if has_ov else ["mps", "cpu", "auto"])
            elif torch.cuda.is_available():
                devices = (["cuda:0", "openvino:cpu", "cpu", "auto"] if has_ov else ["cuda:0", "cpu", "auto"])
        except Exception:
            pass

        self._cached_devices = devices
        return list(devices)

    def _pick_default_device(self) -> str:
        devs = self.available_devices()
        return devs[0] if devs else "cpu"

    def _pick_default_weights(self) -> str:
        dev = self._pick_default_device().lower()
        # Приоритет #1: обученная 4-классовая модель команды (metal, other, paper, plastic)
        has_ov = False
        try:
            has_ov = importlib.util.find_spec("openvino") is not None
        except Exception:
            has_ov = False
        if has_ov and (ROOT / "AICode/team_best_4class_openvino_model").exists():
            return "AICode/team_best_4class_openvino_model"
        if (ROOT / "AICode/team_best_4class.pt").exists():
            return "AICode/team_best_4class.pt"
        if has_ov and (ROOT / "AICode/best_int8_openvino_model").exists():
            return "AICode/best_int8_openvino_model"
        if dev.startswith("cuda"):
            candidates = (
                "yolo26x.pt",
                "yolo26n.pt",
            )
        elif "openvino" in dev or dev.startswith("intel"):
            candidates = (
                "AICode/best_int8_openvino_model",
                "yolo26n_int8_openvino_model",
                "yolo26x_int8_openvino_model",
                "AICode/yolo26x_int8_openvino_model",
                "yolo26n_openvino_model",
                "yolo26x_openvino_model",
                "yolo26n.pt",
                "yolo26x.pt",
            )
        else:
            candidates = (
                "yolo26n.pt",
                "yolo26x.pt",
            )
        for cand in candidates:
            if (ROOT / cand).exists():
                return cand
        return "yolo26x.pt"

    def available_models(self) -> List[str]:
        found: List[str] = []
        for p in sorted(ROOT.glob("yolo26*.pt")):
            found.append(p.name)
        for p in sorted(ROOT.glob("*openvino_model")):
            if p.is_dir():
                found.append(p.name)
        ai_dir = ROOT / "AICode"
        if ai_dir.is_dir():
            for p in sorted(ai_dir.glob("*.pt")):
                rel = f"AICode/{p.name}"
                if rel not in found:
                    found.append(rel)
            for p in sorted(ai_dir.glob("*openvino_model")):
                if p.is_dir():
                    rel = f"AICode/{p.name}"
                    if rel not in found:
                        found.append(rel)
        for d in ("yolo26x.pt", "yolo26n.pt"):
            if d not in found:
                found.append(d)
        return found

    # ------------------------------------------------------------------ Operating Modes (Simulator / Relay / Direct / Offline)
    def is_relay_receiving(self) -> bool:
        return (time.time() - self._relay_last_ts) < RELAY_ACTIVE_TTL_S

    def get_mode(self) -> str:
        if self.sim_enabled:
            return "simulator"
        if self.is_relay_receiving():
            return "relay"
        if (time.time() - self._direct_last_ts) < 3.5 or self.is_agent_alive():
            return "direct"
        return "offline"

    def toggle_simulator(self, enabled: bool) -> Dict[str, Any]:
        self.sim_enabled = bool(enabled)
        if not self.sim_enabled:
            with self._replay_lock:
                self.replay_source = "none"
                if self._replay_cap is not None:
                    try:
                        self._replay_cap.release()
                    except Exception:
                        pass
                    self._replay_cap = None
                    self._replay_cap_path = ""
        self._yolo_ready = False
        self.ensure_vision_running()
        return {
            "ok": True,
            "enabled": self.sim_enabled,
            "sim_enabled": self.sim_enabled,
            "replay_source": self.replay_source,
            "mode": self.get_mode(),
        }

    def configure_replay(self, source: str = "none") -> Dict[str, Any]:
        """
        Переключает источник живого видеопотока для офлайн-защиты проекта без физического дрона:
        - 'none' / 'sim': интерактивный 2-камерный 3D-симулятор с реальной текстурой арены
        - 'team_nadir': реальный видеопролёт команды над клеткой (team_flight_nadir.mp4)
        - 'team_wide': реальное обзорное видео полёта в клетке (team_flight_wide.mp4)
        - 'drone_dualcam': запись двухкамерного вылета БПЛА (demo_dualcam_yolo_*.mp4)
        - 'dataset_gallery': фотогалерея датасета команды с живым распознаванием 4 фракций YOLO
        """
        req = str(source or "none").strip().lower()
        if req in ("sim", "off", ""):
            req = "none"
        allowed = ("none", "team_nadir", "team_wide", "drone_dualcam", "dataset_gallery")
        if req not in allowed:
            return {"ok": False, "error": f"Неизвестный источник демо: {req}"}

        with self._replay_lock:
            was_same_gallery = (req == "dataset_gallery" and self.replay_source == "dataset_gallery")
            if self._replay_cap is not None and req != self.replay_source:
                try:
                    self._replay_cap.release()
                except Exception:
                    pass
                self._replay_cap = None
                self._replay_cap_path = ""
                self._replay_last_frame = None

            self.replay_source = req
            if req == "dataset_gallery":
                ds_dir = ROOT / "pioneer_kit" / "demo_media" / "dataset_frames"
                self._replay_gallery_paths = sorted(ds_dir.glob("*.jpg")) if ds_dir.is_dir() else []
                if was_same_gallery and self._replay_gallery_paths:
                    self._replay_gallery_idx = (self._replay_gallery_idx + 1) % len(self._replay_gallery_paths)
                self._replay_gallery_ts = time.monotonic()
                self._replay_last_frame = None

        self.sim_enabled = True
        self.yolo_enabled = True
        self._yolo_ready = False
        self.ensure_vision_running()
        return {
            "ok": True,
            "replay_source": self.replay_source,
            "sim_enabled": self.sim_enabled,
            "gallery_index": self._replay_gallery_idx,
            "gallery_count": len(self._replay_gallery_paths),
        }

    def _read_replay_frames(self) -> Tuple[Any, Any, str]:
        """Возвращает (main_bgr, opt_bgr, mode_label) для активного демо-режима."""
        import cv2

        with self._replay_lock:
            src = self.replay_source
            if src == "dataset_gallery":
                if not self._replay_gallery_paths:
                    ds_dir = ROOT / "pioneer_kit" / "demo_media" / "dataset_frames"
                    self._replay_gallery_paths = sorted(ds_dir.glob("*.jpg")) if ds_dir.is_dir() else []
                paths = self._replay_gallery_paths
                if not paths:
                    return None, None, "DATASET"
                now_m = time.monotonic()
                if self._replay_last_frame is None or (now_m - self._replay_gallery_ts) >= 3.4:
                    if self._replay_last_frame is not None:
                        self._replay_gallery_idx = (self._replay_gallery_idx + 1) % len(paths)
                    self._replay_gallery_ts = now_m
                    p = paths[self._replay_gallery_idx % len(paths)]
                    img = cv2.imread(str(p), cv2.IMREAD_COLOR)
                    if img is not None:
                        self._replay_last_frame = cv2.resize(img, (1080, 720), interpolation=cv2.INTER_AREA)
                frm = self._replay_last_frame.copy() if self._replay_last_frame is not None else None
                idx_lbl = (self._replay_gallery_idx % len(paths)) + 1
                return frm, frm, f"DATASET {idx_lbl}/{len(paths)}"

            video_map = {
                "team_nadir": (ROOT / "pioneer_kit" / "demo_media" / "team_flight_nadir.mp4", "TEAM FLIGHT"),
                "team_wide": (ROOT / "pioneer_kit" / "demo_media" / "team_flight_wide.mp4", "ARENA VIDEO"),
                "drone_dualcam": (
                    ROOT / "pioneer_kit" / "received" / "live_session" / "demo_dualcam_yolo_20261211_172652.mp4",
                    "UAV RECORD",
                ),
            }
            entry = video_map.get(src)
            if not entry or not entry[0].is_file():
                return None, None, "SIM 3D"
            vpath, lbl = entry
            if self._replay_cap is None or self._replay_cap_path != str(vpath):
                if self._replay_cap is not None:
                    try:
                        self._replay_cap.release()
                    except Exception:
                        pass
                self._replay_cap = cv2.VideoCapture(str(vpath))
                self._replay_cap_path = str(vpath)

            ok, frame = self._replay_cap.read()
            if not ok or frame is None:
                self._replay_cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, frame = self._replay_cap.read()
            if not ok or frame is None:
                return None, None, lbl

            if src == "drone_dualcam" and frame.shape[1] >= frame.shape[0] * 1.85:
                mid = frame.shape[1] // 2
                left_m = cv2.resize(frame[:, :mid], (1080, 720), interpolation=cv2.INTER_LINEAR)
                right_o = cv2.resize(frame[:, mid:], (1280, 800), interpolation=cv2.INTER_LINEAR)
                return left_m, right_o, lbl

            main_f = cv2.resize(frame, (1080, 720), interpolation=cv2.INTER_LINEAR)
            opt_f = cv2.resize(frame, (1280, 800), interpolation=cv2.INTER_LINEAR)
            return main_f, opt_f, lbl

    def configure_relay_client(self, enabled: bool, server_url: str = "") -> Dict[str, Any]:
        if enabled:
            my_host = platform.node().lower().split(".")[0].replace("v2", "")
            norm_u = (server_url or "").lower()
            if (my_host and len(my_host) >= 5 and my_host in norm_u) or self.is_relay_receiving():
                return {
                    "ok": False,
                    "enabled": False,
                    "error": "Этот сервер уже принимает облачную трансляцию от вашего Mac! Включать отправку самому себе не нужно.",
                }
            res = self.relay_client.start(
                server_url=server_url,
                drone_host=self.host,
                drone_port=self.agent_port,
            )
            status = self.relay_client.get_status()
            return {"ok": bool(res.get("ok", False)), "enabled": status["running"], **res}
        self.relay_client.stop()
        status = self.relay_client.get_status()
        return {"ok": True, "enabled": status["running"], **status}

    def ingest_relay_push(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Принимает пакет телеметрии + кадров MAIN/OPT от полевого UplinkRelayClient и отдаёт очередь команд."""
        import cv2
        import numpy as np

        expected_token = os.environ.get("RELAY_TOKEN", "").strip()
        if expected_token and str(payload.get("token") or "") != expected_token:
            return {"ok": False, "error": "Invalid relay token", "commands": []}

        main_bgr = None
        opt_bgr = None

        main_b64 = payload.get("main_b64")
        if isinstance(main_b64, str) and main_b64:
            try:
                raw_main = base64.b64decode(main_b64)
                buf_main = np.frombuffer(raw_main, dtype=np.uint8)
                main_bgr = _ensure_bgr(cv2.imdecode(buf_main, cv2.IMREAD_COLOR))
            except Exception:
                main_bgr = None

        opt_b64 = payload.get("opt_b64")
        if isinstance(opt_b64, str) and opt_b64:
            try:
                raw_opt = base64.b64decode(opt_b64)
                buf_opt = np.frombuffer(raw_opt, dtype=np.uint8)
                opt_bgr = _ensure_bgr(cv2.imdecode(buf_opt, cv2.IMREAD_UNCHANGED))
            except Exception:
                opt_bgr = None

        raw_status = payload.get("status")
        cmd_results = payload.get("cmd_results")

        with self._relay_cmd_cond:
            now_ts = time.time()
            self._relay_last_ts = now_ts
            if isinstance(raw_status, dict):
                if self.sim_enabled:
                    self.sim_enabled = False
                st_copy = dict(raw_status)
                st_copy["source"] = "relay"
                self._relay_status = st_copy
            elif "status" in payload and raw_status is None:
                self._relay_status = None
                self._relay_main_bgr = None
                self._relay_opt_bgr = None
                self._relay_main_ts = 0.0
                self._relay_opt_ts = 0.0

            if main_bgr is not None:
                self._relay_main_bgr = main_bgr
                self._relay_main_ts = now_ts
            if opt_bgr is not None:
                self._relay_opt_bgr = opt_bgr
                self._relay_opt_ts = now_ts

            hw_cur = payload.get("host_wifi_current")
            if isinstance(hw_cur, dict):
                self._relay_wifi_current = dict(hw_cur)
            hw_nets = payload.get("host_wifi_networks")
            if isinstance(hw_nets, list):
                self._relay_wifi_networks = list(hw_nets)
                self._relay_wifi_scan_ts = time.time()

            if isinstance(cmd_results, list):
                for item in cmd_results:
                    if isinstance(item, dict) and item.get("id"):
                        self._relay_cmd_results[str(item["id"])] = item
                if len(self._relay_cmd_results) > 200:
                    excess = len(self._relay_cmd_results) - 200
                    for k in list(self._relay_cmd_results.keys())[:excess]:
                        self._relay_cmd_results.pop(k, None)

            queued_cmds = list(self._relay_cmd_queue)
            self._relay_cmd_queue.clear()
            self._relay_cmd_cond.notify_all()

        self.ensure_vision_running()
        return {"ok": True, "commands": queued_cmds}

    # ------------------------------------------------------------------ HTTP Proxy & Unified Command Routing
    def _agent_url(self, path: str) -> str:
        return f"http://{self.host}:{self.agent_port}{path}"

    def _drone_http_request(
        self,
        method: str,
        path: str,
        body: Optional[bytes] = None,
        headers: Optional[Dict[str, str]] = None,
        timeout: float = 2.0,
    ) -> Tuple[int, bytes]:
        """Потокобезопасный прямой HTTP-запрос к борту без системных/VPN прокси и глобального urllib OPENER."""
        norm_path = path if path.startswith("/") else f"/{path}"
        req_headers: Dict[str, str] = {"Connection": "close"}
        if headers:
            req_headers.update(headers)
        if body is not None and "Content-Length" not in req_headers:
            req_headers["Content-Length"] = str(len(body))
        conn = http.client.HTTPConnection(self.host, self.agent_port, timeout=timeout)
        try:
            conn.request(method.upper(), norm_path, body=body, headers=req_headers)
            resp = conn.getresponse()
            data = resp.read()
            return int(resp.status), data
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def agent_get_json(self, path: str, timeout: float = 2.0) -> Dict[str, Any]:
        status, raw = self._drone_http_request("GET", path, timeout=timeout)
        if status >= 400:
            raise http.client.HTTPException(f"HTTP {status} for GET {path}")
        return json.loads(raw.decode("utf-8"))

    def agent_post_json(self, path: str, payload: Dict[str, Any], timeout: float = 5.0) -> Dict[str, Any]:
        raw = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        token = self._load_control_token()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        status, resp_bytes = self._drone_http_request(
            "POST",
            path,
            body=raw,
            headers=headers,
            timeout=timeout,
        )
        if status >= 400:
            try:
                err_body = resp_bytes.decode("utf-8", errors="replace")
                parsed = json.loads(err_body)
                if isinstance(parsed, dict):
                    parsed["ok"] = False
                    if "error" not in parsed:
                        parsed["error"] = f"HTTP {status}"
                    return parsed
            except Exception:
                pass
            err_text = resp_bytes.decode("utf-8", errors="replace").strip()[:200]
            return {"ok": False, "error": f"HTTP {status}: {err_text}" if err_text else f"HTTP {status}"}
        return json.loads(resp_bytes.decode("utf-8"))

    @staticmethod
    def _is_airborne_status(st: Optional[Dict[str, Any]]) -> bool:
        if not isinstance(st, dict):
            return False
        fstate = str(st.get("flight_state") or st.get("fly_state") or "").strip().upper()
        if fstate in ("IN_SKY", "TAKING_OFF", "LANDING", "ARMED"):
            return True
        return bool(st.get("mission_active") or st.get("manual_hover_active"))

    def is_agent_alive(self, timeout: float = 1.8) -> bool:
        try:
            st = self.agent_get_json("/status", timeout=timeout)
            self._direct_status = st
            self._direct_last_ts = time.time()
            return True
        except Exception:
            self._direct_fail_ts = time.time()
            return False

    def get_drone_status(self) -> Optional[Dict[str, Any]]:
        """Возвращает актуальный словарь телеметрии дрона для активного режима (simulator | relay | direct)."""
        st: Optional[Dict[str, Any]] = None
        if self.sim_enabled:
            st = self.sim.get_status()
            self.ensure_vision_running()
        elif self.is_relay_receiving():
            self.ensure_vision_running()
            with self._relay_lock:
                st = dict(self._relay_status) if isinstance(self._relay_status, dict) else None
        else:
            try:
                st = self.agent_get_json("/status", timeout=1.5)
                now_mission = bool(st.get("mission_active"))
                if self._prev_mission_active and not now_mission:
                    self._outbox_wake.set()
                self._prev_mission_active = now_mission
                self._direct_status = st
                self._direct_last_ts = time.time()
                self.ensure_vision_running()
            except Exception:
                self._direct_fail_ts = time.time()
                st = None

        if isinstance(st, dict) and "servo_holds" in st and "servo_heartbeat" not in st:
            st["servo_heartbeat"] = st["servo_holds"]
        return st

    def get_preflight_summary(self, status: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Единая предполётная сводка готовности БПЛА к взлёту для всех 4 режимов
        (simulator | relay | direct | offline).
        """
        st: Optional[Dict[str, Any]] = status if isinstance(status, dict) else None
        if self.sim_enabled:
            mode = "simulator"
            if st is None:
                st = self.sim.get_status()
        elif self.is_relay_receiving():
            mode = "relay"
            if st is None:
                with self._relay_lock:
                    st = dict(self._relay_status) if isinstance(self._relay_status, dict) else None
        else:
            if st is None:
                if isinstance(self._direct_status, dict) and (time.time() - self._direct_last_ts) < 3.5:
                    st = dict(self._direct_status)
                elif (time.time() - self._direct_fail_ts) >= 2.0 and self.is_agent_alive(timeout=1.0):
                    st = dict(self._direct_status) if isinstance(self._direct_status, dict) else None
            mode = "direct" if isinstance(st, dict) else "offline"

        blockers: List[str] = []
        if mode == "offline":
            blockers.append(f"Нет связи с бортом {self.host}:{self.agent_port} — подключите Wi-Fi PMINI2-*")
            return {
                "ready_to_fly": False,
                "mode": mode,
                "blockers": blockers,
                "checks": {"link": False, "battery": False, "nav_opt": False, "cameras": False},
            }

        if mode == "relay" and not isinstance(st, dict):
            blockers.append("Облачный релей активен, но нет связи с бортовым агентом БПЛА (10.42.0.1:8866)")
            return {
                "ready_to_fly": False,
                "mode": mode,
                "blockers": blockers,
                "checks": {"link": False, "battery": False, "nav_opt": False, "cameras": False},
            }

        assert isinstance(st, dict)
        is_sim = mode == "simulator" or bool(st.get("is_simulator"))

        # 1. Link check
        link_ok = bool(st.get("connected", True) is not False)
        if not link_ok:
            blockers.append("Нет связи с автопилотом БПЛА")

        # 2. Battery check
        bv: Optional[float] = None
        raw_bv = st.get("battery_v")
        if raw_bv is None and isinstance(st.get("battery"), (list, tuple)) and st["battery"]:
            raw_bv = st["battery"][0]
        if raw_bv is not None:
            try:
                f_bv = float(raw_bv)
                if math.isfinite(f_bv) and f_bv > 0.0:
                    bv = f_bv
            except (TypeError, ValueError):
                bv = None

        if bv is None:
            battery_ok = is_sim
            if not battery_ok:
                blockers.append("Нет телеметрии напряжения АКБ")
        elif bv < MIN_PREFLIGHT_BATTERY_V:
            battery_ok = False
            blockers.append(f"Низкий заряд АКБ ({bv:.2f} В < {MIN_PREFLIGHT_BATTERY_V:.2f} В) — замените аккумулятор")
        else:
            battery_ok = True

        # 3. Optical flow / LPS local navigation check
        nav_sys = str(st.get("nav_system") or ("OPT" if is_sim else "UNKNOWN")).strip().upper()
        nav_st = str(st.get("nav_status") or ("OK" if is_sim else "UNKNOWN")).strip().upper()
        sys_valid = nav_sys in ("OPT", "LPS") or ("nav_system" not in st and nav_st == "OK")
        status_valid = nav_st in ("OK", "READY", "STABLE", "ACTIVE", "GOOD", "TRACKING")
        nav_ok = bool(sys_valid and status_valid)
        if not nav_ok:
            disp_sys = nav_sys if nav_sys else "OPT"
            disp_st = nav_st if nav_st else "NO_DATA"
            blockers.append(f"Оптический поток {disp_sys}: {disp_st} — осветите текстурный пол под нижней камерой")

        # 4. Dual cameras (MAIN + OPT) check
        with self._frame_lock:
            bridge_main_conn = self._main_connected
            bridge_opt_conn = self._opt_connected
        shm_main_bad = st.get("main_shm_ready") is False
        shm_opt_bad = st.get("opt_shm_ready") is False

        if is_sim:
            main_ok = bool(st.get("camera_ok", True)) and not shm_main_bad
            opt_ok = bool(st.get("opt_camera_ok", True)) and not shm_opt_bad
        else:
            main_ok = (bool(st["camera_ok"]) if "camera_ok" in st else bridge_main_conn) and not shm_main_bad
            opt_ok = (bool(st["opt_camera_ok"]) if "opt_camera_ok" in st else bridge_opt_conn) and not shm_opt_bad

        cameras_ok = bool(main_ok and opt_ok)
        if not cameras_ok:
            if not main_ok and not opt_ok:
                blockers.append("Камеры MAIN и OPT ещё не отдают видеокадры")
            elif not opt_ok:
                blockers.append("Нижняя камера OPT (-90°) не готова (проверьте /tmp/optcamera)")
            else:
                blockers.append("Курсовая камера MAIN не готова (проверьте /tmp/maincamera)")

        # Flight / mission state blockers
        fstate = str(st.get("flight_state") or st.get("fly_state") or "ON_LAND").strip().upper()
        if st.get("mission_active"):
            blockers.append("Выполняется активная миссия")
        elif fstate in ("IN_SKY", "TAKING_OFF", "LANDING", "ARMED"):
            blockers.append(f"Дрон уже находится в полётном режиме ({fstate})")
        elif not is_sim and fstate not in ("ON_LAND", ""):
            blockers.append(f"Автопилот не подтвердил нахождение на земле ({fstate})")

        ready_to_fly = bool(link_ok and battery_ok and nav_ok and cameras_ok and len(blockers) == 0)
        return {
            "ready_to_fly": ready_to_fly,
            "mode": mode,
            "blockers": blockers,
            "checks": {
                "link": link_ok,
                "battery": battery_ok,
                "nav_opt": nav_ok,
                "cameras": cameras_ok,
            },
        }

    def command_drone(self, path: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Единый маршрутизатор команд БПЛА (/gimbal, /gimbal/sweep, /led, /flight/takeoff,
        /flight/nudge, /mission/start, /mission/stop) для Simulator, Cloud Relay и Direct режимов.
        """
        body = dict(payload or {})
        norm_path = path if path.startswith("/") else f"/{path}"

        if norm_path == "/flight/nudge":
            body = {
                "fwd_m": float(body.get("fwd_m", body.get("dfwd", 0.0)) or 0.0),
                "right_m": float(body.get("right_m", body.get("dright", 0.0)) or 0.0),
                "up_m": float(body.get("up_m", body.get("dz_m", body.get("dz", 0.0))) or 0.0),
                "yaw_deg": float(body.get("yaw_deg", body.get("dyaw_deg", body.get("dyaw", 0.0))) or 0.0),
            }

        # 1. Simulator Mode
        if self.sim_enabled:
            self.ensure_vision_running()
            if norm_path == "/gimbal":
                return self.sim.set_gimbal(float(body.get("angle", -80.0)))
            if norm_path == "/gimbal/sweep":
                return self.sim.sweep_gimbal()
            if norm_path == "/led":
                r = float(body.get("r", 0.0))
                g = float(body.get("g", 0.0))
                b = float(body.get("b", 0.0))
                self.sim.log(f"LED -> RGB({r:.1f}, {g:.1f}, {b:.1f})")
                return {"ok": True}
            if norm_path == "/flight/start_point":
                from pioneer_kit.drone_agent import normalize_start_pos

                try:
                    sf, sr = normalize_start_pos(
                        body.get("start_pos") if "start_pos" in body else body,
                        default=tuple(self.sim.start_nose),
                    )
                except (TypeError, ValueError) as exc:
                    return {"ok": False, "error": str(exc)}
                return self.sim.set_start_point(sf, sr)
            if norm_path == "/flight/takeoff":
                return self.sim.takeoff_hover(
                    float(body.get("altitude_m", 1.25)),
                    start_pos=body.get("start_pos"),
                )
            if norm_path == "/flight/nudge":
                return self.sim.nudge(
                    fwd_m=body["fwd_m"],
                    right_m=body["right_m"],
                    up_m=body["up_m"],
                    yaw_deg=body["yaw_deg"],
                )
            if norm_path == "/flight/obstacle_brake":
                return self.sim.obstacle_brake(body.get("reason"))
            if norm_path == "/mission/start":
                try:
                    gimbal_deg = (
                        float(self.sim.target_gimbal_deg)
                        if body.get("gimbal_deg") is None
                        else float(body["gimbal_deg"])
                    )
                    return self.sim.start_mission(
                        zones=body.get("zones", []),
                        altitude_m=float(body.get("altitude_m", 1.35)),
                        hover_s=float(body.get("hover_s", 2.0)),
                        gimbal_deg=gimbal_deg,
                        start_pos=body.get("start_pos"),
                        nose_first=bool(body.get("nose_first", True)),
                    )
                except (TypeError, ValueError) as exc:
                    return {"ok": False, "error": str(exc)}
            if norm_path in ("/mission/stop", "/land"):
                return self.sim.stop_and_land()
            return {"ok": False, "error": f"Неизвестная команда симулятора: {norm_path}"}

        # 2. Cloud Relay Receiver Mode (enqueue for field laptop's UplinkRelayClient)
        if self.is_relay_receiving():
            return self._send_relay_command(norm_path, body, wait_s=2.5, allow_queued=True)

        # 3. Direct Onboard Agent (:8866)
        try:
            res = self.agent_post_json(norm_path, body)
            if norm_path in ("/mission/stop", "/land"):
                self._outbox_wake.set()
            return res
        except (http.client.HTTPException, URLError, TimeoutError, OSError) as exc:
            return {"ok": False, "error": f"Бортовой агент {self.host}:{self.agent_port} недоступен: {exc}"}

    def _send_relay_command(
        self,
        path: str,
        body: Dict[str, Any],
        wait_s: float = 2.5,
        allow_queued: bool = True,
    ) -> Dict[str, Any]:
        cmd_id = uuid.uuid4().hex[:10]
        cmd = {"id": cmd_id, "method": "POST", "path": path, "payload": body}
        deadline = time.monotonic() + max(0.5, float(wait_s))
        res_item: Optional[Dict[str, Any]] = None

        with self._relay_cmd_cond:
            self._relay_cmd_queue.append(cmd)
            while cmd_id not in self._relay_cmd_results:
                rem = deadline - time.monotonic()
                if rem <= 0:
                    break
                self._relay_cmd_cond.wait(timeout=rem)
            res_item = self._relay_cmd_results.pop(cmd_id, None)

        if res_item is not None:
            resp_obj = res_item.get("response")
            if isinstance(resp_obj, dict):
                out = dict(resp_obj)
                out.setdefault("ok", bool(res_item.get("ok", True)))
                if not out["ok"] and res_item.get("error") and "error" not in out:
                    out["error"] = res_item["error"]
                return out
            return {
                "ok": bool(res_item.get("ok", False)),
                "error": str(res_item.get("error") or ""),
                "response": resp_obj,
            }
        if allow_queued:
            return {"ok": True, "queued": True, "command_id": cmd_id}
        return {"ok": False, "error": "Таймаут ожидания ответа от полевого Mac-ретранслятора"}

    def _collect_local_host_state(self, include_scan: bool = False) -> Dict[str, Any]:
        cur = get_current_wifi_info()
        cur["local_ip"] = cur.get("local_ip") or cur.get("ip_en0")
        cur["agent_alive"] = self.is_agent_alive()
        cur["host_label"] = f"{platform.node()} ({platform.system()})"
        out: Dict[str, Any] = {"wifi_current": cur}
        if include_scan:
            out["wifi_networks"] = scan_wifi_networks()
        return out

    def _execute_local_host_command(self, path: str, body: Dict[str, Any]) -> Dict[str, Any]:
        if path == "/host/wifi/scan":
            return {"ok": True, "networks": scan_wifi_networks(), "source": "mac_relay"}
        if path == "/host/wifi/connect":
            ssid = str(body.get("ssid", "")).strip()
            pw = str(body.get("password", "") or "")
            res = connect_wifi_network(ssid, pw)
            if res.get("ok") and ssid and DRONE_SSID_RE.search(ssid):
                self._last_wifi_ssid = ssid
                if pw:
                    self._last_wifi_pass = pw
            return res
        if path == "/host/drone/connect":
            cur_wifi = get_current_wifi_info()
            cur_ssid = str(cur_wifi.get("ssid") or "").strip()
            if cur_ssid and DRONE_SSID_RE.search(cur_ssid):
                self._last_wifi_ssid = cur_ssid
            return self.bootstrap_agent(
                host=str(body.get("host", "10.42.0.1")),
                ssh_user=str(body.get("ssh_user", "pioneermini")),
                ssh_pass=str(body.get("ssh_pass", "geoscan123")),
            )
        if path == "/host/drone/quick_reconnect":
            return self.quick_reconnect_local(
                wifi_pass=str(body.get("wifi_pass", "") or self._last_wifi_pass or "geoscan123"),
                ssh_pass=str(body.get("ssh_pass", "") or self.ssh_pass or "geoscan123"),
                preferred_ssid=str(body.get("ssid", "") or ""),
            )
        return {"ok": False, "error": f"Unknown host command: {path}"}

    def get_effective_wifi_current(self) -> Dict[str, Any]:
        if self.is_relay_receiving():
            with self._relay_lock:
                rcur = dict(self._relay_wifi_current) if isinstance(self._relay_wifi_current, dict) else None
                has_drone = isinstance(self._relay_status, dict)
            if rcur is not None:
                dev = rcur.get("wifi_dev") or "en0"
                rcur["wifi_dev"] = f"Mac ({dev})" if "Mac" not in str(dev) else str(dev)
                rcur["agent_alive"] = bool(rcur.get("agent_alive") or has_drone)
                rcur["source"] = "mac_relay"
                return rcur
        info = get_current_wifi_info()
        info["agent_alive"] = self.is_agent_alive()
        info["source"] = "local"
        return info

    def get_effective_wifi_networks(self, force_refresh: bool = False) -> List[Dict[str, Any]]:
        if self.is_relay_receiving():
            with self._relay_lock:
                cached = list(self._relay_wifi_networks) if isinstance(self._relay_wifi_networks, list) else None
                age = time.time() - self._relay_wifi_scan_ts
            # Если уже есть свежий скан с Mac (< 8 сек), отдаём мгновенно; иначе запрашиваем живой скан на Mac
            if cached is not None and age < 8.0 and not force_refresh:
                return cached
            res = self._send_relay_command("/host/wifi/scan", {}, wait_s=14.0, allow_queued=False)
            if isinstance(res.get("networks"), list):
                nets = list(res["networks"])
                with self._relay_lock:
                    self._relay_wifi_networks = nets
                    self._relay_wifi_scan_ts = time.time()
                return nets
            if cached is not None:
                return cached
        return scan_wifi_networks()

    def connect_effective_wifi(self, ssid: str, password: str = "") -> Dict[str, Any]:
        if ssid and DRONE_SSID_RE.search(ssid):
            self._last_wifi_ssid = ssid.strip()
            if password:
                self._last_wifi_pass = password
        if self.is_relay_receiving():
            return self._send_relay_command(
                "/host/wifi/connect",
                {"ssid": ssid, "password": password},
                wait_s=26.0,
                allow_queued=False,
            )
        return connect_wifi_network(ssid, password)

    def quick_reconnect_local(
        self,
        wifi_pass: str = "geoscan123",
        ssh_pass: str = "geoscan123",
        preferred_ssid: str = "",
    ) -> Dict[str, Any]:
        """
        Однокликовое переподключение к дрону (например, после замены АКБ, когда Mac ушёл на роутер):
        1. Если 10.42.0.1 уже пингуется — сразу проверяет/запускает бортовой агент.
        2. Иначе сканирует Wi-Fi, выбирает сохранённый или ближайший БПЛА PMINI2-*/Pioneer,
           подключает Wi-Fi и запускает бортовой агент + обе камеры.
        """
        chosen_ssid = ""
        if not ping_host(self.host):
            nets = scan_wifi_networks()
            visible_set = {n["ssid"] for n in nets}
            drones = [n for n in nets if n.get("is_drone")]
            pref = (preferred_ssid or self._last_wifi_ssid or "").strip()
            mac_prefs = [s for s in _macos_preferred_drone_ssids() if s in visible_set]
            if pref and pref in visible_set:
                chosen_ssid = pref
            elif mac_prefs:
                # Выбираем именно тот дрон пользователя, к которому этот Mac подключался последним
                chosen_ssid = mac_prefs[0]
            elif drones:
                pmini = [n for n in drones if n["ssid"].upper().startswith("PMINI2")]
                chosen_ssid = pmini[0]["ssid"] if pmini else drones[0]["ssid"]
            elif pref:
                chosen_ssid = pref
            else:
                return {
                    "ok": False,
                    "error": "В эфире не найдено Wi-Fi сетей дрона PMINI2-* / Pioneer. Проверьте питание АКБ.",
                }

            wres = connect_wifi_network(chosen_ssid, wifi_pass or "geoscan123")
            if not wres.get("ok"):
                return {"ok": False, "ssid": chosen_ssid, "error": wres.get("error") or "Не удалось подключить Wi-Fi"}
            self._last_wifi_ssid = chosen_ssid
            if wifi_pass:
                self._last_wifi_pass = wifi_pass
        else:
            cur_w = get_current_wifi_info()
            chosen_ssid = str(cur_w.get("ssid") or self._last_wifi_ssid or "")

        bres = self.bootstrap_agent(host=self.host, ssh_user=self.ssh_user, ssh_pass=ssh_pass or "geoscan123")
        if chosen_ssid:
            bres["ssid"] = chosen_ssid
        return bres

    def quick_reconnect_effective(
        self,
        wifi_pass: str = "geoscan123",
        ssh_pass: str = "geoscan123",
        ssid: str = "",
    ) -> Dict[str, Any]:
        if self.is_relay_receiving():
            res = self._send_relay_command(
                "/host/drone/quick_reconnect",
                {"wifi_pass": wifi_pass, "ssh_pass": ssh_pass, "ssid": ssid},
                wait_s=70.0,
                allow_queued=False,
            )
            if res.get("ok"):
                self.sim_enabled = False
            return res
        return self.quick_reconnect_local(wifi_pass=wifi_pass, ssh_pass=ssh_pass, preferred_ssid=ssid)

    def connect_effective_drone(
        self,
        host: str = "10.42.0.1",
        ssh_user: str = "pioneermini",
        ssh_pass: str = "geoscan123",
    ) -> Dict[str, Any]:
        if self.is_relay_receiving():
            res = self._send_relay_command(
                "/host/drone/connect",
                {"host": host, "ssh_user": ssh_user, "ssh_pass": ssh_pass},
                wait_s=60.0,
                allow_queued=False,
            )
            if res.get("ok"):
                self.sim_enabled = False
            return res
        return self.bootstrap_agent(host=host, ssh_user=ssh_user, ssh_pass=ssh_pass)

    # ------------------------------------------------------------------ SSH Auto-Deploy & Outbox Sync
    def bootstrap_agent(
        self,
        host: str = "10.42.0.1",
        ssh_user: str = "pioneermini",
        ssh_pass: str = "geoscan123",
    ) -> Dict[str, Any]:
        """Подключается к физическому дрону: проверяет v3-dualcam-softland, при необходимости заливает и запускает агент."""
        with self._lock:
            self.host = host.strip() or "10.42.0.1"
            self.ssh_user = ssh_user.strip() or "pioneermini"
            self.ssh_pass = ssh_pass or "geoscan123"

            if not ping_host(self.host):
                return {"ok": False, "error": f"Дрон {self.host} не отвечает на ping. Проверьте Wi-Fi подключение."}

            if self.is_agent_alive():
                cur_st = self._direct_status if isinstance(self._direct_status, dict) else self.agent_get_json("/status")
                if self._is_airborne_status(cur_st):
                    self.sim_enabled = False
                    self._direct_status = cur_st
                    self._direct_last_ts = time.time()
                    self.ensure_vision_running()
                    return {
                        "ok": True,
                        "already_running": True,
                        "airborne_protected": True,
                        "host": self.host,
                        "status": cur_st,
                    }
                if (
                    cur_st.get("agent_version") == AGENT_REQUIRED_VERSION
                    and cur_st.get("servo_int_fix") is True
                    and cur_st.get("arbitrary_start_fix") is True
                    and cur_st.get("nose_first_fix") is True
                    and cur_st.get("no_mpph264_conflict") is True
                    and cur_st.get("onboard_vision_explore") is True
                    and cur_st.get("opt_yaw_control_fix") is True
                    and cur_st.get("opt_shm_drain_fix") is True
                    and cur_st.get("vision_360_nose_first") is True
                    and cur_st.get("main_shm_ready", True) is not False
                    and cur_st.get("opt_shm_ready", True) is not False
                ):
                    self.sim_enabled = False
                    self._direct_status = cur_st
                    self._direct_last_ts = time.time()
                    self.ensure_vision_running()
                    self._outbox_wake.set()
                    return {"ok": True, "already_running": True, "host": self.host, "status": cur_st}

            agent_src = ROOT / "pioneer_kit" / "drone_agent.py"
            if not agent_src.is_file():
                return {"ok": False, "error": f"Не найден {agent_src}"}

            ssh_opts = (
                "-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null "
                "-o PreferredAuthentications=password -o PubkeyAuthentication=no -o LogLevel=ERROR"
            )
            env = dict(os.environ)
            env["DRONE_PASS"] = self.ssh_pass
            env["AGENT_SRC"] = str(agent_src)
            env["SSH_TARGET"] = f"{self.ssh_user}@{self.host}"

            # 1. SCP upload прямо в ~/drone_agent.py
            scp_expect = f"""
set timeout 40
spawn scp {ssh_opts} $env(AGENT_SRC) $env(SSH_TARGET):~/drone_agent.py
expect {{
  -re "(?i)password:" {{ send -- "$env(DRONE_PASS)\\r"; exp_continue }}
  eof
}}
catch wait result
exit [lindex $result 3]
"""
            proc_scp = subprocess.run(
                ["/usr/bin/expect", "-"],
                input=scp_expect,
                env=env,
                text=True,
                capture_output=True,
                timeout=45,
            )
            if proc_scp.returncode != 0:
                return {"ok": False, "error": f"Ошибка SCP на дрон: {(proc_scp.stdout + proc_scp.stderr)[-300:]}"}

            # 2. Останавливаем предыдущий локальный SSH-процесс, если был
            if self._agent_proc is not None and self._agent_proc.poll() is None:
                self._agent_proc.terminate()
                try:
                    self._agent_proc.wait(timeout=2.0)
                except Exception:
                    self._agent_proc.kill()
                self._agent_proc = None
            self._agent_tail.clear()

            # 3. Держим постоянную SSH-сессию (защита от RemoveIPC очистки /dev/shm на PioneerOS Ubuntu)
            # ВАЖНО: не перезапускаем media-server вслепую — восстанавливаем V4L2/ISP RK3576 ТОЛЬКО если пропали SHM-сокеты или упали сервисы!
            q_pass = shlex.quote(self.ssh_pass)
            remote_cmd = (
                "if [ -f /tmp/drone_agent.pid ]; then "
                "_oldpid=$(cat /tmp/drone_agent.pid 2>/dev/null || true); "
                "if [ -n \"$_oldpid\" ] && kill -0 \"$_oldpid\" 2>/dev/null; then "
                "kill \"$_oldpid\" 2>/dev/null || true; sleep 0.4; "
                "kill -0 \"$_oldpid\" 2>/dev/null && kill -9 \"$_oldpid\" 2>/dev/null || true; "
                "fi; fi; "
                f"fuser -k {self.agent_port}/tcp 2>/dev/null || true; sleep 0.5; "
                f"printf '%s\\n' {q_pass} | sudo -S -p '' systemctl stop servo-rc-trigger.service 2>/dev/null || true; "
                "_mpid=$(systemctl show -p MainPID --value motion-opt.service 2>/dev/null || echo 0); "
                "if [ -S /tmp/optcamera ] && [ -S /tmp/maincamera ] "
                "&& systemctl is-active --quiet media-server.service "
                "&& systemctl is-active --quiet motion-opt.service "
                "&& [ -n \"$_mpid\" ] && [ \"$_mpid\" != \"0\" ] && [ -d \"/proc/$_mpid\" ] "
                "&& [ ! /tmp/optcamera -nt \"/proc/$_mpid\" ]; then "
                "echo \"[bootstrap] SHM cameras & motion-opt healthy\"; "
                "else "
                "echo \"[bootstrap] Recovering RK3576 media-server & motion-opt...\"; "
                f"printf '%s\\n' {q_pass} | sudo -S -p '' systemctl stop motion-opt.service media-server.service 2>/dev/null || true; "
                f"printf '%s\\n' {q_pass} | sudo -S -p '' fuser -k /dev/video47 /dev/video44 2>/dev/null || true; "
                f"printf '%s\\n' {q_pass} | sudo -S -p '' rm -f /tmp/optcamera /tmp/maincamera 2>/dev/null || rm -f /tmp/optcamera /tmp/maincamera; sleep 1.0; "
                f"printf '%s\\n' {q_pass} | sudo -S -p '' systemctl start media-server.service; "
                "for _i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do [ -S /tmp/optcamera ] && [ -S /tmp/maincamera ] && break; sleep 0.5; done; sleep 0.4; "
                f"printf '%s\\n' {q_pass} | sudo -S -p '' systemctl restart motion-opt.service && sleep 1.4; "
                "fi; "
                f"python3 -u ~/drone_agent.py --port {self.agent_port}"
            )
            env["REMOTE_CMD"] = remote_cmd
            ssh_expect = f"""
set timeout -1
spawn ssh {ssh_opts} -o ServerAliveInterval=15 $env(SSH_TARGET) $env(REMOTE_CMD)
expect {{
  -re "(?i)password:" {{ send -- "$env(DRONE_PASS)\\r"; exp_continue }}
  eof
}}
"""
            self._agent_proc = subprocess.Popen(
                ["/usr/bin/expect", "-c", ssh_expect],
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )

            def _drain_ssh(proc: subprocess.Popen) -> None:
                if proc.stdout is None:
                    return
                for line in proc.stdout:
                    self._agent_tail.append(line.rstrip())

            drain_t = threading.Thread(target=_drain_ssh, args=(self._agent_proc,), daemon=True)
            drain_t.start()

            for _ in range(52):
                if self.is_agent_alive():
                    cur_st = self._direct_status if isinstance(self._direct_status, dict) else self.agent_get_json("/status")
                    if cur_st.get("agent_version") == AGENT_REQUIRED_VERSION:
                        # Pioneer Mini 2 fresh-boot quirk: shmsink sockets exist but sometimes deliver 0 FPS
                        # until media-server.service is restarted once. Wait briefly and auto-recover if needed!
                        fps_t0 = time.monotonic()
                        while time.monotonic() - fps_t0 < 4.5:
                            if float(cur_st.get("camera_fps") or 0) > 0.5 and float(cur_st.get("opt_camera_fps") or 0) > 0.5:
                                break
                            time.sleep(0.6)
                            try:
                                cur_st = self.agent_get_json("/status")
                            except Exception:
                                break
                        if float(cur_st.get("camera_fps") or 0) <= 0.1 or float(cur_st.get("opt_camera_fps") or 0) <= 0.1:
                            rec_cmd = f"printf '%s\\n' {q_pass} | sudo -S -p '' systemctl restart media-server.service 2>/dev/null || true"
                            rec_env = dict(env)
                            rec_env["REC_CMD"] = rec_cmd
                            rec_exp = f"""
set timeout 18
spawn ssh {ssh_opts} $env(SSH_TARGET) $env(REC_CMD)
expect {{
  -re "(?i)password:" {{ send -- "$env(DRONE_PASS)\\r"; exp_continue }}
  eof
}}
"""
                            try:
                                subprocess.run(["/usr/bin/expect", "-c", rec_exp], env=rec_env, capture_output=True, timeout=20)
                            except Exception:
                                pass
                            for _ in range(10):
                                time.sleep(0.6)
                                try:
                                    cur_st = self.agent_get_json("/status")
                                    if float(cur_st.get("camera_fps") or 0) > 0.5 and float(cur_st.get("opt_camera_fps") or 0) > 0.5:
                                        break
                                except Exception:
                                    pass
                        self.sim_enabled = False
                        self._direct_status = cur_st
                        self._direct_last_ts = time.time()
                        self.ensure_vision_running()
                        self._outbox_wake.set()
                        return {"ok": True, "started": True, "host": self.host, "status": cur_st}
                if self._agent_proc.poll() is not None:
                    drain_t.join(timeout=0.5)
                    out = "\n".join(self._agent_tail)
                    return {"ok": False, "error": f"Бортовой агент завершился: {out[-350:]}"}
                time.sleep(0.5)

            tail = "\n".join(self._agent_tail)
            return {"ok": False, "error": f"Таймаут старта drone_agent.py (:{self.agent_port}). Лог: {tail[-250:]}"}

    def sync_outbox_once(self, only_run_id: Optional[str] = None) -> int:
        """
        Скачивает все файлы завершённых вылетов с борта (:8866/runs) в pioneer_kit/received/<run_id>/,
        включая 3D-модели (.obj/.mtl/.ply), crops/*.jpg и проверку целостности по manifest_sha256.json.
        Устойчив к обрывам Wi-Fi: битые или недокачанные файлы автоматически докачиваются при следующем проходе.
        """
        if self.sim_enabled or self.is_relay_receiving():
            return 0
        try:
            data = self.agent_get_json("/runs", timeout=2.5)
        except Exception:
            return 0

        runs = data.get("runs") if isinstance(data, dict) else None
        if not isinstance(runs, list):
            return 0

        import hashlib as _hashlib

        allowed_ext = (".jpg", ".json", ".csv", ".obj", ".mtl", ".ply")
        downloaded = 0
        for entry in runs:
            if not isinstance(entry, dict):
                continue
            run_id = str(entry.get("run") or "").strip()
            if not run_id or "/" in run_id or "\\" in run_id or run_id.startswith("."):
                continue
            if only_run_id and run_id != only_run_id:
                continue
            files = entry.get("files")
            if not isinstance(files, list) or not files:
                continue

            run_dir = (self.received_dir / run_id).resolve()
            if run_dir.parent != self.received_dir:
                continue
            run_dir.mkdir(parents=True, exist_ok=True)

            # Сначала качаем manifest_sha256.json (если есть), чтобы верифицировать целостность каждого файла
            expected_sha: Dict[str, str] = {}
            if "manifest_sha256.json" in files:
                m_dest = run_dir / "manifest_sha256.json"
                try:
                    st_m, blob_m = self._drone_http_request("GET", f"/runs/{run_id}/manifest_sha256.json", timeout=4.0)
                    if st_m == 200 and blob_m:
                        parsed_m = json.loads(blob_m.decode("utf-8"))
                        if isinstance(parsed_m, dict) and isinstance(parsed_m.get("files"), dict):
                            expected_sha = {str(k): str(v) for k, v in parsed_m["files"].items()}
                            m_dest.write_bytes(blob_m)
                except Exception:
                    if m_dest.is_file():
                        try:
                            parsed_m = json.loads(m_dest.read_text(encoding="utf-8"))
                            expected_sha = {str(k): str(v) for k, v in (parsed_m.get("files") or {}).items()}
                        except Exception:
                            pass

            for fname_raw in files:
                fname = str(fname_raw or "").strip().lstrip("/")
                if not fname or fname == "manifest_sha256.json" or "\\" in fname or ".." in fname:
                    continue
                parts = fname.split("/")
                if len(parts) > 2 or any(not p or p.startswith(".") for p in parts):
                    continue
                if not fname.lower().endswith(allowed_ext):
                    continue

                dest = (run_dir / fname).resolve()
                if run_dir not in dest.parents:
                    continue

                # Если файл уже есть и его SHA-256 совпадает с манифестом (или манифеста нет) — пропускаем
                if dest.is_file() and dest.stat().st_size > 0:
                    exp = expected_sha.get(fname)
                    if not exp:
                        continue
                    cur_sha = _hashlib.sha256(dest.read_bytes()).hexdigest()
                    if cur_sha == exp:
                        continue

                dest.parent.mkdir(parents=True, exist_ok=True)
                for _attempt in range(2):
                    try:
                        status, blob = self._drone_http_request("GET", f"/runs/{run_id}/{fname}", timeout=5.0)
                        if status == 200 and blob:
                            exp = expected_sha.get(fname)
                            if exp and _hashlib.sha256(blob).hexdigest() != exp:
                                continue  # Повреждение при передаче -> повтор
                            tmp = dest.with_suffix(dest.suffix + ".tmp")
                            tmp.write_bytes(blob)
                            tmp.replace(dest)
                            downloaded += 1
                            break
                    except Exception:
                        continue
        return downloaded

    def _auto_bootstrap_loop(self) -> None:
        """
        Фоновый авто-подхват физического БПЛА: как только Mac/ПК подключился к Wi-Fi дрона (10.42.0.1 пингуется),
        автоматически загружает и запускает актуальный бортовой агент v3-dualcam-softland без лишних кликов.
        Защищён от шторма перезапусков media-server (fail_streak >= 3, кулдаун 40 с, запрет в воздухе).
        """
        fail_streak = 0
        while not self._closed:
            time.sleep(3.0)
            # В режиме 3D-симулятора или облачного релея НИКОГДА не перехватываем управление на физический борт!
            if self._closed or self.sim_enabled or self.is_relay_receiving() or self._auto_bootstrapping:
                continue
            try:
                if not ping_host(self.host):
                    fail_streak = 0
                    continue

                if self.is_agent_alive(timeout=2.0):
                    st = self._direct_status or {}
                    if (
                        st.get("agent_version") == AGENT_REQUIRED_VERSION
                        and st.get("servo_int_fix") is True
                        and st.get("arbitrary_start_fix") is True
                        and st.get("nose_first_fix") is True
                        and st.get("no_mpph264_conflict") is True
                    ):
                        fail_streak = 0
                        if self.sim_enabled:
                            self.sim_enabled = False
                        self.ensure_vision_running()
                        continue

                    if self._is_airborne_status(st):
                        fail_streak = 0
                        continue
                    if (time.monotonic() - self._last_auto_bootstrap_ts) < 40.0:
                        continue
                else:
                    if self._is_airborne_status(self._direct_status):
                        continue
                    fail_streak += 1
                    never_responded = self._direct_last_ts <= 0.0 and self._direct_status is None
                    if not (never_responded or fail_streak >= 3):
                        continue
                    if (time.monotonic() - self._last_auto_bootstrap_ts) < 40.0:
                        continue

                self._auto_bootstrapping = True
                self._last_auto_bootstrap_ts = time.monotonic()
                print(
                    f"[DroneBridge] Обнаружен борт {self.host} в Wi-Fi (streak={fail_streak}) — автозапуск агента и 2 камер...",
                    flush=True,
                )
                res = self.bootstrap_agent(host=self.host, ssh_user=self.ssh_user, ssh_pass=self.ssh_pass)
                if res.get("ok"):
                    fail_streak = 0
                print(f"[DroneBridge] Автозапуск {self.host}: ok={res.get('ok')} {res.get('error', '')}", flush=True)
            except Exception:
                pass
            finally:
                self._auto_bootstrapping = False

    def _outbox_sync_loop(self) -> None:
        while not self._closed:
            self._outbox_wake.wait(timeout=5.0)
            self._outbox_wake.clear()
            if self._closed:
                break
            if self.sim_enabled or self.is_relay_receiving():
                continue
            if (time.time() - self._direct_last_ts) > 12.0:
                continue
            if self._direct_status and self._direct_status.get("mission_active"):
                continue
            try:
                self.sync_outbox_once()
            except Exception:
                pass

    # ------------------------------------------------------------------ Decoupled Dual-Cam Capture & Async YOLO26
    def configure_yolo(
        self,
        enabled: Optional[bool] = None,
        weights: Optional[str] = None,
        device: Optional[str] = None,
        conf: Optional[float] = None,
        trash_only: Optional[bool] = None,
        target: Optional[str] = None,
        camera_target: Optional[str] = None,
        auto_pin: Optional[bool] = None,
    ) -> Dict[str, Any]:
        if enabled is not None:
            self.yolo_enabled = bool(enabled)
            if not self.yolo_enabled:
                with self._frame_lock:
                    self._detections_main = []
                    self._detections_opt = []
                    self._yolo_ms = 0.0
        if weights is not None and str(weights).strip():
            self.yolo_weights = str(weights).strip()
        if device is not None and str(device).strip():
            self.yolo_device = str(device).strip()
        if conf is not None:
            self.yolo_conf = max(0.05, min(0.95, float(conf)))
        if trash_only is not None:
            self.trash_only = bool(trash_only)
        chosen_target = camera_target if camera_target is not None else target
        if chosen_target is not None and str(chosen_target).strip().lower() in ("main", "opt", "both"):
            self.yolo_target = str(chosen_target).strip().lower()
        if auto_pin is not None:
            self.auto_pin = bool(auto_pin)
        return self.vision_state()

    def vision_state(self) -> Dict[str, Any]:
        with self._frame_lock:
            dets_main = list(self._detections_main) if self.yolo_target in ("main", "both") else []
            dets_opt = list(self._detections_opt) if self.yolo_target in ("opt", "both") else []
            main_conn = self._main_connected
            opt_conn = self._opt_connected
            stream_conn = self._stream_connected
            stream_err = self._stream_error
            main_fps = self._main_fps
            opt_fps = self._opt_fps
            vis_fps = self._vision_fps
            yolo_ms = self._yolo_ms
            fwd_guard = dict(self._forward_guard)

        with self._map_lock:
            pinned = list(self.live_map_items)
            has_live_mosaic = self._live_mosaic_jpeg is not None
            live_mosaic_frames = self._live_mosaic_frames

        combined = dets_main + dets_opt
        return {
            "stream_connected": stream_conn,
            "main_connected": main_conn,
            "opt_connected": opt_conn,
            "opt_stream_connected": opt_conn,
            "stream_error": stream_err,
            "forward_guard": fwd_guard,
            "yolo_enabled": self.yolo_enabled,
            "target": self.yolo_target,
            "camera_target": self.yolo_target,
            "yolo_weights": self.yolo_weights,
            "yolo_device": self.yolo_device,
            "yolo_conf": self.yolo_conf,
            "trash_only": self.trash_only,
            "auto_pin": self.auto_pin,
            "vision_fps": vis_fps,
            "main_fps": main_fps,
            "opt_fps": opt_fps,
            "yolo_ms": yolo_ms,
            "detections": combined,
            "detections_main": dets_main,
            "detections_opt": dets_opt,
            "available_models": self.available_models(),
            "available_devices": self.available_devices(),
            "live_map_items": pinned,
            "has_live_mosaic": has_live_mosaic,
            "live_mosaic_frames": live_mosaic_frames,
            "replay_source": self.replay_source,
        }

    def _resolve_model_source(self, weights: str, device: str) -> Tuple[str, bool]:
        wpath = ROOT / weights
        if wpath.is_dir() and "openvino" in wpath.name:
            return str(wpath), True
        if device in ("openvino:cpu", "intel:npu") and weights.endswith(".pt"):
            stem = Path(weights).stem
            for cand in (f"{stem}_int8_openvino_model", f"{stem}_openvino_model"):
                cpath = ROOT / cand
                if cpath.is_dir():
                    return str(cpath), True
        source = str(wpath) if wpath.exists() else weights
        return source, ("openvino" in Path(source).name and Path(source).is_dir())

    def _get_model(self) -> Tuple[Any, bool]:
        with self._model_lock:
            key = (self.yolo_weights, self.yolo_device)
            if self._model is not None and self._model_key == key:
                return self._model, self._model_is_openvino

            if platform.system() == "Linux":
                try:
                    import torch

                    if not torch.cuda.is_available():
                        threads = int(os.environ.get("TORCH_NUM_THREADS") or max(2, os.cpu_count() or 4))
                        torch.set_num_threads(max(1, threads))
                except Exception:
                    pass

            from ultralytics import YOLO

            source, is_ov = self._resolve_model_source(self.yolo_weights, self.yolo_device)
            self._model = YOLO(source, task="detect")
            self._model_key = key
            self._model_is_openvino = is_ov
            return self._model, self._model_is_openvino

    def ensure_vision_running(self) -> None:
        if self._closed:
            return
        self._vision_running = True
        if self._capture_thread is None or not self._capture_thread.is_alive():
            self._capture_thread = threading.Thread(target=self._capture_loop, name="bridge-capture", daemon=True)
            self._capture_thread.start()
        if self._yolo_thread is None or not self._yolo_thread.is_alive():
            self._yolo_thread = threading.Thread(target=self._yolo_loop, name="bridge-yolo", daemon=True)
            self._yolo_thread.start()

    def _grab_http_bgr(self, path: str, timeout: float = 1.2) -> Tuple[Any, int]:
        import cv2
        import numpy as np

        try:
            status, raw = self._drone_http_request("GET", path, timeout=timeout)
            if status >= 400 or not raw:
                return None, status
            buf = np.frombuffer(raw, dtype=np.uint8)
            img = cv2.imdecode(buf, cv2.IMREAD_UNCHANGED)
            return _ensure_bgr(img), status
        except Exception:
            return None, 0

    @staticmethod
    def _draw_detections_and_hud(
        frame_bgr: Any,
        detections: Sequence[Dict[str, Any]],
        hud_text: str,
        box_color: Tuple[int, int, int],
        tag_bg: Tuple[int, int, int],
        draw_nadir_reticle: bool = False,
        forward_guard: Optional[Dict[str, Any]] = None,
    ) -> Any:
        import cv2

        canvas = frame_bgr.copy()
        h, w = canvas.shape[:2]

        if forward_guard is not None:
            cx, cy = w // 2, h // 2
            st_kind = str(forward_guard.get("status") or "clear")
            net_d = forward_guard.get("net_ahead_m")
            if st_kind == "brake":
                g_col = (70, 75, 245)  # Crimson BGR
                g_txt = f"STOP / NET AHEAD {net_d:.2f}m" if isinstance(net_d, (int, float)) else "OBSTACLE AHEAD!"
            elif st_kind == "turn_zone":
                g_col = (35, 185, 250)  # Amber BGR
                g_txt = f"NET TURN ZONE {net_d:.2f}m -> ROTATE" if isinstance(net_d, (int, float)) else "TURN ZONE"
            else:
                g_col = (225, 205, 40)  # Cyan BGR
                g_txt = f"COURSE CLEAR | NET {net_d:.2f}m" if isinstance(net_d, (int, float)) else "COURSE CLEAR (+10 FWD)"
            # Коридор безопасности курса по центру кадра MAIN
            bw, bh = int(w * 0.22), int(h * 0.20)
            cv2.rectangle(canvas, (cx - bw, cy - bh), (cx + bw, cy + bh), g_col, 1, cv2.LINE_AA)
            cv2.line(canvas, (cx - 18, cy), (cx + 18, cy), g_col, 1, cv2.LINE_AA)
            cv2.line(canvas, (cx, cy - 18), (cx, cy + 18), g_col, 1, cv2.LINE_AA)
            cv2.putText(
                canvas,
                g_txt,
                (max(12, cx - bw), min(h - 14, cy + bh + 20)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.52,
                g_col,
                2,
                cv2.LINE_AA,
            )

        if draw_nadir_reticle:
            cx, cy = w // 2, h // 2
            ret_col = (130, 210, 45)
            cv2.circle(canvas, (cx, cy), 32, ret_col, 1, cv2.LINE_AA)
            cv2.circle(canvas, (cx, cy), 2, ret_col, -1, cv2.LINE_AA)
            cv2.line(canvas, (cx - 48, cy), (cx - 18, cy), ret_col, 1, cv2.LINE_AA)
            cv2.line(canvas, (cx + 18, cy), (cx + 48, cy), ret_col, 1, cv2.LINE_AA)
            cv2.line(canvas, (cx, cy - 48), (cx, cy - 18), ret_col, 1, cv2.LINE_AA)
            cv2.line(canvas, (cx, cy + 18), (cx, cy + 48), ret_col, 1, cv2.LINE_AA)
            cv2.putText(
                canvas,
                "-90 NADIR",
                (cx + 36, cy - 10),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.44,
                ret_col,
                1,
                cv2.LINE_AA,
            )

        fract_colors = {
            "plastic": ((225, 150, 18), (115, 68, 8)),
            "metal":   ((32, 140, 238), (16, 68, 128)),
            "paper":   ((105, 185, 32), (42, 88, 14)),
            "other":   ((168, 84, 224), (82, 36, 114)),
        }
        for det in detections:
            x1, y1, x2, y2 = [int(v) for v in det["bbox"]]
            cls_name = str(det.get("class", "waste"))
            conf = float(det.get("conf", 0.0))
            b_col, t_col = fract_colors.get(cls_name.lower(), (box_color, tag_bg))
            cv2.rectangle(canvas, (x1, y1), (x2, y2), b_col, 2)
            lbl = f"{cls_name} {conf * 100:.0f}%"
            tw = len(lbl) * 10 + 10
            cv2.rectangle(canvas, (x1, max(0, y1 - 22)), (min(w - 1, x1 + tw), y1), t_col, -1)
            cv2.putText(
                canvas,
                lbl,
                (x1 + 5, max(16, y1 - 6)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.54,
                (255, 255, 255),
                1,
                cv2.LINE_AA,
            )

        cv2.rectangle(canvas, (0, 0), (w, 30), (24, 16, 10), -1)
        cv2.putText(
            canvas,
            hud_text,
            (10, 20),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.53,
            (232, 240, 255),
            1,
            cv2.LINE_AA,
        )
        return canvas

    def _filter_sim_dets(self, dets: Sequence[Dict[str, Any]], cam_name: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for d in dets:
            cls_name = str(d.get("class", "waste"))
            conf = round(float(d.get("conf", 0.88)), 3)
            if conf < self.yolo_conf:
                continue
            if self.trash_only and cls_name not in COCO_TRASH:
                continue
            out.append({
                "class": cls_name,
                "conf": conf,
                "bbox": [int(v) for v in d["bbox"]],
                "camera": cam_name,
            })
        return out

    def _capture_loop(self) -> None:
        """
        Неблокирующий поток захвата и рендера MJPEG (~18 FPS) для двух камер (MAIN + OPT).
        Никогда не ждёт завершения YOLO-инференса — накладывает последние закэшированные боксы.
        Захватывает MAIN и OPT параллельно через HTTP (:8866) без зависаний RTSP :8554/MAIN.
        """
        import cv2

        main_frames = 0
        opt_frames = 0
        t_fps = time.monotonic()
        target_dt = 0.054  # ~18.5 FPS
        cached_ping_ok = False
        cached_ping_ts = -10.0

        def _grab_main_live() -> Any:
            img, code = self._grab_http_bgr("/snapshot/main.jpg", timeout=1.1)
            if img is None and code in (404, 405, 501):
                img, _ = self._grab_http_bgr("/snapshot.jpg", timeout=1.1)
            return img

        def _grab_opt_live() -> Any:
            img, _ = self._grab_http_bgr("/snapshot/opt.jpg", timeout=0.9)
            return img

        cam_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="bridge-cam")
        try:
            while self._vision_running and not self._closed:
                t0 = time.monotonic()
                main_bgr = None
                opt_bgr = None
                sim_main_dets: List[Dict[str, Any]] = []
                sim_opt_dets: List[Dict[str, Any]] = []
                mode_label = "DIRECT"

                try:
                    if self.replay_source != "none":
                        main_bgr, opt_bgr, mode_label = self._read_replay_frames()
                        if main_bgr is None and opt_bgr is None:
                            mode_label = "SIM 3D"
                            main_bgr, sim_main_dets = self.sim.render_main_frame()
                            opt_bgr, sim_opt_dets = self.sim.render_opt_frame()
                    elif self.sim_enabled:
                        mode_label = "SIM 3D"
                        main_bgr, sim_main_dets = self.sim.render_main_frame()
                        opt_bgr, sim_opt_dets = self.sim.render_opt_frame()

                    elif self.is_relay_receiving():
                        mode_label = "CLOUD RELAY"
                        now_wall = time.time()
                        with self._relay_lock:
                            if self._relay_main_bgr is not None:
                                if (now_wall - self._relay_main_ts) < RELAY_ACTIVE_TTL_S:
                                    main_bgr = self._relay_main_bgr.copy()
                                else:
                                    self._relay_main_bgr = None
                                    self._relay_main_ts = 0.0
                            if self._relay_opt_bgr is not None:
                                if (now_wall - self._relay_opt_ts) < RELAY_ACTIVE_TTL_S:
                                    opt_bgr = self._relay_opt_bgr.copy()
                                else:
                                    self._relay_opt_bgr = None
                                    self._relay_opt_ts = 0.0

                    else:
                        mode_label = "LIVE"
                        if (time.time() - self._direct_last_ts) > 6.0:
                            now_mono = time.monotonic()
                            if (now_mono - cached_ping_ts) >= 2.0:
                                cached_ping_ok = ping_host(self.host)
                                cached_ping_ts = time.monotonic()
                            if not cached_ping_ok:
                                with self._frame_lock:
                                    self._main_connected = False
                                    self._opt_connected = False
                                    self._stream_connected = False
                                    self._main_fps = 0.0
                                    self._opt_fps = 0.0
                                    self._vision_fps = 0.0
                                main_frames = 0
                                opt_frames = 0
                                t_fps = time.monotonic()
                                time.sleep(0.3)
                                continue

                        # Параллельный HTTP-захват двух камер с бортового агента (:8866)
                        fut_main = cam_pool.submit(_grab_main_live)
                        fut_opt = cam_pool.submit(_grab_opt_live)
                        main_bgr = fut_main.result()
                        opt_bgr = fut_opt.result()

                except Exception as exc:
                    self._stream_error = str(exc)

                if main_bgr is None and opt_bgr is None:
                    with self._frame_lock:
                        self._main_connected = False
                        self._opt_connected = False
                        self._stream_connected = False
                        self._main_fps = 0.0
                        self._opt_fps = 0.0
                        self._vision_fps = 0.0
                    main_frames = 0
                    opt_frames = 0
                    t_fps = time.monotonic()
                    time.sleep(0.22)
                    continue

                self._stream_error = ""

                with self._frame_lock:
                    self._sim_main_dets = sim_main_dets
                    self._sim_opt_dets = sim_opt_dets
                    if self.sim_enabled and self.yolo_enabled and not self._yolo_ready:
                        self._detections_main = self._filter_sim_dets(sim_main_dets, "main")
                        self._detections_opt = self._filter_sim_dets(sim_opt_dets, "opt")

                    draw_main_dets = (
                        list(self._detections_main)
                        if (self.yolo_enabled and self.yolo_target in ("main", "both"))
                        else []
                    )
                    draw_opt_dets = (
                        list(self._detections_opt)
                        if (self.yolo_enabled and self.yolo_target in ("opt", "both"))
                        else []
                    )
                    cur_yolo_ms = self._yolo_ms

                model_badge = f"{self.yolo_weights} ({self.yolo_device})" if self.yolo_enabled else "YOLO OFF"
                enc_main: Optional[bytes] = None
                enc_opt: Optional[bytes] = None

                # Визуальный анализ передней камеры MAIN (+10°): реальная детекция сетки, стыка пола и препятствий YOLO
                st_now = self._fast_cached_drone_status() or {}
                cur_gimbal = float(st_now.get("gimbal_deg") if st_now.get("gimbal_deg") is not None else 10.0)
                cur_alt = float(st_now.get("dist_m") or (st_now.get("nose_position") or [0, 0, 1.4])[2] or 1.4)
                net_ahead_m = st_now.get("net_ahead_m")
                main_is_forward = cur_gimbal >= -20.0

                if main_bgr is not None and main_is_forward:
                    scan_res = self._net_scanner.analyze(
                        main_bgr,
                        altitude_m=max(0.25, cur_alt),
                        gimbal_deg=cur_gimbal,
                        yolo_dets=draw_main_dets,
                        is_simulator=bool(self.sim_enabled),
                        telemetry_net_hint_m=net_ahead_m,
                    )
                    vis_dist = scan_res.get("visual_wall_dist_m")
                    eff_net = vis_dist if isinstance(vis_dist, (int, float)) else (
                        round(float(net_ahead_m), 2) if isinstance(net_ahead_m, (int, float)) else None
                    )
                    fwd_guard_obj = {
                        "net_ahead_m": eff_net,
                        "visual_wall_dist_m": vis_dist,
                        "mesh_pitch_px": scan_res.get("mesh_pitch_px"),
                        "net_detected": bool(scan_res.get("net_detected")),
                        "net_confidence": scan_res.get("net_confidence", 0.0),
                        "border_y_px": scan_res.get("border_y_px"),
                        "wall_angle_deg": scan_res.get("wall_angle_deg", 0.0),
                        "sector_clearance": scan_res.get("sector_clearance"),
                        "recommended_action": scan_res.get("recommended_action", "ADVANCE"),
                        "status": scan_res.get("status", "clear"),
                        "obstacle_ahead": bool(scan_res.get("obstacle_ahead")),
                        "wall_reached": bool(scan_res.get("wall_reached")),
                        "gimbal_deg": round(cur_gimbal, 1),
                        "main_role": "navigation_forward",
                        "obstacles": scan_res.get("obstacles", [])[:5],
                    }
                else:
                    fwd_guard_obj = {
                        "net_ahead_m": round(float(net_ahead_m), 2) if isinstance(net_ahead_m, (int, float)) else None,
                        "visual_wall_dist_m": None,
                        "net_detected": False,
                        "status": "clear",
                        "obstacle_ahead": False,
                        "wall_reached": False,
                        "gimbal_deg": round(cur_gimbal, 1),
                        "main_role": "oblique_scan",
                        "obstacles": [],
                    }
                with self._frame_lock:
                    self._forward_guard = fwd_guard_obj

                if main_bgr is not None:
                    role_lbl = "NAV +10 COURSE" if main_is_forward else f"GIMBAL {cur_gimbal:.0f}"
                    hud_main = (
                        f"MAIN {role_lbl} [{mode_label}] | {model_badge} | "
                        f"{self._main_fps:.1f} FPS | obs: {len(draw_main_dets)}"
                    )
                    ann_main = self._draw_detections_and_hud(
                        main_bgr,
                        draw_main_dets,
                        hud_main,
                        box_color=(238, 211, 34),
                        tag_bg=(96, 52, 18),
                        draw_nadir_reticle=False,
                        forward_guard=fwd_guard_obj if main_is_forward else None,
                    )
                    ok_m, jpg_m = cv2.imencode(".jpg", ann_main, [cv2.IMWRITE_JPEG_QUALITY, 80])
                    if ok_m:
                        enc_main = jpg_m.tobytes()
                        main_frames += 1

                if opt_bgr is not None:
                    opt_bgr = _ensure_bgr(opt_bgr)
                    if (
                        st_now.get("fly_state") == "IN_SKY"
                        and cur_alt >= 0.55
                        and (time.monotonic() - self._last_mosaic_ts) >= 0.65
                    ):
                        self._last_mosaic_ts = time.monotonic()
                        try:
                            self._update_live_mosaic(opt_bgr, st_now, is_sim=bool(self.sim_enabled))
                        except Exception:
                            pass
                    hud_opt = (
                        f"OPT -90 TRASH SCANNER [{mode_label}] | {model_badge} | "
                        f"{self._opt_fps:.1f} FPS | {cur_yolo_ms:.0f}ms | trash: {len(draw_opt_dets)}"
                    )
                    ann_opt = self._draw_detections_and_hud(
                        opt_bgr,
                        draw_opt_dets,
                        hud_opt,
                        box_color=(129, 225, 45),
                        tag_bg=(38, 86, 18),
                        draw_nadir_reticle=True,
                    )
                    ok_o, jpg_o = cv2.imencode(".jpg", ann_opt, [cv2.IMWRITE_JPEG_QUALITY, 78])
                    if ok_o:
                        enc_opt = jpg_o.tobytes()
                        opt_frames += 1

                now = time.monotonic()
                if now - t_fps >= 1.2:
                    dt_win = now - t_fps
                    self._main_fps = round(main_frames / dt_win, 1) if main_bgr is not None else 0.0
                    self._opt_fps = round(opt_frames / dt_win, 1) if opt_bgr is not None else 0.0
                    self._vision_fps = self._main_fps if self._main_fps > 0 else self._opt_fps
                    main_frames = 0
                    opt_frames = 0
                    t_fps = now
                elif self._main_fps == 0.0 and main_frames >= 2 and (now - t_fps) >= 0.1:
                    self._main_fps = round(main_frames / (now - t_fps), 1)
                    self._vision_fps = self._main_fps
                    if opt_frames >= 2:
                        self._opt_fps = round(opt_frames / (now - t_fps), 1)

                with self._frame_lock:
                    if main_bgr is not None:
                        self._raw_main_bgr = main_bgr
                        self._latest_raw_bgr = main_bgr
                        self._main_connected = True
                        if enc_main is not None:
                            self._latest_main_mjpeg = enc_main
                            self._latest_mjpeg = enc_main
                            self._main_seq += 1
                            self._main_cond.notify_all()
                    else:
                        self._main_connected = False

                    if opt_bgr is not None:
                        self._raw_opt_bgr = opt_bgr
                        if main_bgr is None:
                            self._latest_raw_bgr = opt_bgr
                        self._opt_connected = True
                        if enc_opt is not None:
                            self._latest_opt_mjpeg = enc_opt
                            self._opt_seq += 1
                            self._opt_cond.notify_all()
                    else:
                        self._opt_connected = False

                    self._stream_connected = self._main_connected or self._opt_connected

                # The 3D demo does not need to encode two JPEG streams at
                # display rate while nobody has the camera panel open.
                target_dt = 0.4 if (self.sim_enabled and time.monotonic() - self._last_stream_view_ts > 4.0) else 0.054
                elapsed = time.monotonic() - t0
                if elapsed < target_dt:
                    time.sleep(target_dt - elapsed)
        finally:
            cam_pool.shutdown(wait=False)

    def _predict_single_frame(self, frame_bgr: Any, cam_name: str) -> Tuple[List[Dict[str, Any]], float]:
        model, is_ov = self._get_model()
        t0 = time.perf_counter()
        kwargs: Dict[str, Any] = {
            "source": frame_bgr,
            "conf": self.yolo_conf,
            "imgsz": 640,
            "verbose": False,
        }
        dev = (self.yolo_device or "auto").strip()
        if dev and dev != "auto":
            if dev == "openvino:cpu" or (is_ov and dev.startswith(("cuda", "mps"))):
                kwargs["device"] = "cpu"
            elif dev.startswith("intel:") and not is_ov:
                kwargs["device"] = "cpu"
            else:
                kwargs["device"] = dev

        try:
            res = model.predict(**kwargs)[0]
        except Exception:
            if kwargs.get("device") not in (None, "cpu"):
                kwargs["device"] = "cpu"
                res = model.predict(**kwargs)[0]
            else:
                raise

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        names = res.names
        is_coco = len(names) == 80 and "bottle" in names.values()
        dets_out: List[Dict[str, Any]] = []
        for box in res.boxes:
            cls_id = int(box.cls[0].item())
            cls_name = str(names.get(cls_id, cls_id))
            if self.trash_only and is_coco and cls_name not in COCO_TRASH:
                continue
            conf = round(float(box.conf[0].item()), 3)
            x1, y1, x2, y2 = [int(round(v)) for v in box.xyxy[0].tolist()]
            dets_out.append({
                "class": cls_name,
                "conf": conf,
                "bbox": [x1, y1, x2, y2],
                "camera": cam_name,
            })
        return dets_out, elapsed_ms

    def _merge_with_sim_dets(
        self,
        yolo_dets: List[Dict[str, Any]],
        sim_dets: Sequence[Dict[str, Any]],
        cam_name: str,
    ) -> List[Dict[str, Any]]:
        merged = list(yolo_dets)
        for sd in self._filter_sim_dets(sim_dets, cam_name):
            if all(_bbox_iou(sd["bbox"], yd["bbox"]) <= 0.30 for yd in yolo_dets):
                merged.append(sd)
        return merged

    def _yolo_loop(self) -> None:
        """Асинхронный поток YOLO26: инференс по MAIN / OPT / чередование BOTH + авто-пин в полёте."""
        turn_idx = 0
        while self._vision_running and not self._closed:
            if not self.yolo_enabled:
                with self._frame_lock:
                    self._detections_main = []
                    self._detections_opt = []
                    self._yolo_ms = 0.0
                time.sleep(0.15)
                continue

            # A public demo can sit open for hours with no camera viewer.
            # Keep the last detections cached and resume inference as soon as
            # the MJPEG feed is requested. Real drone processing is unaffected.
            if self.sim_enabled and time.monotonic() - self._last_stream_view_ts > 4.0:
                time.sleep(0.35)
                continue

            with self._frame_lock:
                stream_active = self._stream_connected
                main_frame = self._raw_main_bgr.copy() if (self._main_connected and self._raw_main_bgr is not None) else None
                opt_frame = self._raw_opt_bgr.copy() if (self._opt_connected and self._raw_opt_bgr is not None) else None
                sim_main = list(self._sim_main_dets)
                sim_opt = list(self._sim_opt_dets)

            if not stream_active or (main_frame is None and opt_frame is None):
                time.sleep(0.12)
                continue

            target = self.yolo_target
            cam_to_run: Optional[str] = None
            if target == "main":
                with self._frame_lock:
                    self._detections_opt = []
                cam_to_run = "main" if main_frame is not None else None
            elif target == "opt":
                with self._frame_lock:
                    self._detections_main = []
                cam_to_run = "opt" if opt_frame is not None else None
            else:  # "both" — чередуем камеры на каждом шаге воркера
                pref = "main" if (turn_idx % 2 == 0) else "opt"
                turn_idx += 1
                if pref == "main" and main_frame is not None:
                    cam_to_run = "main"
                elif pref == "opt" and opt_frame is not None:
                    cam_to_run = "opt"
                elif main_frame is not None:
                    cam_to_run = "main"
                elif opt_frame is not None:
                    cam_to_run = "opt"

            if cam_to_run is None:
                time.sleep(0.08)
                continue

            chosen_frame = main_frame if cam_to_run == "main" else opt_frame
            chosen_sim = sim_main if cam_to_run == "main" else sim_opt

            try:
                yolo_dets, ms = self._predict_single_frame(chosen_frame, cam_to_run)
                is_team_4class = "team_best_4class" in str(self.yolo_weights)
                if self.sim_enabled and self.replay_source == "none" and not is_team_4class:
                    final_dets = self._merge_with_sim_dets(yolo_dets, chosen_sim, cam_to_run)
                else:
                    final_dets = yolo_dets

                with self._frame_lock:
                    self._yolo_ms = ms
                    self._yolo_ready = True
                    if cam_to_run == "main":
                        self._detections_main = final_dets
                    else:
                        self._detections_opt = final_dets
            except Exception as exc:
                self._stream_error = f"YOLO: {exc}"
                if self.sim_enabled:
                    fallback = self._filter_sim_dets(chosen_sim, cam_to_run)
                    with self._frame_lock:
                        if cam_to_run == "main":
                            self._detections_main = fallback
                        else:
                            self._detections_opt = fallback
                time.sleep(0.25)
                continue

            # Auto-Pin мусора с Spatial NMS (0.28 м) во время полёта (IN_SKY):
            # Когда MAIN смотрит прямо по курсу (+10°), мусор на полу сканирует и пинит строго нижняя камера OPT (-90°)!
            if self.auto_pin and (time.monotonic() - self._last_auto_pin_ts) >= AUTO_PIN_INTERVAL_S:
                st = self._fast_cached_drone_status()
                cur_g = float(st.get("gimbal_deg", 10.0)) if isinstance(st, dict) and st.get("gimbal_deg") is not None else 10.0
                with self._frame_lock:
                    if cur_g >= -20.0 and self._opt_connected:
                        has_dets = bool(self.yolo_target in ("opt", "both") and self._detections_opt)
                    else:
                        has_dets = bool(
                            (self.yolo_target in ("main", "both") and self._detections_main)
                            or (self.yolo_target in ("opt", "both") and self._detections_opt)
                        )
                if has_dets and st and st.get("fly_state") == "IN_SKY":
                    alt_now = float(st.get("dist_m") or (st.get("nose_position") or [0, 0, 0])[2] or 0.0)
                    if alt_now >= 0.45:
                        self._last_auto_pin_ts = time.monotonic()
                        try:
                            pin_cam = "opt" if (cur_g >= -20.0 and self._opt_connected) else "auto"
                            self.capture_and_pin_detections(camera=pin_cam, save_full_snapshot=False)
                        except Exception:
                            pass

            # Ограничиваем частоту CPU-инференса до ~12 FPS, чтобы не перегружать CPU, WebGL и симулятор
            time.sleep(0.065 if self.yolo_device in ("cpu", "openvino:cpu") else 0.020)

    def _fast_cached_drone_status(self) -> Optional[Dict[str, Any]]:
        if self.sim_enabled:
            return self.sim.get_status()
        if self.is_relay_receiving():
            with self._relay_lock:
                return dict(self._relay_status) if isinstance(self._relay_status, dict) else None
        if self._direct_status is not None and (time.time() - self._direct_last_ts) < 2.5:
            return dict(self._direct_status)
        try:
            st = self.agent_get_json("/status", timeout=0.8)
            self._direct_status = st
            self._direct_last_ts = time.time()
            return st
        except Exception:
            return None

    # ------------------------------------------------------------------ Placeholders & MJPEG Frame Access
    def get_placeholder_frame(self, stream: str = "main") -> bytes:
        if stream == "opt":
            if self._placeholder_opt_jpeg is None:
                import cv2
                import numpy as np

                img = np.full((450, 720, 3), (24, 22, 12), dtype=np.uint8)
                cv2.rectangle(img, (20, 20), (700, 430), (88, 125, 42), 2)
                cx, cy = 360, 175
                cv2.circle(img, (cx, cy), 34, (120, 205, 55), 1, cv2.LINE_AA)
                cv2.line(img, (cx - 52, cy), (cx + 52, cy), (120, 205, 55), 1, cv2.LINE_AA)
                cv2.line(img, (cx, cy - 52), (cx, cy + 52), (120, 205, 55), 1, cv2.LINE_AA)
                cv2.putText(
                    img,
                    "CAM 02 | OPT OV9281 (-90 NADIR STANDBY)",
                    (118, 255),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.70,
                    (210, 250, 225),
                    2,
                    cv2.LINE_AA,
                )
                cv2.putText(
                    img,
                    "Global Shutter 1280x800 | Optical Flow & Nadir YOLO26",
                    (112, 292),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.54,
                    (150, 220, 180),
                    1,
                    cv2.LINE_AA,
                )
                cv2.putText(
                    img,
                    "Connect drone (10.42.0.1), Cloud Relay, or 3D Simulator",
                    (124, 326),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.50,
                    (148, 168, 210),
                    1,
                    cv2.LINE_AA,
                )
                ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 82])
                self._placeholder_opt_jpeg = jpg.tobytes() if ok else b""
            return self._placeholder_opt_jpeg

        if self._placeholder_main_jpeg is None:
            import cv2
            import numpy as np

            img = np.full((450, 720, 3), (32, 18, 12), dtype=np.uint8)
            cv2.rectangle(img, (20, 20), (700, 430), (140, 95, 36), 2)
            cv2.putText(
                img,
                "CAM 01 | MAIN OV13B10 (SERVO GIMBAL STANDBY)",
                (82, 205),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.70,
                (235, 242, 255),
                2,
                cv2.LINE_AA,
            )
            cv2.putText(
                img,
                "Connect to Pioneer Mini 2 Wi-Fi or start 3D Simulator",
                (118, 248),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.58,
                (198, 215, 255),
                1,
                cv2.LINE_AA,
            )
            cv2.putText(
                img,
                "Async YOLO26 ready | /snapshot/main.jpg + /snapshot/opt.jpg",
                (108, 286),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.52,
                (134, 239, 172),
                1,
                cv2.LINE_AA,
            )
            ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 82])
            self._placeholder_main_jpeg = jpg.tobytes() if ok else b""
        return self._placeholder_main_jpeg

    def get_mjpeg_frame(self, stream: str = "main") -> bytes:
        if stream == "opt":
            return self.get_opt_mjpeg_frame()
        with self._frame_lock:
            if self._main_connected and self._latest_main_mjpeg is not None:
                return self._latest_main_mjpeg
        return self.get_placeholder_frame("main")

    def get_opt_mjpeg_frame(self) -> bytes:
        with self._frame_lock:
            if self._opt_connected and self._latest_opt_mjpeg is not None:
                return self._latest_opt_mjpeg
        return self.get_placeholder_frame("opt")

    def wait_mjpeg_frame(self, stream: str, last_seq: int, timeout: float = 0.25) -> Tuple[bytes, int, bool]:
        """Ждёт следующий свежий кадр для плавной выдачи MJPEG в браузер без лишнего polling."""
        self._last_stream_view_ts = time.monotonic()
        is_opt = stream == "opt"
        cond = self._opt_cond if is_opt else self._main_cond
        with cond:
            cur_seq = self._opt_seq if is_opt else self._main_seq
            connected = self._opt_connected if is_opt else self._main_connected
            if connected and cur_seq == last_seq and self._vision_running and not self._closed:
                cond.wait(timeout=timeout)
            cur_seq = self._opt_seq if is_opt else self._main_seq
            connected = self._opt_connected if is_opt else self._main_connected
            jpg = self._latest_opt_mjpeg if is_opt else self._latest_main_mjpeg
            if connected and jpg is not None:
                return jpg, cur_seq, True
        return self.get_placeholder_frame("opt" if is_opt else "main"), cur_seq, False

    # ------------------------------------------------------------------ Accurate Dual-Cam 3D Projection & Spatial NMS Pinning
    def capture_and_pin_detections(
        self,
        camera: str = "auto",
        save_full_snapshot: bool = True,
    ) -> Dict[str, Any]:
        """
        Проецирует детекции MAIN и/или OPT на плоскость пола клетки в систему координат НОСА БПЛА
        и сохраняет кропы с пространственной дедупликацией (Spatial NMS 0.28 м по классу).
        """
        import cv2

        req_cam = (camera or "auto").strip().lower()
        with self._frame_lock:
            main_frame = self._raw_main_bgr.copy() if (self._main_connected and self._raw_main_bgr is not None) else None
            opt_frame = self._raw_opt_bgr.copy() if (self._opt_connected and self._raw_opt_bgr is not None) else None
            main_dets = list(self._detections_main)
            opt_dets = list(self._detections_opt)

        # Проверяем текущий угол подвеса MAIN: если MAIN смотрит прямо по горизонту (>= -20°),
        # то для картографирования МУСОРА НА ПОЛУ в режиме "auto" берём строго нижнюю камеру OPT (-90° Надир)!
        st_pre = self._fast_cached_drone_status()
        pre_gimbal = float(st_pre["gimbal_deg"]) if isinstance(st_pre, dict) and st_pre.get("gimbal_deg") is not None else 10.0

        sources: List[Tuple[str, Any, List[Dict[str, Any]]]] = []
        if req_cam == "main":
            if main_frame is not None:
                sources.append(("main", main_frame, main_dets))
        elif req_cam == "opt":
            if opt_frame is not None:
                sources.append(("opt", opt_frame, opt_dets))
        else:  # "auto" / "both"
            if pre_gimbal >= -20.0 and opt_frame is not None:
                # MAIN (+10°) работает как курсовой радар препятствий/сетки, а OPT (-90°) сканирует мусор на полу
                sources.append(("opt", opt_frame, opt_dets))
            else:
                if main_frame is not None and (self.yolo_target in ("main", "both") or opt_frame is None):
                    sources.append(("main", main_frame, main_dets))
                if opt_frame is not None and (self.yolo_target in ("opt", "both") or main_frame is None):
                    if all(s[0] != "opt" for s in sources):
                        sources.append(("opt", opt_frame, opt_dets))

        if not sources:
            return {"ok": False, "error": "Нет активного видеокадра с камер MAIN/OPT"}

        self.live_captures_dir.mkdir(parents=True, exist_ok=True)
        crops_dir = self.live_captures_dir / "crops"
        crops_dir.mkdir(exist_ok=True)

        # Поза дрона относительно центра клетки [fwd_m, right_m, dz], курс и текущий угол сервоподвеса MAIN
        drone_fwd, drone_right, dz, gimbal_deg = 0.0, 0.0, 1.35, -80.0
        delta_yaw_deg = 0.0
        st = self._fast_cached_drone_status()
        if isinstance(st, dict):
            if st.get("gimbal_deg") is not None:
                gimbal_deg = float(st["gimbal_deg"])
            cur_yaw = st.get("yaw_deg")
            ref_yaw = st.get("cage_yaw0_deg", st.get("yaw0_deg"))
            if isinstance(cur_yaw, (int, float)) and isinstance(ref_yaw, (int, float)):
                delta_yaw_deg = float(cur_yaw) - float(ref_yaw)
            nose = st.get("nose_position")
            rel = st.get("rel_position")
            raw_z = 0.0
            if isinstance(nose, (list, tuple)) and len(nose) >= 3:
                drone_fwd = float(nose[0])
                drone_right = float(nose[1])
                raw_z = float(nose[2])
            elif isinstance(rel, (list, tuple)) and len(rel) >= 3:
                drone_fwd = float(rel[0])
                drone_right = -float(rel[1])
                raw_z = float(rel[2])
            dist_val = st.get("dist_m")
            if isinstance(dist_val, (int, float)) and dist_val > 0.25:
                dz = float(dist_val)
            elif raw_z > 0.25:
                dz = raw_z

        snap_url = ""
        if save_full_snapshot:
            snap_name = f"snap_{time.strftime('%H%M%S')}_{int((time.time() % 1) * 1000):03d}.jpg"
            cv2.imwrite(str(self.live_captures_dir / snap_name), sources[0][1])
            snap_url = f"/files/live_session/{snap_name}"

        added_count = 0
        updated_count = 0
        now_hms = time.strftime("%H:%M:%S")

        for cam_name, frame, dets in sources:
            h, w = frame.shape[:2]
            if cam_name == "opt":
                cam_model = CameraModel.from_fov(w, h, fov_h_deg=84.0, gimbal_deg=-90.0, forward_deg=90.0)
            else:
                cam_model = CameraModel.from_fov(w, h, fov_h_deg=70.0, gimbal_deg=gimbal_deg, forward_deg=90.0)

            for det in dets:
                x1, y1, x2, y2 = [int(v) for v in det["bbox"]]
                u = (x1 + x2) / 2.0
                if cam_name == "opt":
                    v = (y1 + y2) / 2.0
                else:
                    v = float(y2) if gimbal_deg > -45.0 else (y1 + y2) / 2.0

                off = cam_model.pixel_to_offset(u, v, dz)
                if off is None:
                    # Луч выше горизонта (например, сетка ограждения при gimbal +10°) — не наносим на пол!
                    continue

                off_fwd, off_right = off
                if abs(delta_yaw_deg) > 0.5:
                    dy_rad = math.radians(delta_yaw_deg)
                    rot_fwd = off_fwd * math.cos(dy_rad) + off_right * math.sin(dy_rad)
                    rot_right = -off_fwd * math.sin(dy_rad) + off_right * math.cos(dy_rad)
                    off_fwd, off_right = rot_fwd, rot_right
                item_fwd = round(drone_fwd + off_fwd, 3)
                item_right = round(drone_right + off_right, 3)
                x_m = item_right
                y_m = item_fwd
                if abs(x_m) > 1.46 or abs(y_m) > 1.46:
                    # Отсекаем ложные проекции за пределами сетки клетки 3.0 x 3.0 м
                    continue
                cls_name = str(det.get("class", "waste"))
                if cls_name.strip().lower() in ("legs", "person"):
                    # Ноги оператора/людей за сеткой не считаем мусором на карте пола (но оставляем в радаре препятствий MAIN)
                    continue
                conf = round(float(det.get("conf", 0.0)), 3)

                # Небольшой отступ вокруг бокса для аккуратной иконки-кропа
                pad_x = int((x2 - x1) * 0.10)
                pad_y = int((y2 - y1) * 0.10)
                cx1, cy1 = max(0, x1 - pad_x), max(0, y1 - pad_y)
                cx2, cy2 = min(w, x2 + pad_x), min(h, y2 + pad_y)
                crop_img = frame[cy1:cy2, cx1:cx2]

                with self._map_lock:
                    matched_item: Optional[Dict[str, Any]] = None
                    best_dist = SPATIAL_NMS_RADIUS_M
                    for existing in self.live_map_items:
                        if existing.get("class") != cls_name:
                            continue
                        dist = math.hypot(float(existing["x_m"]) - x_m, float(existing["y_m"]) - y_m)
                        if dist <= best_dist:
                            best_dist = dist
                            matched_item = existing

                    if matched_item is not None:
                        prev_obs = int(matched_item.get("observations", 1))
                        w_prev = max(0.05, float(matched_item.get("conf", 0.5))) * prev_obs
                        w_new = max(0.05, conf)
                        w_tot = w_prev + w_new
                        new_x = round((float(matched_item["x_m"]) * w_prev + x_m * w_new) / w_tot, 3)
                        new_y = round((float(matched_item["y_m"]) * w_prev + y_m * w_new) / w_tot, 3)
                        matched_item["x_m"] = new_x
                        matched_item["y_m"] = new_y
                        matched_item["right_m"] = new_x
                        matched_item["fwd_m"] = new_y
                        matched_item["observations"] = prev_obs + 1
                        if conf > float(matched_item.get("conf", 0.0)):
                            matched_item["conf"] = conf
                            matched_item["confidence"] = conf
                            matched_item["camera"] = cam_name
                            matched_item["time"] = now_hms
                            crop_fname = f"live_{int(matched_item['id']):03d}.jpg"
                            if crop_img.size > 0:
                                cv2.imwrite(str(crops_dir / crop_fname), crop_img)
                            matched_item["crop_url"] = f"/files/live_session/crops/{crop_fname}"
                        updated_count += 1
                    else:
                        item_id = len(self.live_map_items) + 1
                        crop_fname = f"live_{item_id:03d}.jpg"
                        if crop_img.size > 0:
                            cv2.imwrite(str(crops_dir / crop_fname), crop_img)
                        new_item = {
                            "id": item_id,
                            "class": cls_name,
                            "class_name": cls_name,
                            "conf": conf,
                            "confidence": conf,
                            "x_m": x_m,
                            "y_m": y_m,
                            "fwd_m": item_fwd,
                            "right_m": item_right,
                            "camera": cam_name,
                            "observations": 1,
                            "crop_url": f"/files/live_session/crops/{crop_fname}",
                            "time": now_hms,
                        }
                        self.live_map_items.append(new_item)
                        added_count += 1

        with self._map_lock:
            items_snapshot = list(self.live_map_items)

        return {
            "ok": True,
            "snapshot": snap_url,
            "added": added_count,
            "updated": updated_count,
            "items": items_snapshot,
        }

    def _update_live_mosaic(self, opt_bgr: Any, st: Dict[str, Any], is_sim: bool = False) -> None:
        """Инкрементально сшивает реальный ортофотоплан пола клетки в полёте (Voronoi min-distance без двоения)."""
        import cv2
        import numpy as np

        nose = st.get("nose_position")
        if not isinstance(nose, (list, tuple)) or len(nose) < 3:
            return
        fwd_m, right_m = float(nose[0]), float(nose[1])
        z_m = float(st.get("dist_m") or nose[2] or 0.0)
        if z_m < 0.55:
            return
        ori = st.get("orientation")
        if isinstance(ori, (list, tuple)) and len(ori) >= 2:
            if abs(float(ori[0])) > 10.0 or abs(float(ori[1])) > 10.0:
                return
        yaw_deg = float(st.get("yaw_deg") or 0.0)
        out_sz = 900
        px_per_m = out_sz / 3.0
        h, w = opt_bgr.shape[:2]
        fov_h = 84.0 if is_sim else 48.0
        fx = (w * 0.5) / math.tan(math.radians(fov_h) * 0.5)
        s_px = (z_m / fx) * px_per_m

        # В симуляторе OPT: верх кадра (-v) = +fwd, право (+u) = +right (поворот yaw_deg CCW).
        # На реальном Pioneer Mini 2 OPT: -u = +fwd, -v = +right (поворот на +90° относительно сима).
        ang = math.radians(yaw_deg if is_sim else (yaw_deg + 90.0))
        ca, sa = math.cos(ang) * s_px, math.sin(ang) * s_px
        cu, cv_c = w * 0.5, h * 0.5
        ox0 = (right_m + 1.5) * px_per_m
        oy0 = (1.5 - fwd_m) * px_per_m
        M = np.array([
            [ca, sa, ox0 - (ca * cu + sa * cv_c)],
            [-sa, ca, oy0 - (-sa * cu + ca * cv_c)],
        ], dtype=np.float64)

        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        rad = np.hypot((xx - cu) / max(1.0, cu), (yy - cv_c) / max(1.0, cv_c))
        bmask = np.zeros((h, w), dtype=np.uint8)
        m_pad = max(8, min(20, min(h, w) // 25))
        bmask[m_pad:h - m_pad, m_pad:w - m_pad] = 255

        w_img = cv2.warpAffine(opt_bgr, M, (out_sz, out_sz), flags=cv2.INTER_LINEAR, borderValue=(128, 128, 128))
        w_m = cv2.warpAffine(bmask, M, (out_sz, out_sz), flags=cv2.INTER_NEAREST) > 127
        w_r = cv2.warpAffine(rad, M, (out_sz, out_sz), flags=cv2.INTER_LINEAR, borderValue=99.0)
        w_r[~w_m] = 99.0

        with self._map_lock:
            if self._live_mosaic_canvas is None:
                self._live_mosaic_canvas = np.full((out_sz, out_sz, 3), (128, 128, 128), dtype=np.uint8)
                self._live_mosaic_dist = np.full((out_sz, out_sz), 99.0, dtype=np.float32)
            better = w_m & (w_r < self._live_mosaic_dist)
            if np.any(better):
                self._live_mosaic_canvas[better] = w_img[better]
                self._live_mosaic_dist[better] = w_r[better]
                self._live_mosaic_frames += 1
                ok, jpg = cv2.imencode(".jpg", self._live_mosaic_canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 86])
                if ok:
                    self._live_mosaic_jpeg = jpg.tobytes()

    def get_live_mosaic_jpeg(self) -> Optional[bytes]:
        with self._map_lock:
            return self._live_mosaic_jpeg

    def clear_live_map(self) -> None:
        with self._map_lock:
            self.live_map_items.clear()
            self._live_mosaic_canvas = None
            self._live_mosaic_dist = None
            self._live_mosaic_jpeg = None
            self._live_mosaic_frames = 0
