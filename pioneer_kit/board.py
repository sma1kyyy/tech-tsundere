"""Onboard recorder and guarded flight routines for Pioneer-SDK2 0.16.1."""
import contextlib
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
import re
from pathlib import Path
from statistics import median
import signal
import threading
import time

ROOT = Path(__file__).resolve().parent
SPOOL = ROOT / "outbox"
BATTERY_REPORT_SECONDS = 5.0
BATTERY_SWAP_ADVISORY_V = 7.4
WAYPOINT_SPEED_MPS = 0.20
WAYPOINT_MIN_SECONDS = 3
WAYPOINT_SETTLE_SECONDS = 1.0
SURVEY_TOLERANCE_M = 0.10
CAMERA_DOWN_DEG = -80


def name(value):
    return getattr(value, "name", str(value)).split(".")[-1]


def numbers(value, size):
    if value is None or len(value) != size:
        return None
    result = tuple(float(item) for item in value)
    return result if all(math.isfinite(item) for item in result) else None


def write_json(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


class Recorder:
    def __init__(self, drone, directory, mode):
        self.drone = drone
        self.directory = directory
        self.mode = mode
        self.frames = []
        self.finished = False
        self.capture_complete = False
        self.stage = "setup"
        self.last = {}
        self.last_publish = 0.0
        self.last_report = -math.inf
        self.log = (directory / "telemetry.csv").open("w", newline="", encoding="utf-8", buffering=1)
        self.writer = csv.writer(self.log)
        self.writer.writerow(("time", "stage", "v", "temperature_c", "flight_state",
                              "nav", "x", "y", "z", "roll", "pitch", "yaw"))
        self.publish()

    def publish(self):
        write_json(self.directory / "run.json", {
            "mode": self.mode, "stage": self.stage, "finished": self.finished,
            "latest": self.last, "frames": self.frames,
            "capture_complete": self.capture_complete,
        })
        self.last_publish = time.monotonic()

    def sample(self):
        d = self.drone
        raw_battery = d.get_battery_status()
        battery = None
        if raw_battery is not None:
            voltage, temperature = raw_battery
            if voltage is not None and math.isfinite(voltage) and voltage > 0:
                temperature = (temperature if temperature is not None
                               and math.isfinite(temperature) else None)
                battery = (voltage, temperature)
        position = numbers(d.get_local_position_lps(), 3)
        orientation = numbers(d.get_orientation(), 3)
        self.last = {"time": time.time(), "battery": battery, "position": position,
                     "orientation": orientation, "nav": name(d.get_nav_status_lps()),
                     "flight_state": name(d.get_fly_state())}
        self.writer.writerow((self.last["time"], self.stage, *(battery or ("", "")),
                              self.last["flight_state"], self.last["nav"],
                              *(position or ("", "", "")), *(orientation or ("", "", ""))))
        now = time.monotonic()
        if now - self.last_publish >= 0.75:
            self.publish()
        if now - self.last_report >= BATTERY_REPORT_SECONDS:
            print(f"[{time.strftime('%H:%M:%S')}] {self.stage} | АКБ {battery_text(self.last)}"
                  f" | {self.last['flight_state']} | {self.last['nav']} | XYZ {position}"
                  f" | RPY {orientation}", flush=True)
            self.last_report = now
        return self.last

    def photo(self, camera, encode, point_down, target=None, confirm=None):
        filename = f"frame_{len(self.frames) + 1:03}.jpg"
        final = self.directory / filename
        partial = final.with_suffix(".tmp")
        point_down()
        time.sleep(0.65)
        camera.get_cv_frame(timeout=1.0)  # Discard the frame buffered before settling.
        frame = camera.get_cv_frame(timeout=1.0)
        if confirm is not None:
            confirm()
        jpeg = encode(frame)
        partial.write_bytes(jpeg)
        partial.replace(final)
        self.frames.append({"file": filename, "bytes": len(jpeg),
                            "sha256": hashlib.sha256(jpeg).hexdigest(),
                            "target_room_m": target,
                            "position_m": self.last.get("position"), "time": time.time()})
        self.publish()
        print(f"Captured {final.name}", flush=True)


def battery_text(sample):
    battery = sample["battery"]
    if not battery or battery[0] <= 0:
        return "нет данных"
    note = " | низкое напряжение, сменить после посадки" if battery[0] <= BATTERY_SWAP_ADVISORY_V else ""
    temperature = "" if battery[1] is None else f", {battery[1]:.1f} °C"
    return f"{battery[0]:.2f} V{temperature}{note}"


class LocalRTSPCamera:
    def __init__(self, cv2, name):
        self.url = f"rtsp://127.0.0.1:8554/{name}"
        self.capture = cv2.VideoCapture(
            self.url, cv2.CAP_FFMPEG,
            [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 3500, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 1000],
        )
        if not self.capture.isOpened():
            self.stop()
            raise TimeoutError(f"No published MAIN stream at {self.url}")

    def get_cv_frame(self, timeout=1.0):
        ok, frame = self.capture.read()
        if not ok or frame is None:
            raise TimeoutError(f"MAIN RTSP frame not available at {self.url}")
        return frame

    def stop(self):
        self.capture.release()


def camera_diagnostic(camera):
    pipeline = getattr(camera, "pipeline", None)
    if pipeline is None:
        return
    try:
        from gi.repository import Gst
        message = pipeline.get_bus().pop_filtered(Gst.MessageType.ERROR)
        if message is not None:
            error, detail = message.parse_error()
            print(f"MAIN GStreamer: {error}; {detail}", flush=True)
    except Exception as exc:
        print(f"MAIN GStreamer diagnostics unavailable: {exc}", flush=True)


def prepare_camera(stack):
    import cv2
    from pioneer_sdk2 import Camera, CameraType, ServoCamera, ServoPriority

    servo = ServoCamera()

    def point_down():
        if not servo.set_angle(CAMERA_DOWN_DEG, priority=ServoPriority.HIGH):
            raise RuntimeError("Downward camera position was rejected by the servo")

    def encode(frame):
        ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 92])
        if not ok:
            raise RuntimeError("Could not encode the MAIN camera frame")
        return jpg.tobytes()

    point_down()
    print(f"MAIN servo command: {CAMERA_DOWN_DEG} degrees, HIGH priority", flush=True)
    time.sleep(1.0)
    main_name = None
    for attempt in (1, 2):
        with contextlib.ExitStack() as opening:
            camera = Camera(CameraType.MAIN)
            opening.callback(camera.stop)
            main_name = getattr(camera, "name", main_name)
            try:
                frame = camera.get_cv_frame(timeout=8.0)
                encode(frame)
            except TimeoutError:
                print(f"MAIN SDK stream did not return a frame ({attempt}/2)", flush=True)
                camera_diagnostic(camera)
            else:
                stack.enter_context(opening.pop_all())
                print(f"MAIN camera ready (SDK): {frame.shape[1]} x {frame.shape[0]}", flush=True)
                return camera, encode, point_down
        if attempt == 1:
            time.sleep(1)

    if isinstance(main_name, str) and re.fullmatch(r"[A-Za-z0-9_-]+", main_name):
        with contextlib.ExitStack() as opening:
            try:
                camera = LocalRTSPCamera(cv2, main_name)
                opening.callback(camera.stop)
                frame = camera.get_cv_frame()
                encode(frame)
            except (TimeoutError, AttributeError, cv2.error) as exc:
                print(f"MAIN RTSP fallback failed: {exc}", flush=True)
            else:
                stack.enter_context(opening.pop_all())
                print(f"MAIN camera ready (local RTSP): {frame.shape[1]} x {frame.shape[0]}", flush=True)
                return camera, encode, point_down
    raise RuntimeError("MAIN camera unavailable. Check: journalctl -u media-server -b -n 40 --no-pager")


