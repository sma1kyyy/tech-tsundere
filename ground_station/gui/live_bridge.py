"""
Мост реального времени между веб-сервисом на ПК/Mac и Геоскан Пионер Мини 2:
- Сканирование Wi-Fi сетей дронов (macOS CoreWLAN / Windows netsh / Linux nmcli) и подключение
- Автозапуск бортового агента pioneer_kit/drone_agent.py (камера + подвес + полёт по зонам)
- Живой видеопоток с наложением детекций Ultralytics YOLO26x / YOLO26n (MPS / NPU / CPU)
- Фиксация найденных объектов мусора с кропами-иконками на локальной карте клетки
"""

from __future__ import annotations

from collections import deque
import json
import os
import platform
import re
import shlex
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[2]
LIVE_CAPTURES_DIR = ROOT / "pioneer_kit" / "received" / "live_session"
OPENER = build_opener(ProxyHandler({}))

DRONE_SSID_RE = re.compile(r"(pmini2|mini2|pioneer|geoscan)", re.IGNORECASE)

COCO_TRASH = {
    "bottle", "cup", "wine glass", "bowl", "fork", "knife", "spoon", "banana", "apple",
    "orange", "sandwich", "pizza", "donut", "cake", "book", "scissors", "toothbrush",
    "cell phone", "remote", "handbag", "backpack", "umbrella", "sports ball", "frisbee",
    "vase", "teddy bear", "mouse", "keyboard", "tie", "suitcase",
}


def _macos_wifi_device() -> str:
    try:
        out = subprocess.check_output(["networksetup", "-listallhardwareports"], text=True, stderr=subprocess.DEVNULL, timeout=3)
        m = re.search(r"Hardware Port:\s*(?:Wi-Fi|AirPort)\s*\nDevice:\s*(\w+)", out)
        if m:
            return m.group(1)
    except Exception:
        pass
    return "en0"


# --------------------------------------------------------------------------- Wi-Fi discovery
def get_current_wifi_info() -> Dict[str, Any]:
    info: Dict[str, Any] = {"ssid": None, "ip_en0": None, "wifi_dev": "en0", "drone_reachable": False, "platform": platform.system()}
    if platform.system() == "Darwin":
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
                text=True, stderr=subprocess.DEVNULL, timeout=2,
            )
            if "Current Wi-Fi Network:" in out:
                info["ssid"] = out.split("Current Wi-Fi Network:", 1)[1].strip()
        except Exception:
            pass
    info["drone_reachable"] = ping_host("10.42.0.1")
    return info


def ping_host(host: str) -> bool:
    flag = "-n" if platform.system() == "Windows" else "-c"
    w_flag = "-w" if platform.system() == "Windows" else "-W"
    timeout_val = "800"
    try:
        res = subprocess.run(
            ["ping", flag, "1", w_flag, timeout_val, host],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2.5,
        )
        return res.returncode == 0
    except Exception:
        return False


