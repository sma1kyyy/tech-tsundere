#!/usr/bin/env python3
"""
Полевой ретранслятор (Uplink Relay) для Геоскан Пионер Мини 2 — tech-tsundere («Цундере»).

Позволяет любому ноутбуку в поле (например, MacBook, подключённому по Wi-Fi к дрону 10.42.0.1
и одновременно к интернету через iPhone USB / LTE-модем) транслировать в реальном времени:
  - два видеопотока с борта: основную камеру (MAIN) и камеру оптического потока (OPT),
  - полную телеметрию бортового агента (/status),
  - двунаправленные команды управления полётом, подвесом и LED с удалённого публичного сервера
    (Tailscale Funnel https://miwifi-rd04-srv.tail9832cb.ts.net, http://100.74.154.125:8080
    или Cloudflare Quick Tunnel https://*.trycloudflare.com).

Зависимости: ТОЛЬКО стандартная библиотека Python 3 (zero external packages).

Пример CLI:
    python3 ground_station/gui/uplink_relay.py \
        --server http://miwifi-rd04-srv.tail9832cb.ts.net:8080 \
        --drone-host 10.42.0.1 --drone-port 8866
"""

from __future__ import annotations

import argparse
import base64
import concurrent.futures
import http.client
import io
import json
import os
import re
import signal
import ssl
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse


