"""Serve the onboard outbox or download runs from a Windows laptop."""
import argparse
import hashlib
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.request import build_opener, ProxyHandler

RUN = re.compile(r"[0-9]{8}_[0-9]{6}_[0-9]{6}")
FRAME = re.compile(r"frame_[0-9]{3}\.jpg")
OPENER = build_opener(ProxyHandler({}))


def serve(root, host, port):
    root.mkdir(exist_ok=True, parents=True)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/runs":
                runs = sorted(p.name for p in root.iterdir()
                              if RUN.fullmatch(p.name) and (p / "run.json").is_file())
                data = json.dumps(runs).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            parts = self.path.strip("/").split("/")
            if len(parts) != 2 or not RUN.fullmatch(parts[0]):
                self.send_error(404)
                return
            run, filename = parts
            if filename not in ("run.json", "telemetry.csv") and not FRAME.fullmatch(filename):
                self.send_error(404)
                return
            file = root / run / filename
            try:
                source = file.open("rb")
            except FileNotFoundError:
                self.send_error(404)
                return
            with source:
                self.send_response(200)
                self.send_header("Content-Length", str(os.fstat(source.fileno()).st_size))
                self.end_headers()
                shutil.copyfileobj(source, self.wfile)

        def log_message(self, fmt, *args):
            pass

    with ThreadingHTTPServer((host, port), Handler) as server:
        print(f"Outbox: http://{host}:{server.server_port}/runs", flush=True)
        server.serve_forever()


def fetch(url):
    with OPENER.open(url, timeout=3) as reply:
        return reply.read()


def save(path, data):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + ".",
                                         suffix=".part", delete=False) as output:
            temporary = Path(output.name)
            output.write(data)
        for attempt in range(3):
            try:
                temporary.replace(path)
                return
            except PermissionError:
                if attempt == 2:
                    raise
                time.sleep(0.10)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def sync_frames(url, run, local, frames, verified):
    for record in frames:
        name = record["file"]
        if not FRAME.fullmatch(name):
            raise ValueError(f"Invalid frame name in {run}")
        path = local / name
        size = record["bytes"]
        digest = record.get("sha256")
        try:
            info = path.stat()
        except FileNotFoundError:
            pass
        else:
            token = (info.st_size, info.st_mtime_ns, digest)
            if info.st_size == size and (verified.get(path) == token or digest is None
                                         or hashlib.sha256(path.read_bytes()).hexdigest() == digest):
                verified[path] = token
                continue
        data = fetch(f"{url}/{run}/{name}")
        if len(data) != size or not data.startswith(b"\xff\xd8"):
            raise ValueError(f"Incomplete JPEG {run}/{name}")
        if digest is not None and hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"JPEG checksum mismatch {run}/{name}")
        save(path, data)
        info = path.stat()
        verified[path] = (info.st_size, info.st_mtime_ns, digest)
        print(f"Saved {path}", flush=True)


def download_once(url, destination, verified=None, on_capture_complete=None, blocked=None):
    if verified is None:
        verified = {}
    if blocked is None:
        blocked = set()
    runs = json.loads(fetch(f"{url}/runs"))
    latest = None
    for run in runs:
        if not RUN.fullmatch(run):
            continue
        local = destination / run
        raw = fetch(f"{url}/{run}/run.json")
        manifest = json.loads(raw)
        latest = manifest
        try:
            local.mkdir(parents=True, exist_ok=True)
            sync_frames(url, run, local, manifest["frames"], verified)
            metadata = local / "run.json"
            if not metadata.is_file() or metadata.read_bytes() != raw:
                save(metadata, raw)
            if (on_capture_complete is not None and manifest["mode"] == "survey"
                    and manifest.get("capture_complete") and manifest["frames"]):
                on_capture_complete(local)
            log = local / "telemetry.csv"
            if manifest["finished"] and not log.exists():
                save(log, fetch(f"{url}/{run}/telemetry.csv"))
        except PermissionError as exc:
            if run not in blocked:
                print(f"Local file busy for {run}; retrying later: {exc}", flush=True)
                blocked.add(run)
        else:
            blocked.discard(run)
    return latest


def start_stitch(directory):
    script = Path(__file__).with_name("stitch.py").resolve()
    log = directory / "stitch.log"
    with log.open("wb") as output:
        return subprocess.Popen([sys.executable, "-u", str(script), str(directory.resolve())],
                                stdout=output, stderr=subprocess.STDOUT)


def start_detect(directory, detect_cfg, mode="auto"):
    script = Path(__file__).resolve().parent.parent / "ground_station" / "vision" / "detect_mosaic.py"
    if not script.is_file():
        return None
    cmd = [sys.executable, "-u", str(script), str(directory.resolve()), "--mode", mode,
           "--weights", detect_cfg["weights"], "--device", detect_cfg["device"]]
    if detect_cfg.get("camera_profile"):
        cmd.extend(["--camera-profile", str(detect_cfg["camera_profile"])])
    log = directory / "detect.log"
    with log.open("wb") as output:
        return subprocess.Popen(cmd, stdout=output, stderr=subprocess.STDOUT)