class Flight:
    def __init__(self, rec, emergency, plan):
        self.rec, self.drone = rec, rec.drone
        self.plan, self.emergency = plan, emergency
        self.home = self.yaw = None
        self.deadline = math.inf
        self.takeoff_requested = False

    def check(self, airborne=False):
        if self.emergency.is_set() or time.monotonic() > self.deadline:
            raise RuntimeError("Autopilot event or time limit")
        s = self.rec.sample()
        if s["nav"] != "OK" or s["position"] is None:
            raise RuntimeError("Positioning unavailable")
        if not s["battery"] or s["battery"][0] <= 0:
            raise RuntimeError("Battery telemetry unavailable")
        if airborne and s["flight_state"] != "IN_SKY":
            raise RuntimeError("Flight state is not IN_SKY")
        if self.home is not None and not (self.rec.stage == "takeoff" and getattr(self, "nav_system", "") == "OPT"):
            dx, dy, z = (s["position"][i] - self.home[i] for i in range(3))
            c, sine, direction = self.plan["rotation"]
            x, y = c*dx + sine*dy, direction*(-sine*dx + c*dy)
            inside = abs(x) <= self.plan["max_x"] and abs(y) <= self.plan["max_y"]
            if self.rec.stage == "takeoff" and math.hypot(dx, dy) > self.plan["position_reserve_m"]:
                raise RuntimeError("Takeoff drift exceeded the reserved margin")
            if not inside:
                raise RuntimeError(f"Exceeded horizontal bounds: SDK dX={dx:.2f}, dY={dy:.2f} m")
            limit = self.plan["max_z"]
            if not -0.3 <= z <= limit:
                raise RuntimeError(f"Exceeded altitude bounds: Z={z:.2f} m, guard={limit:.2f} m")
        return s

    def preflight(self):
        self.nav_system = name(self.drone.get_nav_system(update=True))
        if self.nav_system not in ("OPT", "LPS"):
            raise RuntimeError("Select local or optical navigation first")
        self.rec.stage = "preflight"
        samples = []
        for _ in range(6):
            s = self.check()
            if s["flight_state"] != "ON_LAND":
                raise RuntimeError("Autopilot does not report ON_LAND")
            samples.append(s["position"])
            time.sleep(0.20)
        if max(math.dist(p, samples[0]) for p in samples) > 0.10:
            raise RuntimeError("Unstable position before flight")
        yaw = self.drone.get_local_yaw_lps()
        if yaw is None or not math.isfinite(float(yaw)):
            raise RuntimeError("No local yaw")
        self.home = tuple(median(axis) for axis in zip(*samples))
        self.yaw = float(yaw)
        print(f"Ready. Origin {self.home}, yaw {self.yaw}", flush=True)

    def at_waypoint(self, sample, target, tolerance):
        velocity = numbers(self.drone.get_local_velocity_lps(), 3)
        yaw = self.drone.get_local_yaw_lps()
        yaw_ok = yaw is not None and abs((float(yaw) - self.yaw + 180) % 360 - 180) <= 8
        return (math.dist(sample["position"], target) <= tolerance and velocity is not None
                and math.hypot(*velocity) <= 0.12 and yaw_ok)

    def confirm_photo(self, target, tolerance):
        if not self.at_waypoint(self.check(airborne=True), target, tolerance):
            raise RuntimeError("Waypoint moved outside capture tolerance")

    def goto(self, dx, dy, height, tolerance=0.18):
        origin = self.home
        target = (origin[0] + dx, origin[1] + dy, origin[2] + height)
        distance = math.dist(self.check(airborne=True)["position"], target)
        duration = max(WAYPOINT_MIN_SECONDS, math.ceil(distance / WAYPOINT_SPEED_MPS))
        print(f"Waypoint SDK XYZ {target[0]:.2f}, {target[1]:.2f}, {target[2]:.2f}; "
              f"travel time {duration} s", flush=True)
        started = time.monotonic()
        if self.drone.go_to_local_point(*target, yaw=self.yaw, time=duration) is False:
            raise RuntimeError("Waypoint rejected")
        travel_until = started + duration
        deadline = travel_until + 8
        stable_since = None
        s = self.rec.last
        while time.monotonic() < deadline:
            s = self.check(airborne=True)
            now = time.monotonic()
            if now >= travel_until and self.at_waypoint(s, target, tolerance):
                if stable_since is None:
                    stable_since = now
                if now - stable_since >= WAYPOINT_SETTLE_SECONDS:
                    return target
            else:
                stable_since = None
            time.sleep(0.15)
        raise TimeoutError(f"Drone did not stabilize at {target}; last SDK XYZ {s['position']}")

    def send_without_wait(self, command):
        # SDK 0.16.1 otherwise waits indefinitely for TAKEOFF_COMPLETE/COPTER_LANDED.
        previous = self.drone.wait_callback
        self.drone.wait_callback = False
        try:
            return command()
        finally:
            self.drone.wait_callback = previous

    def takeoff(self):
        if not self.drone.arm(timeout=5, retries=0):
            raise RuntimeError("Arm not confirmed")
        deadline = time.monotonic() + 1
        while self.check()["flight_state"] != "ARMED":
            if time.monotonic() >= deadline:
                raise RuntimeError("Autopilot did not report ARMED")
            time.sleep(0.05)
        self.takeoff_requested = True
        if not self.send_without_wait(self.drone.takeoff):
            raise RuntimeError("Takeoff command not accepted")
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if self.check()["flight_state"] == "IN_SKY":
                return
            time.sleep(0.15)
        raise TimeoutError("Takeoff not confirmed within 10 seconds")

    def land(self):
        state = name(self.drone.get_fly_state())
        if self.takeoff_requested or state == "IN_SKY":
            print("LAND requested", flush=True)
            if not self.send_without_wait(self.drone.land):
                raise RuntimeError("Landing command not accepted by the SDK")
        elif state in ("ON_LAND", "ARMED"):
            # No takeoff has been requested. Cancel a pending or completed ARM.
            if not self.drone.disarm():
                raise RuntimeError("Ground disarm command not accepted by the SDK")
        else:
            raise RuntimeError(f"Unknown flight state {state}; inspect the aircraft")
        self.rec.stage = "landing"
        self.rec.publish()
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if name(self.drone.get_fly_state()) == "ON_LAND":
                print("ON_LAND confirmed", flush=True)
                return
            time.sleep(0.20)
        raise TimeoutError("Landing was requested, but SDK did not confirm ON_LAND")

    def run(self, camera):
        self.preflight()
        self.deadline = time.monotonic() + 150
        previous = signal.getsignal(signal.SIGINT)

        def interrupt(signum, frame):
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            # SDK methods may consume KeyboardInterrupt; check() also sees this flag.
            self.emergency.set()
            raise KeyboardInterrupt

        try:
            signal.signal(signal.SIGINT, interrupt)
            self.rec.stage = "takeoff"
            self.rec.publish()
            self.takeoff()
            if getattr(self, "nav_system", "") == "OPT":
                # Pioneer Mini 2 zeroes OPT local XY on arm/takeoff; re-anchor XY after IN_SKY.
                time.sleep(0.5)
                air = self.check(airborne=True)
                self.home = (air["position"][0], air["position"][1], self.home[2])
                print(f"OPT origin re-locked after takeoff: {self.home}", flush=True)
            for index, (x, y, dx, dy) in enumerate(self.plan["points"], 1):
                self.rec.stage = f"point_{index:03}"
                print(self.rec.stage, f"room {x:+.2f}, {y:+.2f}", flush=True)
                target = self.goto(dx, dy, self.plan["height_m"], tolerance=SURVEY_TOLERANCE_M)
                self.rec.photo(*camera, target=(x, y, self.plan["height_m"]),
                               confirm=lambda: self.confirm_photo(target, SURVEY_TOLERANCE_M))
                self.check(airborne=True)
            self.rec.stage = "capture_complete"
            self.rec.capture_complete = True
            self.rec.publish()
            if len(self.plan["points"]) > 1:
                self.rec.stage = "return_center"
                self.goto(0, 0, self.plan["height_m"], tolerance=SURVEY_TOLERANCE_M)
        finally:
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            try:
                self.land()
            finally:
                signal.signal(signal.SIGINT, previous)