def _make_permissive_ssl_context() -> ssl.SSLContext:
    """SSL-контекст для удалённого сервера (поддерживает Tailscale Funnel, Cloudflare и self-signed сертификаты)."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


SSL_CONTEXT = _make_permissive_ssl_context()


def normalize_server_url(server_url: str) -> str:
    """Приводит URL удалённого сервера к базовому виду без завершающего слэша."""
    raw = (server_url or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        host_part = raw.split("/", 1)[0]
        has_port = ":" in host_part
        is_public_tls_domain = (
            host_part.endswith(".ts.net")
            or host_part.endswith(".trycloudflare.com")
        )
        scheme = "https://" if (is_public_tls_domain and not has_port) else "http://"
        raw = scheme + raw
    raw = raw.rstrip("/")
    if raw.endswith("/api/relay/push"):
        raw = raw[: -len("/api/relay/push")]
    return raw


class UplinkRelayClient:
    """
    Клиент двунаправленной ретрансляции Дрон (10.42.0.1:8866) <-> Удалённый веб-сервер.
    Потокобезопасен, может импортироваться напрямую в live_bridge.py / server.py или запускаться из CLI.
    """

    def __init__(
        self,
        default_hz: float = 12.0,
        host_command_handler: Optional[Callable[[str, Dict[str, Any]], Dict[str, Any]]] = None,
        host_state_provider: Optional[Callable[[bool], Dict[str, Any]]] = None,
    ) -> None:
        self._default_hz = max(1.0, min(25.0, float(default_hz)))
        self._host_command_handler = host_command_handler
        self._host_state_provider = host_state_provider
        self._lock = threading.Lock()
        self._cmd_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._host_thread: Optional[threading.Thread] = None

        # Keep-Alive соединение к облачному серверу (используется только внутри потока _relay_loop,
        # строго напрямую через http.client в обход любых системных VPN/TUN HTTP/SOCKS прокси)
        self._server_conn: Optional[http.client.HTTPConnection] = None
        self._server_conn_key: Tuple[str, str, int] = ("", "", 0)

        # Кэш проверки наличия подсети дрона 10.42.0.x на Wi-Fi интерфейсе macOS (защита от CGNAT iPhone en7)
        self._macos_wifi_dev: Optional[str] = None
        self._subnet_check_mono: float = 0.0
        self._subnet_ready_cached: bool = False

        self._host_wifi_current: Optional[Dict[str, Any]] = None
        self._host_wifi_networks: Optional[List[Dict[str, Any]]] = None
        self._host_state_dirty: bool = False
        self._last_host_push_mono: float = 0.0

        self._running: bool = False
        self._server_url: str = ""
        self._drone_host: str = "10.42.0.1"
        self._drone_port: int = 8866
        self._token: str = ""
        self._target_hz: float = self._default_hz

        self._connected: bool = False
        self._drone_connected: bool = False
        self._push_fps: float = 0.0
        self._frames_sent: int = 0
        self._commands_executed: int = 0
        self._last_error: str = ""
        self._last_push_ts: float = 0.0
        self._latency_ms: float = 0.0

        self._pending_results: List[Dict[str, Any]] = []

    # ------------------------------------------------------------------ Public API
    def start(
        self,
        server_url: str,
        drone_host: str = "10.42.0.1",
        drone_port: int = 8866,
        token: str = "",
        hz: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Запускает (или перезапускает с новыми параметрами) фоновый поток ретрансляции (~8-12 Гц)."""
        norm_url = normalize_server_url(server_url)
        if not norm_url:
            return {"ok": False, "error": "Не указан URL удалённого сервера (server_url)", **self.get_status()}

        parsed = urlparse(norm_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return {"ok": False, "error": f"Некорректный server_url: {server_url}", **self.get_status()}

        # Если уже запущен — аккуратно останавливаем предыдущий рабочий поток перед стартом нового
        if self._running:
            self.stop()

        with self._lock:
            self._server_url = norm_url
            self._drone_host = (drone_host or "10.42.0.1").strip() or "10.42.0.1"
            self._drone_port = int(drone_port or 8866)
            self._token = (token or "").strip()
            self._target_hz = max(1.0, min(25.0, float(hz if hz is not None else self._default_hz)))
            self._connected = False
            self._drone_connected = False
            self._push_fps = 0.0
            self._last_error = ""
            self._subnet_check_mono = 0.0
            self._running = True
            self._stop_event.clear()

            self._thread = threading.Thread(
                target=self._relay_loop,
                name="tsundere-uplink-relay",
                daemon=True,
            )
            self._thread.start()
            if self._host_state_provider is not None:
                self._host_thread = threading.Thread(
                    target=self._host_state_loop,
                    name="tsundere-uplink-host-wifi",
                    daemon=True,
                )
                self._host_thread.start()

        return {"ok": True, **self.get_status()}

    def stop(self) -> Dict[str, Any]:
        """Останавливает фоновый поток ретрансляции."""
        self._stop_event.set()
        worker: Optional[threading.Thread] = None
        with self._lock:
            self._running = False
            worker = self._thread
            self._thread = None

        if worker is not None and worker.is_alive() and worker is not threading.current_thread():
            worker.join(timeout=2.5)

        with self._lock:
            self._connected = False
            self._drone_connected = False
            self._push_fps = 0.0

        return {"ok": True, **self.get_status()}

    def get_status(self) -> Dict[str, Any]:
        """Возвращает текущее состояние ретранслятора для Web UI / CLI мониторинга."""
        with self._lock:
            return {
                "running": self._running,
                "server_url": self._server_url,
                "drone_host": self._drone_host,
                "drone_port": self._drone_port,
                "connected": self._connected,
                "drone_connected": self._drone_connected,
                "push_fps": self._push_fps,
                "frames_sent": self._frames_sent,
                "commands_executed": self._commands_executed,
                "last_error": self._last_error,
                "last_push_ts": self._last_push_ts,
                "latency_ms": self._latency_ms,
            }

    # ------------------------------------------------------------------ Subnet guard & Drone HTTP helpers
    def _get_macos_wifi_device(self) -> str:
        """Определяет имя Wi-Fi интерфейса macOS (обычно en0) с кэшированием."""
        if self._macos_wifi_dev:
            return self._macos_wifi_dev
        dev = "en0"
        try:
            out = subprocess.check_output(
                ["networksetup", "-listallhardwareports"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=2.0,
            )
            m = re.search(r"Hardware Port:\s*(?:Wi-Fi|AirPort)\s*\nDevice:\s*(\w+)", out)
            if m:
                dev = m.group(1)
        except Exception:
            dev = "en0"
        self._macos_wifi_dev = dev
        return dev

    def _is_drone_subnet_ready(self) -> bool:
        """
        Мгновенная защита на macOS от ухода пакетов 10.42.0.1 в сотовый шлюз CGNAT iPhone (10.0.0.0/8 на en7).
        Если на Wi-Fi интерфейсе Mac нет адреса 'inet 10.42.0.', возвращает False без ожидания TCP-таймаута.
        Результат кэшируется на 1.2 секунды. На Linux/Windows или для 127.0.0.1 всегда возвращает True.
        """
        if sys.platform != "darwin" or not self._drone_host.startswith("10.42.0."):
            return True

        now = time.monotonic()
        with self._lock:
            if (now - self._subnet_check_mono) < 1.2:
                return self._subnet_ready_cached

        dev = self._get_macos_wifi_device()
        ready = False
        try:
            out = subprocess.check_output(
                ["ifconfig", dev],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=1.0,
            )
            ready = "inet 10.42.0." in out
        except Exception:
            ready = False

        with self._lock:
            self._subnet_check_mono = time.monotonic()
            self._subnet_ready_cached = ready
        return ready

    def _drone_base_url(self) -> str:
        return f"http://{self._drone_host}:{self._drone_port}"

    def _fetch_drone_status(self, timeout: float = 1.2) -> Tuple[Optional[Dict[str, Any]], bool, str]:
        """
        Опрашивает GET /status бортового агента напрямую через http.client.HTTPConnection
        (100% обход системных VPN/TUN прокси, потокобезопасно).
        Возвращает (status_dict, tcp_reachable, err_msg).
        """
        conn = http.client.HTTPConnection(self._drone_host, self._drone_port, timeout=timeout)
        try:
            conn.request(
                "GET",
                "/status",
                headers={"Accept": "application/json", "Connection": "close"},
            )
            resp = conn.getresponse()
            raw = resp.read()
            status = int(resp.status)
            if 200 <= status < 300:
                data = json.loads(raw.decode("utf-8")) if raw else {}
                return (data if isinstance(data, dict) else {"raw": data}), True, ""
            return None, True, f"HTTP {status} on /status"
        except Exception as exc:
            return None, False, str(exc)
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _fetch_drone_jpeg(self, path: str, timeout: float = 1.2) -> Tuple[Optional[bytes], int]:
        """
        Забирает JPEG-кадр с бортового агента напрямую через http.client.HTTPConnection.
        Возвращает (jpeg_bytes | None, http_status_or_0).
        """
        norm_path = path if path.startswith("/") else f"/{path}"
        conn = http.client.HTTPConnection(self._drone_host, self._drone_port, timeout=timeout)
        try:
            conn.request(
                "GET",
                norm_path,
                headers={"Accept": "image/jpeg,*/*", "Connection": "close"},
            )
            resp = conn.getresponse()
            data = resp.read()
            status = int(resp.status)
            if 200 <= status < 300:
                return (data if data else None), status
            return None, status
        except Exception:
            return None, 0
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _compress_for_uplink(self, jpg_bytes: Optional[bytes], max_w: int = 640, quality: int = 62) -> Optional[bytes]:
        if not jpg_bytes or len(jpg_bytes) < 42000:
            return jpg_bytes
        try:
            import cv2
            import numpy as np

            buf = np.frombuffer(jpg_bytes, dtype=np.uint8)
            img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
            if img is None:
                return jpg_bytes
            h, w = img.shape[:2]
            if w > max_w:
                new_h = max(120, int(round(h * (max_w / float(w)))))
                img = cv2.resize(img, (max_w, new_h), interpolation=cv2.INTER_AREA)
            ok, enc = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
            return enc.tobytes() if ok else jpg_bytes
        except Exception:
            return jpg_bytes

    def _fetch_main_camera(self, timeout: float = 1.2) -> Optional[bytes]:
        """Забирает и облегчает кадр MAIN (/snapshot/main.jpg с фоллбэком на /snapshot.jpg)."""
        main_jpg, code = self._fetch_drone_jpeg("/snapshot/main.jpg", timeout=timeout)
        if main_jpg is None and code in (404, 405, 501):
            main_jpg, _ = self._fetch_drone_jpeg("/snapshot.jpg", timeout=timeout)
        return self._compress_for_uplink(main_jpg, 640, 65)

    def _fetch_opt_camera(self, timeout: float = 0.9) -> Optional[bytes]:
        """Забирает и облегчает кадр OPT (/snapshot/opt.jpg; 404/503 игнорируются)."""
        opt_jpg, _ = self._fetch_drone_jpeg("/snapshot/opt.jpg", timeout=timeout)
        return self._compress_for_uplink(opt_jpg, 640, 58)

    def _fetch_dual_cameras(self) -> Tuple[Optional[bytes], Optional[bytes]]:
        """
        Забирает кадры MAIN (/snapshot/main.jpg с фоллбэком на /snapshot.jpg)
        и OPT (/snapshot/opt.jpg, опционально; 404/503 игнорируются) и облегчает под LTE/Tailscale.
        """
        return self._fetch_main_camera(timeout=1.2), self._fetch_opt_camera(timeout=0.9)

    def _refresh_host_state_once(self, include_scan: bool = False) -> None:
        if self._host_state_provider is None:
            return
        try:
            st = self._host_state_provider(include_scan)
            if isinstance(st, dict):
                with self._lock:
                    if isinstance(st.get("wifi_current"), dict):
                        self._host_wifi_current = st["wifi_current"]
                    if isinstance(st.get("wifi_networks"), list):
                        self._host_wifi_networks = st["wifi_networks"]
                    self._host_state_dirty = True
        except Exception:
            pass

    def _host_state_loop(self) -> None:
        tick = 0
        while not self._stop_event.is_set():
            do_scan = (tick == 0) or (tick % 5 == 0)
            self._refresh_host_state_once(include_scan=do_scan)
            tick += 1
            self._stop_event.wait(timeout=4.0)

    def _execute_host_command_async(self, cmd: Dict[str, Any]) -> None:
        cmd_id = str(cmd.get("id", ""))
        raw_path = str(cmd.get("path", "")).strip()
        payload = cmd.get("payload") if isinstance(cmd.get("payload"), dict) else {}
        if self._host_command_handler is None:
            res_item = {"id": cmd_id, "ok": False, "error": "Host command handler not configured", "response": None}
        else:
            try:
                resp = self._host_command_handler(raw_path, payload)
                ok_flag = bool(resp.get("ok", True)) if isinstance(resp, dict) else True
                res_item = {"id": cmd_id, "ok": ok_flag, "status_code": 200 if ok_flag else 400, "response": resp}
                if raw_path == "/host/wifi/scan" and isinstance(resp, dict) and isinstance(resp.get("networks"), list):
                    with self._lock:
                        self._host_wifi_networks = resp["networks"]
                        self._host_state_dirty = True
                else:
                    with self._lock:
                        self._subnet_check_mono = 0.0
                    self._refresh_host_state_once(include_scan=False)
            except Exception as exc:
                res_item = {"id": cmd_id, "ok": False, "error": str(exc), "response": {"ok": False, "error": str(exc)}}

        with self._cmd_lock:
            self._pending_results.append(res_item)
            if len(self._pending_results) > 100:
                self._pending_results = self._pending_results[-100:]
        with self._lock:
            self._commands_executed += 1

    def _execute_drone_command(self, cmd: Dict[str, Any]) -> Dict[str, Any]:
        """Исполняет одну команду от удалённого сервера на бортовом агенте дрона."""
        cmd_id = str(cmd.get("id", ""))
        method = str(cmd.get("method", "POST")).upper().strip() or "POST"
        raw_path = str(cmd.get("path", "")).strip()
        payload = cmd.get("payload")
        timeout = max(1.0, min(20.0, float(cmd.get("timeout", 6.0))))

        if not raw_path or "://" in raw_path or "\r" in raw_path or "\n" in raw_path:
            return {
                "id": cmd_id,
                "ok": False,
                "error": f"Недопустимый путь команды: {raw_path!r}",
                "response": None,
            }

        path = raw_path if raw_path.startswith("/") else f"/{raw_path}"
        headers = {"Accept": "application/json", "Connection": "close"}
        body_bytes: Optional[bytes] = None
        if method not in ("GET", "HEAD"):
            body_bytes = json.dumps(payload if payload is not None else {}, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
            headers["Content-Length"] = str(len(body_bytes))

        conn = http.client.HTTPConnection(self._drone_host, self._drone_port, timeout=timeout)
        try:
            conn.request(method, path, body=body_bytes, headers=headers)
            resp = conn.getresponse()
            status = int(resp.status)
            raw_resp = resp.read().decode("utf-8", errors="replace")
            if 200 <= status < 300:
                parsed_resp: Any
                try:
                    parsed_resp = json.loads(raw_resp) if raw_resp else {"ok": True}
                except json.JSONDecodeError:
                    parsed_resp = {"raw": raw_resp}
                ok_flag = bool(parsed_resp.get("ok", True)) if isinstance(parsed_resp, dict) else True
                return {
                    "id": cmd_id,
                    "ok": ok_flag,
                    "status_code": status,
                    "response": parsed_resp,
                }

            parsed_err: Any
            try:
                parsed_err = json.loads(raw_resp) if raw_resp else {"error": f"HTTP {status}"}
            except json.JSONDecodeError:
                parsed_err = {"error": raw_resp or f"HTTP {status}"}
            return {
                "id": cmd_id,
                "ok": False,
                "status_code": status,
                "error": f"HTTP {status}",
                "response": parsed_err,
            }
        except Exception as exc:
            return {
                "id": cmd_id,
                "ok": False,
                "error": str(exc),
                "response": None,
            }
        finally:
            try:
                conn.close()
            except Exception:
                pass

    # ------------------------------------------------------------------ Remote server push (Keep-Alive, 100% proxy-free)
    def _close_server_conn(self) -> None:
        conn = self._server_conn
        self._server_conn = None
        self._server_conn_key = ("", "", 0)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    def _get_or_open_server_conn(
        self,
        scheme: str,
        host: str,
        port: int,
        timeout: float,
    ) -> Tuple[http.client.HTTPConnection, bool]:
        key = (scheme, host, port)
        if self._server_conn is not None and self._server_conn_key == key and self._server_conn.sock is not None:
            try:
                self._server_conn.sock.settimeout(timeout)
                return self._server_conn, True
            except Exception:
                self._close_server_conn()

        self._close_server_conn()
        if scheme == "https":
            conn: http.client.HTTPConnection = http.client.HTTPSConnection(
                host,
                port,
                timeout=timeout,
                context=SSL_CONTEXT,
            )
        else:
            conn = http.client.HTTPConnection(host, port, timeout=timeout)
        self._server_conn = conn
        self._server_conn_key = key
        return conn, False

    def _push_to_server(self, payload: Dict[str, Any], timeout: float = 4.5) -> Dict[str, Any]:
        """
        Отправляет пакет телеметрии и кадров на {server_url}/api/relay/push напрямую через
        http.client.HTTPConnection / HTTPSConnection с Keep-Alive переиспользованием сокета
        и 100% обходом любых системных VPN/TUN прокси (utun).
        """
        parsed = urlparse(self._server_url)
        scheme = (parsed.scheme or "http").lower()
        host = parsed.hostname or ""
        if not host:
            raise ValueError(f"Некорректный хост сервера: {self._server_url!r}")
        port = parsed.port or (443 if scheme == "https" else 80)
        base_path = parsed.path.rstrip("/")
        push_path = f"{base_path}/api/relay/push"
        push_url = f"{self._server_url}/api/relay/push"

        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "Content-Length": str(len(body)),
            "Accept": "application/json",
            "Connection": "keep-alive",
            "User-Agent": "TechTsundere-UplinkRelay/1.2",
        }
        if self._token:
            headers["X-Relay-Token"] = self._token

        last_exc: Optional[BaseException] = None
        for attempt in range(2):
            conn, was_reused = self._get_or_open_server_conn(scheme, host, port, timeout)
            try:
                conn.request("POST", push_path, body=body, headers=headers)
                resp = conn.getresponse()
                raw_bytes = resp.read()
                status = int(resp.status)
                reason = resp.reason or ""
                resp_headers = resp.headers
                if resp.will_close:
                    self._close_server_conn()
                if status >= 400:
                    raise HTTPError(push_url, status, reason, resp_headers, io.BytesIO(raw_bytes))
                raw = raw_bytes.decode("utf-8", errors="replace")
                if not raw:
                    return {"ok": True, "commands": []}
                data = json.loads(raw)
                return data if isinstance(data, dict) else {"ok": True, "commands": []}
            except HTTPError:
                raise
            except TimeoutError:
                self._close_server_conn()
                raise
            except (
                http.client.CannotSendRequest,
                http.client.HTTPException,
                BrokenPipeError,
                ConnectionError,
                EOFError,
                OSError,
            ) as exc:
                self._close_server_conn()
                last_exc = exc
                if not was_reused or attempt >= 1:
                    raise

        if last_exc is not None:
            raise last_exc
        return {"ok": True, "commands": []}

    # ------------------------------------------------------------------ Main background loop
    def _relay_loop(self) -> None:
        pushes_in_window = 0
        t_fps_window = time.monotonic()
        fetch_pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=3,
            thread_name_prefix="tsundere-uplink-fetch",
        )

        try:
            while not self._stop_event.is_set():
                tick_t0 = time.monotonic()
                target_period = 1.0 / max(1.0, self._target_hz)

                # 1. Параллельный захват /status + /snapshot/main.jpg + /snapshot/opt.jpg с борта (~50-65 мс),
                #    с мгновенной защитой от ухода 10.42.0.1 в CGNAT iPhone на macOS.
                main_jpg: Optional[bytes] = None
                opt_jpg: Optional[bytes] = None
                if self._is_drone_subnet_ready():
                    fut_status = fetch_pool.submit(self._fetch_drone_status, 1.2)
                    fut_main = fetch_pool.submit(self._fetch_main_camera, 1.2)
                    fut_opt = fetch_pool.submit(self._fetch_opt_camera, 0.9)

                    drone_status, drone_reachable, drone_err = fut_status.result()
                    main_jpg = fut_main.result()
                    opt_jpg = fut_opt.result()
                    if not drone_reachable and (main_jpg is not None or opt_jpg is not None):
                        drone_reachable = True
                else:
                    drone_status = None
                    drone_reachable = False
                    drone_err = (
                        f"Wi-Fi Mac ({self._get_macos_wifi_device()}) не подключён к подсети дрона 10.42.0.x"
                    )

                main_b64 = base64.b64encode(main_jpg).decode("ascii") if main_jpg else None
                opt_b64 = base64.b64encode(opt_jpg).decode("ascii") if opt_jpg else None

                with self._cmd_lock:
                    batch_results = list(self._pending_results)
                    batch_count = len(batch_results)

                payload: Dict[str, Any] = {
                    "token": self._token,
                    "drone_host": self._drone_host,
                    "drone_port": self._drone_port,
                    "timestamp": time.time(),
                    "status": drone_status,
                    "main_b64": main_b64,
                    "opt_b64": opt_b64,
                    "cmd_results": batch_results,
                }
                now_m = time.monotonic()
                sending_host_state = False
                with self._lock:
                    if self._host_state_dirty or (now_m - self._last_host_push_mono >= 3.5):
                        if self._host_wifi_current is not None:
                            payload["host_wifi_current"] = self._host_wifi_current
                            sending_host_state = True
                        if self._host_wifi_networks is not None:
                            payload["host_wifi_networks"] = self._host_wifi_networks
                            sending_host_state = True

                # 2. Пушим пакет на удалённый публичный сервер (Keep-Alive) и забираем очередь команд
                executed_now = 0
                push_t0 = time.perf_counter()
                try:
                    resp_data = self._push_to_server(payload, timeout=4.5)
                    rtt_ms = round((time.perf_counter() - push_t0) * 1000.0, 1)

                    # Удаляем подтверждённые результаты команд и сбрасываем флаг dirty только после успешного POST
                    if batch_count > 0:
                        with self._cmd_lock:
                            del self._pending_results[:batch_count]

                    pushes_in_window += 1
                    now_mono = time.monotonic()
                    window_dt = now_mono - t_fps_window

                    with self._lock:
                        if sending_host_state:
                            self._host_state_dirty = False
                            self._last_host_push_mono = now_m
                        self._connected = True
                        self._drone_connected = bool(drone_status is not None)
                        self._last_push_ts = time.time()
                        self._latency_ms = rtt_ms
                        if main_b64 is not None or opt_b64 is not None:
                            self._frames_sent += 1
                        if window_dt >= 1.2:
                            self._push_fps = round(pushes_in_window / window_dt, 1)
                            pushes_in_window = 0
                            t_fps_window = now_mono
                        elif self._push_fps == 0.0 and pushes_in_window >= 2 and window_dt >= 0.12:
                            self._push_fps = round(pushes_in_window / window_dt, 1)
                        self._last_error = (
                            ""
                            if drone_reachable
                            else f"Ожидание бортового агента {self._drone_host}:{self._drone_port} ({drone_err})"
                        )

                    # 3. Выполняем входящие команды от удалённых операторов
                    commands = resp_data.get("commands") if isinstance(resp_data, dict) else None
                    if isinstance(commands, list) and commands:
                        new_results: List[Dict[str, Any]] = []
                        for cmd in commands:
                            if not isinstance(cmd, dict):
                                continue
                            cpath = str(cmd.get("path", "")).strip()
                            if cpath.startswith("/host/"):
                                threading.Thread(
                                    target=self._execute_host_command_async,
                                    args=(cmd,),
                                    daemon=True,
                                ).start()
                                continue
                            res = self._execute_drone_command(cmd)
                            new_results.append(res)
                            executed_now += 1
                        if new_results:
                            with self._cmd_lock:
                                self._pending_results.extend(new_results)
                                # Защита от бесконечного роста буфера при долгом обрыве связи
                                if len(self._pending_results) > 100:
                                    self._pending_results = self._pending_results[-100:]
                            with self._lock:
                                self._commands_executed += executed_now

                except HTTPError as exc:
                    err_detail = f"Server HTTP {exc.code}"
                    try:
                        body_txt = exc.read().decode("utf-8", errors="replace").strip()
                        if body_txt:
                            err_detail = f"{err_detail}: {body_txt[:160]}"
                    except Exception:
                        pass
                    with self._lock:
                        self._connected = False
                        self._drone_connected = bool(drone_status is not None)
                        self._push_fps = 0.0
                        self._last_error = err_detail
                    pushes_in_window = 0
                    t_fps_window = time.monotonic()
                    self._stop_event.wait(timeout=0.8)
                    continue

                except (URLError, http.client.HTTPException, TimeoutError, OSError, ValueError) as exc:
                    self._close_server_conn()
                    with self._lock:
                        self._connected = False
                        self._drone_connected = bool(drone_status is not None)
                        self._push_fps = 0.0
                        self._last_error = f"Ошибка связи с сервером: {exc}"
                    pushes_in_window = 0
                    t_fps_window = time.monotonic()
                    self._stop_event.wait(timeout=0.8)
                    continue

                # 4. Если только что выполнили команды — сразу отправляем ответ на следующем тике без паузы!
                if executed_now > 0:
                    continue

                effective_period = target_period if drone_reachable else max(target_period, 0.15)
                elapsed = time.monotonic() - tick_t0
                sleep_s = max(0.005, effective_period - elapsed)
                self._stop_event.wait(timeout=sleep_s)
        finally:
            self._close_server_conn()
            fetch_pool.shutdown(wait=False)


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Полевой Uplink-ретранслятор Геоскан Пионер Мини 2 (MAIN + OPT видео, телеметрия "
            "и двунаправленные команды полёта/подвеса) -> удалённый публичный сервер."
        )
    )
    parser.add_argument(
        "--server",
        "-s",
        default=os.environ.get("TSUNDERE_SERVER", "http://miwifi-rd04-srv.tail9832cb.ts.net:8080"),
        help="URL удалённого сервера (например, https://miwifi-rd04-srv.tail9832cb.ts.net или http://100.74.154.125:8080)",
    )
    parser.add_argument(
        "--drone-host",
        default=os.environ.get("DRONE_HOST", "10.42.0.1"),
        help="IP бортового агента Пионер Мини 2 (по умолчанию: 10.42.0.1)",
    )
    parser.add_argument(
        "--drone-port",
        type=int,
        default=int(os.environ.get("DRONE_PORT", "8866")),
        help="HTTP-порт бортового агента drone_agent.py (по умолчанию: 8866)",
    )
    parser.add_argument(
        "--token",
        default=os.environ.get("RELAY_TOKEN", ""),
        help="Опциональный токен авторизации ретранслятора (или переменная окружения RELAY_TOKEN)",
    )
    parser.add_argument(
        "--hz",
        type=float,
        default=12.0,
        help="Целевая частота отправки кадров и телеметрии, Гц (по умолчанию: 12.0)",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Не выводить периодическую строку статуса в консоль",
    )
    return parser