def scan_wifi_networks() -> List[Dict[str, Any]]:
    """Возвращает список Wi-Fi сетей рядом, с приоритетом дронов Геоскан Пионер Мини 2."""
    found: Dict[str, int] = {}
    sys_name = platform.system()

    if sys_name == "Darwin":
        swift_code = (
            'import CoreWLAN; '
            'if let i = CWWiFiClient.shared().interface(), '
            'let nets = try? i.scanForNetworks(withName: nil) { '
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
            out = subprocess.check_output(["netsh", "wlan", "show", "networks", "mode=bssid"],
                                          text=True, errors="ignore", timeout=8)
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
            out = subprocess.check_output(["nmcli", "-t", "-f", "SSID,SIGNAL", "dev", "wifi", "list"],
                                          text=True, stderr=subprocess.DEVNULL, timeout=8)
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


def connect_wifi_network(ssid: str, password: str = "geoscan123") -> Dict[str, Any]:
    """Подключает Mac/ПК к Wi-Fi сети дрона."""
    sys_name = platform.system()
    if sys_name == "Darwin":
        dev = _macos_wifi_device()
        cmd = ["networksetup", "-setairportnetwork", dev, ssid]
        if password:
            cmd.append(password)
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        if proc.returncode != 0 or "Failed" in proc.stdout or "Could not find" in proc.stdout or "Error" in proc.stdout:
            return {"ok": False, "error": (proc.stdout + " " + proc.stderr).strip() or "Ошибка подключения Wi-Fi"}
        # Ждём получения IP 10.42.0.x и пинга 10.42.0.1
        for _ in range(16):
            if ping_host("10.42.0.1"):
                return {"ok": True, "ssid": ssid, "host": "10.42.0.1"}
            time.sleep(0.5)
        return {"ok": True, "ssid": ssid, "host": "10.42.0.1", "note": "Wi-Fi подключён, ожидаем пинг 10.42.0.1"}
    elif sys_name == "Linux":
        cmd = ["nmcli", "dev", "wifi", "connect", ssid]
        if password:
            cmd += ["password", password]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        return {"ok": proc.returncode == 0, "error": proc.stderr.strip(), "ssid": ssid, "host": "10.42.0.1"}
    return {"ok": False, "error": f"Автоподключение Wi-Fi на {sys_name} не поддержано — подключитесь вручную."}


# --------------------------------------------------------------------------- Live Drone + YOLO Bridge
class DroneBridge:
    def __init__(self) -> None:
        self.host = "10.42.0.1"
        self.agent_port = 8866
        self.ssh_user = "pioneermini"
        self.ssh_pass = "geoscan123"
        self._agent_proc: Optional[subprocess.Popen] = None
        self._agent_tail: deque[str] = deque(maxlen=40)
        self._lock = threading.Lock()
        self._placeholder_jpeg: Optional[bytes] = None

        # Live vision + YOLO state
        self.yolo_enabled = True
        self.yolo_weights = self._pick_default_weights()
        self.yolo_device = self._pick_default_device()
        self.yolo_conf = 0.30
        self.trash_only = False

        self._model = None
        self._model_key: Tuple[str, str] = ("", "")
        self._model_lock = threading.Lock()

        self._frame_lock = threading.Lock()
        self._latest_mjpeg: Optional[bytes] = None
        self._latest_raw_bgr = None
        self._latest_detections: List[Dict[str, Any]] = []
        self._vision_fps = 0.0
        self._yolo_ms = 0.0
        self._stream_connected = False
        self._stream_error = ""
        self._vision_running = False
        self._vision_thread: Optional[threading.Thread] = None

        # Зафиксированные на карте объекты в текущей живой сессии
        self.live_map_items: List[Dict[str, Any]] = []

    def _pick_default_weights(self) -> str:
        for cand in ("yolo26x_int8_openvino_model", "yolo26x.pt", "yolo26n.pt"):
            if (ROOT / cand).exists():
                return cand
        return "yolo26x.pt"

    def _pick_default_device(self) -> str:
        try:
            import torch
            if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
                return "mps"
            if torch.cuda.is_available():
                return "0"
        except Exception:
            pass
        return "cpu"

    def available_models(self) -> List[str]:
        found = []
        for p in sorted(ROOT.glob("yolo26*.pt")):
            found.append(p.name)
        for p in sorted(ROOT.glob("*openvino_model")):
            if p.is_dir():
                found.append(p.name)
        for d in ("yolo26x.pt", "yolo26n.pt"):
            if d not in found:
                found.append(d)
        return found

    # --- HTTP proxy to onboard drone_agent.py ---
    def _agent_url(self, path: str) -> str:
        return f"http://{self.host}:{self.agent_port}{path}"

    def agent_get_json(self, path: str, timeout: float = 2.0) -> Dict[str, Any]:
        with OPENER.open(self._agent_url(path), timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def agent_post_json(self, path: str, payload: Dict[str, Any], timeout: float = 5.0) -> Dict[str, Any]:
        raw = json.dumps(payload).encode("utf-8")
        req = Request(self._agent_url(path), data=raw, headers={"Content-Type": "application/json"}, method="POST")
        with OPENER.open(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def is_agent_alive(self) -> bool:
        try:
            self.agent_get_json("/status", timeout=1.2)
            return True
        except Exception:
            return False

    def bootstrap_agent(self, host: str = "10.42.0.1", ssh_user: str = "pioneermini",
                        ssh_pass: str = "geoscan123") -> Dict[str, Any]:
        """Подключается к дрону: при необходимости заливает и запускает drone_agent.py + камеру."""
        with self._lock:
            self.host = host.strip() or "10.42.0.1"
            self.ssh_user = ssh_user.strip() or "pioneermini"
            self.ssh_pass = ssh_pass or "geoscan123"

            if not ping_host(self.host):
                return {"ok": False, "error": f"Дрон {self.host} не отвечает на ping. Проверьте Wi-Fi подключение."}

            if self.is_agent_alive():
                cur_st = self.agent_get_json("/status")
                if cur_st.get("agent_version") == "soft-land-v2":
                    self.ensure_vision_running()
                    return {"ok": True, "already_running": True, "host": self.host, "status": cur_st}

            # Копируем свежий drone_agent.py на дрон и запускаем через expect (держим SSH открытым!)
            agent_src = ROOT / "pioneer_kit" / "drone_agent.py"
            if not agent_src.is_file():
                return {"ok": False, "error": f"Не найден {agent_src}"}

            ssh_opts = "-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR"
            env = dict(os.environ)
            env["DRONE_PASS"] = self.ssh_pass
            env["AGENT_SRC"] = str(agent_src)
            env["SSH_TARGET"] = f"{self.ssh_user}@{self.host}"

            # 1. SCP upload прямо в ~/drone_agent.py (работает на любом новом Пионере Мини 2!)
            scp_expect = f'''
set timeout 18
spawn scp {ssh_opts} $env(AGENT_SRC) $env(SSH_TARGET):~/drone_agent.py
expect {{
  "password:" {{ send -- "$env(DRONE_PASS)\\r"; exp_continue }}
  eof
}}
catch wait result
exit [lindex $result 3]
'''
            proc_scp = subprocess.run(
                ["/usr/bin/expect", "-"], input=scp_expect, env=env,
                text=True, capture_output=True, timeout=22,
            )
            if proc_scp.returncode != 0:
                return {"ok": False, "error": f"Ошибка SCP на дрон: {(proc_scp.stdout + proc_scp.stderr)[-300:]}"}

            # 2. Stop previous local SSH handle if any
            if self._agent_proc is not None and self._agent_proc.poll() is None:
                self._agent_proc.terminate()
                self._agent_proc = None
            self._agent_tail.clear()

            # 3. Launch persistent SSH running media-server restart + drone_agent.py
            #    (удержание SSH-сессии предотвращает RemoveIPC-очистку /dev/shm на Ubuntu!)
            q_pass = shlex.quote(self.ssh_pass)
            remote_cmd = (
                f"if [ -f /tmp/drone_agent.pid ]; then kill $(cat /tmp/drone_agent.pid) 2>/dev/null || true; fi; "
                f"fuser -k {self.agent_port}/tcp 2>/dev/null || true; sleep 0.4; "
                f"printf '%s\\n' {q_pass} | sudo -S systemctl restart media-server && sleep 2 && "
                f"python3 -u ~/drone_agent.py --port {self.agent_port}"
            )
            env["REMOTE_CMD"] = remote_cmd
            ssh_expect = f'''
set timeout -1
spawn ssh {ssh_opts} -o ServerAliveInterval=15 $env(SSH_TARGET) $env(REMOTE_CMD)
expect {{
  "password:" {{ send -- "$env(DRONE_PASS)\\r"; exp_continue }}
  eof
}}
'''
            self._agent_proc = subprocess.Popen(
                ["/usr/bin/expect", "-c", ssh_expect],
                env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )

            # Обязательно вычитываем stdout в фоновом потоке, чтобы буфер pipe не заблокировал drone_agent.py!
            def _drain_ssh(proc: subprocess.Popen) -> None:
                if proc.stdout is None:
                    return
                for line in proc.stdout:
                    self._agent_tail.append(line.rstrip())

            drain_t = threading.Thread(target=_drain_ssh, args=(self._agent_proc,), daemon=True)
            drain_t.start()

            # Ждём поднятия HTTP-агента до 20 сек
            for _ in range(40):
                if self.is_agent_alive():
                    self.ensure_vision_running()
                    return {"ok": True, "started": True, "host": self.host, "status": self.agent_get_json("/status")}
                if self._agent_proc.poll() is not None:
                    drain_t.join(timeout=0.5)
                    out = "\n".join(self._agent_tail)
                    return {"ok": False, "error": f"Бортовой агент завершился: {out[-350:]}"}
                time.sleep(0.5)

            tail = "\n".join(self._agent_tail)
            return {"ok": False, "error": f"Таймаут старта drone_agent.py (:{self.agent_port}). Лог: {tail[-250:]}"}

    # --- Live YOLO26 vision loop ---
    def configure_yolo(self, enabled: Optional[bool] = None, weights: Optional[str] = None,
                       device: Optional[str] = None, conf: Optional[float] = None,
                       trash_only: Optional[bool] = None) -> Dict[str, Any]:
        if enabled is not None:
            self.yolo_enabled = bool(enabled)
        if weights is not None and weights.strip():
            self.yolo_weights = weights.strip()
        if device is not None and device.strip():
            self.yolo_device = device.strip()
        if conf is not None:
            self.yolo_conf = max(0.05, min(0.95, float(conf)))
        if trash_only is not None:
            self.trash_only = bool(trash_only)
        return self.vision_state()

    def vision_state(self) -> Dict[str, Any]:
        with self._frame_lock:
            dets = list(self._latest_detections)
        return {
            "stream_connected": self._stream_connected,
            "stream_error": self._stream_error,
            "yolo_enabled": self.yolo_enabled,
            "yolo_weights": self.yolo_weights,
            "yolo_device": self.yolo_device,
            "yolo_conf": self.yolo_conf,
            "trash_only": self.trash_only,
            "vision_fps": self._vision_fps,
            "yolo_ms": self._yolo_ms,
            "detections": dets,
            "available_models": self.available_models(),
            "live_map_items": list(self.live_map_items),
        }

    def _get_model(self):
        with self._model_lock:
            key = (self.yolo_weights, self.yolo_device)
            if self._model is not None and self._model_key == key:
                return self._model
            from ultralytics import YOLO

            wpath = ROOT / self.yolo_weights
            source = str(wpath) if wpath.exists() else self.yolo_weights
            self._model = YOLO(source, task="detect")
            self._model_key = key
            return self._model

    def ensure_vision_running(self) -> None:
        if self._vision_running and self._vision_thread and self._vision_thread.is_alive():
            return
        self._vision_running = True
        self._vision_thread = threading.Thread(target=self._vision_loop, daemon=True)
        self._vision_thread.start()

    def _grab_frame_http(self):
        import cv2
        import numpy as np

        with OPENER.open(self._agent_url("/snapshot.jpg"), timeout=2.0) as resp:
            buf = np.frombuffer(resp.read(), dtype=np.uint8)
            return cv2.imdecode(buf, cv2.IMREAD_COLOR)

    def _vision_loop(self) -> None:
        import cv2
        import numpy as np

        cap = None
        use_rtsp = True
        rtsp_failures = 0
        frames = 0
        t_fps = time.monotonic()

        while self._vision_running:
            frame = None
            try:
                if use_rtsp:
                    if cap is None or not cap.isOpened():
                        rtsp_url = f"rtsp://{self.host}:8554/MAIN"
                        cap = cv2.VideoCapture(rtsp_url, cv2.CAP_FFMPEG)
                        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                    ok, f = cap.read() if cap.isOpened() else (False, None)
                    if ok and f is not None:
                        frame = f
                        rtsp_failures = 0
                    else:
                        rtsp_failures += 1
                        if cap is not None:
                            cap.release()
                            cap = None
                        if rtsp_failures >= 3:
                            use_rtsp = False
                if frame is None:
                    frame = self._grab_frame_http()
                    if frame is not None and rtsp_failures > 0:
                        rtsp_failures = max(0, rtsp_failures - 1)
            except Exception as exc:
                self._stream_connected = False
                self._stream_error = str(exc)
                time.sleep(0.35)
                continue

            if frame is None:
                self._stream_connected = False
                time.sleep(0.15)
                continue

            self._stream_connected = True
            self._stream_error = ""
            annotated = frame.copy()
            dets_out: List[Dict[str, Any]] = []

            if self.yolo_enabled:
                try:
                    model = self._get_model()
                    t0 = time.perf_counter()
                    kwargs: Dict[str, Any] = {"source": frame, "conf": self.yolo_conf, "imgsz": 640, "verbose": False}
                    if self.yolo_device and self.yolo_device != "auto":
                        kwargs["device"] = self.yolo_device
                    res = model.predict(**kwargs)[0]
                    self._yolo_ms = round((time.perf_counter() - t0) * 1000.0, 1)

                    names = res.names
                    is_coco = len(names) == 80 and "bottle" in names.values()
                    for box in res.boxes:
                        cls_id = int(box.cls[0].item())
                        cls_name = str(names.get(cls_id, cls_id))
                        if self.trash_only and is_coco and cls_name not in COCO_TRASH:
                            continue
                        conf = round(float(box.conf[0].item()), 3)
                        x1, y1, x2, y2 = [int(round(v)) for v in box.xyxy[0].tolist()]
                        dets_out.append({"class": cls_name, "conf": conf, "bbox": [x1, y1, x2, y2]})
                        cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 210, 255), 2)
                        lbl = f"{cls_name} {conf*100:.0f}%"
                        cv2.rectangle(annotated, (x1, max(0, y1 - 22)), (x1 + len(lbl) * 10 + 8, y1), (31, 42, 107), -1)
                        cv2.putText(annotated, lbl, (x1 + 4, max(16, y1 - 6)),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
                except Exception as exc:
                    self._stream_error = f"YOLO: {exc}"
            else:
                self._yolo_ms = 0.0

            # HUD overlay
            hud = (
                f"LIVE | {self.yolo_weights if self.yolo_enabled else 'YOLO OFF'} "
                f"({self.yolo_device}) | {self._vision_fps:.1f} FPS | {self._yolo_ms:.0f} ms | dets: {len(dets_out)}"
            )
            cv2.rectangle(annotated, (0, 0), (annotated.shape[1], 30), (19, 18, 47), -1)
            cv2.putText(annotated, hud, (10, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (230, 236, 255), 1, cv2.LINE_AA)

            ok, jpg = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 80])
            if ok:
                with self._frame_lock:
                    self._latest_raw_bgr = frame
                    self._latest_mjpeg = jpg.tobytes()
                    self._latest_detections = dets_out

            frames += 1
            now = time.monotonic()
            if now - t_fps >= 1.5:
                self._vision_fps = round(frames / (now - t_fps), 1)
                frames = 0
                t_fps = now

            if not use_rtsp:
                time.sleep(0.03)

        if cap is not None:
            cap.release()

    def get_placeholder_frame(self) -> bytes:
        if self._placeholder_jpeg is None:
            import cv2
            import numpy as np

            img = np.full((450, 720, 3), (36, 20, 14), dtype=np.uint8)
            cv2.rectangle(img, (24, 24), (696, 426), (105, 52, 42), 2)
            cv2.putText(img, "WAITING FOR DRONE CAMERA (OV13B10)", (112, 205),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.78, (230, 238, 255), 2, cv2.LINE_AA)
            cv2.putText(img, "Connect to Pioneer Mini 2 Wi-Fi on Tab 1", (145, 245),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.62, (168, 191, 255), 1, cv2.LINE_AA)
            cv2.putText(img, "YOLO26x ready | RTSP :8554/MAIN + HTTP fallback", (128, 282),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.54, (134, 239, 172), 1, cv2.LINE_AA)
            ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 82])
            self._placeholder_jpeg = jpg.tobytes() if ok else b""
        return self._placeholder_jpeg

    def get_mjpeg_frame(self) -> bytes:
        with self._frame_lock:
            if self._latest_mjpeg is not None:
                return self._latest_mjpeg
        return self.get_placeholder_frame()

    def capture_and_pin_detections(self) -> Dict[str, Any]:
        """Сохраняет текущий кадр и переносит найденные YOLO объекты (с кропами!) на карту клетки."""
        import cv2

        with self._frame_lock:
            frame = None if self._latest_raw_bgr is None else self._latest_raw_bgr.copy()
            dets = list(self._latest_detections)
        if frame is None:
            return {"ok": False, "error": "Нет видеокадра с камеры"}

        LIVE_CAPTURES_DIR.mkdir(parents=True, exist_ok=True)
        crops_dir = LIVE_CAPTURES_DIR / "crops"
        crops_dir.mkdir(exist_ok=True)

        # Текущие координаты дрона из бортового агента
        dx, dy, dz, gimbal = 0.0, 0.0, 1.6, -80.0
        try:
            st = self.agent_get_json("/status", timeout=1.0)
            rel = st.get("rel_position") or [0.0, 0.0, 1.6]
            dx, dy = float(rel[0]), float(rel[1])
            dz = max(0.4, float(rel[2]) if float(rel[2]) > 0.3 else 1.6)
            gimbal = float(st.get("gimbal_deg", -80.0))
        except Exception:
            pass

        sys.path.insert(0, str(ROOT))
        from ground_station.mapping.mapper import CameraModel

        h, w = frame.shape[:2]
        cam = CameraModel.from_fov(w, h, fov_h_deg=70.0, gimbal_deg=gimbal, forward_deg=90.0)
        ts = time.strftime("%H%M%S")
        snap_name = f"snap_{ts}.jpg"
        cv2.imwrite(str(LIVE_CAPTURES_DIR / snap_name), frame)

        added = []
        for det in dets:
            x1, y1, x2, y2 = det["bbox"]
            u, v = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            xy = cam.pixel_to_room(u, v, dx, dy, dz) or (dx, dy)
            item_id = len(self.live_map_items) + 1
            crop_name = f"live_{item_id:03d}.jpg"
            crop = frame[max(0, y1):min(h, y2), max(0, x1):min(w, x2)]
            if crop.size > 0:
                cv2.imwrite(str(crops_dir / crop_name), crop)
            item = {
                "id": item_id,
                "class": det["class"],
                "conf": det["conf"],
                "x_m": xy[0],
                "y_m": xy[1],
                "crop_url": f"/files/live_session/crops/{crop_name}",
                "time": time.strftime("%H:%M:%S"),
            }
            self.live_map_items.append(item)
            added.append(item)

        return {"ok": True, "snapshot": f"/files/live_session/{snap_name}", "added": len(added), "items": self.live_map_items}

    def clear_live_map(self) -> None:
        self.live_map_items.clear()