def watch(url, destination, once, detect_cfg=None):
    connected = None
    last_sample = None
    last_sample_received = -float("inf")
    next_report = 0.0
    last_stage = None
    verified = {}
    jobs = {}
    detect_jobs = {}
    blocked = set()

    def on_capture_complete(directory):
        if directory in jobs or (directory / "mosaic.jpg").is_file():
            if (detect_cfg and directory not in detect_jobs
                    and not (directory / "detections.json").is_file()
                    and (directory / "mosaic.jpg").is_file()):
                proc = start_detect(directory, detect_cfg, mode="auto")
                if proc is not None:
                    detect_jobs[directory] = proc
                    print(f"Detecting trash (YOLO26x) in {directory.name}", flush=True)
            return
        jobs[directory] = start_stitch(directory)
        print(f"Stitching {directory.name}", flush=True)

    while True:
        try:
            for directory, process in list(jobs.items()):
                if process is not None and (status := process.poll()) is not None:
                    result = directory / ("mosaic.jpg" if status == 0 else "stitch.log")
                    print(f"{'Mosaic saved' if status == 0 else 'Stitching failed'}: {result}", flush=True)
                    jobs[directory] = None
                    if detect_cfg and directory not in detect_jobs:
                        fallback_mode = "mosaic" if status == 0 else "frames"
                        proc = start_detect(directory, detect_cfg, mode=fallback_mode)
                        if proc is not None:
                            detect_jobs[directory] = proc
                            print(f"Detecting trash ({fallback_mode}) in {directory.name}", flush=True)
            for directory, process in list(detect_jobs.items()):
                if process is not None and (status := process.poll()) is not None:
                    result = directory / ("detections.json" if status == 0 else "detect.log")
                    print(f"{'Detections saved' if status == 0 else 'Detection failed'}: {result}", flush=True)
                    detect_jobs[directory] = None
            manifest = download_once(url, destination, verified, on_capture_complete, blocked)
            if connected is not True:
                print("Connected to onboard outbox", flush=True)
            connected = True
            if manifest:
                latest = manifest["latest"]
                batt = latest.get("battery")
                now = time.monotonic()
                stamp = latest.get("time")
                if stamp != last_sample:
                    last_sample = stamp
                    last_sample_received = now
                battery = "нет данных"
                if batt and batt[0] > 0:
                    battery = f"{batt[0]:.2f} V"
                    if batt[1] is not None:
                        battery += f", {batt[1]:.1f} °C"
                stage = (manifest["mode"], manifest["stage"], manifest["finished"])
                if manifest["finished"] or now - last_sample_received > 5:
                    battery += " (последний замер)"
                if now >= next_report and (stage != last_stage or not manifest["finished"]):
                    print(f"[{time.strftime('%H:%M:%S')}] {stage[0]} | {stage[1]} | АКБ {battery}"
                          f" | {latest.get('nav')} | XYZ {latest.get('position')}"
                          f" | кадров {len(manifest['frames'])}", flush=True)
                    last_stage = stage
                    next_report = now + 5.0
        except (URLError, HTTPException, OSError, ValueError, KeyError) as exc:
            if once:
                raise
            if connected is not False:
                print(f"Waiting for board/data: {exc}", flush=True)
            connected = False
        if once:
            return
        time.sleep(0.75)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    server = commands.add_parser("serve")
    server.add_argument("--bind", default="10.42.0.1")
    server.add_argument("--port", type=int, default=8765)
    server.add_argument("--root", type=Path, default=Path(__file__).resolve().parent / "outbox")
    client = commands.add_parser("watch")
    client.add_argument("--url", default="http://10.42.0.1:8765")
    client.add_argument("--dest", type=Path, default=Path("received"))
    client.add_argument("--once", action="store_true")
    client.add_argument("--detect", action="store_true",
                        help="Автоматически запускать detect_mosaic.py (YOLO26x) после сшивки")
    client.add_argument("--weights", default="yolo26x.pt", help="Веса YOLO26x для --detect")
    client.add_argument("--device", default="auto", help="Устройство для --detect (intel:npu, cpu, 0)")
    client.add_argument("--camera-profile", type=Path, help="camera_profile.json для --detect")
    args = parser.parse_args()
    try:
        if args.command == "serve":
            serve(args.root, args.bind, args.port)
        else:
            detect_cfg = (
                {"weights": args.weights, "device": args.device, "camera_profile": args.camera_profile}
                if args.detect else None
            )
            watch(args.url.rstrip("/"), args.dest, args.once, detect_cfg)
    except KeyboardInterrupt:
        pass