def run_onboard(plan=None):
    """Take a single photo on the ground, or execute a validated flight plan."""
    import fcntl
    from pioneer_sdk2 import Event, Pioneer

    SPOOL.mkdir(exist_ok=True)
    with contextlib.ExitStack() as stack:
        lock = stack.enter_context((ROOT / ".hardware.lock").open("a"))
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Another onboard camera or flight command is active") from exc
        directory = SPOOL / datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
        directory.mkdir()
        drone = Pioneer(tcp="127.0.0.1:20556", wait_callback=True, safety_command=True)
        stack.callback(drone.close_connection)
        rec = Recorder(drone, directory, "ground" if plan is None else "survey")
        stack.callback(rec.log.close)
        print("Run:", directory.name, flush=True)
        try:
            emergency = threading.Event()
            if plan is not None:
                for event in (Event.LOW_VOLTAGE1, Event.LOW_VOLTAGE2, Event.LOW_CHARGE, Event.SHOCK):
                    drone.subscribe(lambda *_args, **_kwargs: emergency.set(), event)
            if rec.sample()["flight_state"] != "ON_LAND":
                raise RuntimeError("Camera setup requires ON_LAND")
            camera = prepare_camera(stack)
            if plan is None:
                rec.stage = "ground"
                rec.sample()
                rec.photo(*camera)
            else:
                Flight(rec, emergency, plan).run(camera)
        except BaseException as exc:
            rec.stage = f"stopped: {str(exc) or type(exc).__name__}"
            raise
        else:
            rec.stage = "complete"
        finally:
            rec.finished = True
            rec.publish()