def main() -> int:
    args = _build_arg_parser().parse_args()
    client = UplinkRelayClient(default_hz=args.hz)

    stop_requested = threading.Event()

    def _on_signal(signum: int, _frame: Any) -> None:
        print(f"\n[uplink_relay] Получен сигнал {signum}, останавливаю ретранслятор...", flush=True)
        stop_requested.set()

    signal.signal(signal.SIGINT, _on_signal)
    signal.signal(signal.SIGTERM, _on_signal)

    res = client.start(
        server_url=args.server,
        drone_host=args.drone_host,
        drone_port=args.drone_port,
        token=args.token,
        hz=args.hz,
    )
    if not res.get("ok"):
        print(f"[uplink_relay] Ошибка запуска: {res.get('error')}", file=sys.stderr)
        return 1

    print(
        f"[uplink_relay] Запущен мост: дрон http://{args.drone_host}:{args.drone_port} "
        f"<--> сервер {res['server_url']} ({args.hz:.1f} Гц). Нажмите Ctrl+C для выхода.",
        flush=True,
    )

    try:
        while not stop_requested.wait(timeout=2.0):
            if args.quiet:
                continue
            st = client.get_status()
            srv_badge = "ONLINE" if st["connected"] else "OFFLINE"
            drn_badge = "DRONE_OK" if st["drone_connected"] else "NO_DRONE"
            err_part = f" | note: {st['last_error']}" if st["last_error"] else ""
            print(
                f"[uplink_relay] Server={srv_badge} | Drone={drn_badge} | "
                f"FPS={st['push_fps']:.1f} | Frames={st['frames_sent']} | "
                f"Cmds={st['commands_executed']} | RTT={st['latency_ms']:.0f}ms{err_part}",
                flush=True,
            )
    finally:
        client.stop()
        print("[uplink_relay] Ретранслятор остановлен.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
