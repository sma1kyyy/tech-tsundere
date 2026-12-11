"""
Двухрежимный отказоустойчивый контроллер исследования территории по зрению + 3D-модель.
Команда «Цундере» — tech-tsundere.

Архитектура «Борт прежде всего» (устойчива к плохой связи и полному обрыву Wi-Fi):
1. РЕЖИМ ONBOARD (реальный БПЛА с onboard_vision_explore=True):
   - Станция заливает конфигурацию облёта на борт (POST /explore/start).
   - Весь контур полёта, детекции сетки по MAIN, разворотов у стен, съёмки OPT и сборки
     3D-модели работает АВТОНОМНО НА БОРТУ (RK3576) — даже при ПОЛНОМ обрыве Wi-Fi!
   - Пока связь есть: станция показывает живые потоки камер и живую 3D-карту с борта.
   - При обрыве Wi-Fi: станция переходит в link_state="link_lost_onboard_flying", не прерывает
     полёт и ждёт восстановления канала.
   - При восстановлении связи: автоматически докачивает весь вылет с проверкой SHA-256
     (cage_3d.obj/mtl/ply/json, floor_mosaic.jpg, wall_*.jpg, opt_key_*.jpg, frames_telemetry.json)
     и при наличии сильной локальной YOLO на станции прогоняет финальное доуточнение находок
     с компенсацией крена/тангажа и отсечением ложных целей за пределами сетки!
2. РЕЖИМ GROUND / SIMULATOR (3D-симулятор или борт без /explore/start):
   - Выполняет ту же высокоточную логику (1D-RANSAC 4 стены, компенсация roll/pitch,
     дообследование внутренних frontier-зон, фильтр за сеткой, экспорт OBJ/MTL/PLY + SHA-256).
"""

from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import cv2

from ground_station.mapping.cage_3d_builder import (
    Cage3DMapper,
    project_opt_pixel_to_floor,
)
from ground_station.vision.forward_net_scanner import ForwardNetScanner


def _wrap_deg(deg: float) -> float:
    d = ((float(deg) + 180.0) % 360.0) - 180.0
    return 180.0 if d == -180.0 else d


def _angle_diff(target: float, current: float) -> float:
    return _wrap_deg(float(target) - float(current))


def verify_run_sha256(run_dir: Path) -> Tuple[bool, int, int]:
    """Проверяет целостность всех файлов вылета по manifest_sha256.json -> (all_ok, verified, total)."""
    mpath = run_dir / "manifest_sha256.json"
    if not mpath.is_file():
        return False, 0, 0
    try:
        doc = json.loads(mpath.read_text(encoding="utf-8"))
        files = doc.get("files") or {}
    except Exception:
        return False, 0, 0
    if not files:
        return False, 0, 0
    ok_cnt = 0
    for rel, exp_hash in files.items():
        fp = (run_dir / rel).resolve()
        if run_dir.resolve() not in fp.parents or not fp.is_file():
            continue
        if hashlib.sha256(fp.read_bytes()).hexdigest() == str(exp_hash):
            ok_cnt += 1
    return (ok_cnt == len(files)), ok_cnt, len(files)


class VisionExplorer:
    """
    Высокоуровневый контроллер автономного исследования по зрению:
    - На реальном дроне делегирует автономный полёт НА БОРТ (Zero-Wi-Fi), отслеживает связь
      и синхронизирует 3D-модель с SHA-256 после посадки/переподключения.
    - В симуляторе исполняет полностью идентичную логику с точностью до сантиметров.
    """

    def __init__(self, bridge: Any, received_dir: Path) -> None:
        self.bridge = bridge
        self.received_dir = Path(received_dir)
        self._lock = threading.Lock()
        self._stop_ev = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self.active: bool = False
        self.execution_mode: str = "idle"  # idle | onboard | ground_sim | ground_guided
        self.link_state: str = "standby"   # standby | online | link_lost_onboard_flying | reconnected_syncing | synced_verified
        self.link_drops_survived: int = 0
        self.sha256_verified: bool = False
        self.stage: str = "idle"
        self.phase_detail: str = ""
        self.legs_done: int = 0
        self.max_legs: int = 5
        self.turns_done: int = 0
        self.last_error: str = ""
        self.last_run_id: str = ""
        self.last_export: Optional[Dict[str, Any]] = None
        self.last_scan: Dict[str, Any] = {}
        self._onboard_status_cache: Optional[Dict[str, Any]] = None
        self._onboard_scene3d_cache: Optional[Dict[str, Any]] = None
        self.logs: deque[str] = deque(maxlen=80)

        self.scanner = ForwardNetScanner(stop_dist_m=0.82, turn_zone_m=1.08)
        self.mapper = Cage3DMapper()

    def _log(self, msg: str) -> None:
        line = f"[{time.strftime('%H:%M:%S')}] [VISION-AUTO] {msg}"
        with self._lock:
            self.logs.append(line)

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            mode = self.execution_mode
            ob = dict(self._onboard_status_cache) if isinstance(self._onboard_status_cache, dict) else None
            if mode == "onboard" and ob:
                cage = ob.get("cage") or self.mapper.get_cage_estimate()
                last_scan = ob.get("last_scan") or dict(self.last_scan)
            else:
                cage = self.mapper.get_cage_estimate()
                last_scan = dict(self.last_scan)
            return {
                "ok": True,
                "active": self.active,
                "execution_mode": mode,
                "autonomous_onboard": mode == "onboard",
                "link_state": self.link_state,
                "link_drops_survived": self.link_drops_survived,
                "sha256_verified": self.sha256_verified,
                "stage": self.stage,
                "phase_detail": self.phase_detail,
                "legs_done": self.legs_done,
                "max_legs": self.max_legs,
                "turns_done": self.turns_done,
                "last_error": self.last_error,
                "last_run_id": self.last_run_id,
                "last_scan": last_scan,
                "cage": cage,
                "has_3d_export": self.last_export is not None,
                "export_files": (self.last_export or {}).get("files", {}),
                "logs": list(self.logs)[-30:],
            }

    def get_scene3d(self) -> Dict[str, Any]:
        with self._lock:
            mode = self.execution_mode
            ob_sc = dict(self._onboard_scene3d_cache) if isinstance(self._onboard_scene3d_cache, dict) else None
            rid = self.last_run_id
            exp = self.last_export
            stage = self.stage
            active = self.active
            link_st = self.link_state

        # Если есть синхронизированный экспорт на диске — отдаём его (он уже с доуточнённым YOLO)
        if rid and (self.received_dir / rid / "cage_3d.json").is_file() and not active:
            try:
                doc = json.loads((self.received_dir / rid / "cage_3d.json").read_text(encoding="utf-8"))
                doc["explorer_stage"] = stage
                doc["explorer_active"] = active
                doc["execution_mode"] = mode
                doc["link_state"] = link_st
                return doc
            except Exception:
                pass

        if mode == "onboard" and ob_sc:
            ob_sc["explorer_stage"] = stage
            ob_sc["explorer_active"] = active
            ob_sc["execution_mode"] = mode
            ob_sc["link_state"] = link_st
            return ob_sc

        payload = self.mapper.get_scene3d_payload(run_id=rid or "EXPLORE_LIVE")
        if exp and "files" in exp:
            payload["files"] = exp["files"]
        payload["explorer_stage"] = stage
        payload["explorer_active"] = active
        payload["execution_mode"] = mode
        payload["link_state"] = link_st
        return payload

    def start(
        self,
        *,
        altitude_m: float = 1.50,
        stop_dist_m: float = 0.82,
        step_m: float = 0.28,
        max_legs: int = 5,
        target_coverage_pct: float = 88.0,
        min_battery_v: float = 7.46,
        turn_direction: str = "auto",
        return_to_center: bool = True,
        gimbal_deg: float = 10.0,
        prefer_onboard: bool = True,
        vision_weights: str = "",
        yolo_conf: float = 0.30,
        is_simulator_override: Optional[bool] = None,
    ) -> Dict[str, Any]:
        with self._lock:
            if self.active:
                return {"ok": False, "error": "Автономное исследование по зрению уже выполняется."}

        cfg = {
            "altitude_m": max(0.90, min(2.00, float(altitude_m))),
            "stop_dist_m": max(0.55, min(1.35, float(stop_dist_m))),
            "step_m": max(0.18, min(0.35, float(step_m))),
            "max_legs": max(1, min(12, int(max_legs))),
            "target_coverage_pct": max(30.0, min(100.0, float(target_coverage_pct))),
            "min_battery_v": max(7.35, min(7.90, float(min_battery_v))),
            "turn_direction": str(turn_direction or "auto").lower(),
            "return_to_center": bool(return_to_center),
            "gimbal_deg": max(-10.0, min(20.0, float(gimbal_deg))),
            "vision_weights": str(vision_weights or "").strip(),
            "yolo_conf": max(0.10, min(0.90, float(yolo_conf))),
        }
        if is_simulator_override is not None:
            cfg["is_simulator"] = bool(is_simulator_override)

        # 1. Проверяем, подключён ли реальный борт с поддержкой Zero-Wi-Fi автономного /explore/start
        use_onboard = False
        if prefer_onboard and not bool(getattr(self.bridge, "sim_enabled", False)):
            try:
                st_board = self.bridge.agent_get_json("/status", timeout=2.0)
                if isinstance(st_board, dict) and st_board.get("onboard_vision_explore") is True:
                    use_onboard = True
            except Exception:
                use_onboard = False

        if use_onboard:
            launch = self.bridge.agent_post_json("/explore/start", cfg, timeout=6.0)
            if not launch.get("ok"):
                return {"ok": False, "error": str(launch.get("error") or "Борт отклонил /explore/start")}

            with self._lock:
                self._stop_ev.clear()
                self.active = True
                self.execution_mode = "onboard"
                self.link_state = "online"
                self.link_drops_survived = 0
                self.sha256_verified = False
                self.stage = "onboard_starting"
                self.phase_detail = "Конфигурация залита на борт — автономный полёт (устойчив к обрыву Wi-Fi)"
                self.legs_done = 0
                self.max_legs = cfg["max_legs"]
                self.turns_done = 0
                self.last_error = ""
                self.last_export = None
                self._onboard_status_cache = None
                self._onboard_scene3d_cache = None
                self.logs.clear()
            self._log("Конфигурация залита на борт (/explore/start) -> дрон летит автономно даже при потере Wi-Fi!")
            self._thread = threading.Thread(
                target=self._supervise_onboard_worker,
                args=(cfg,),
                name="vision-explorer-onboard-sup",
                daemon=True,
            )
            self._thread.start()
            return {"ok": True, "started": True, "execution_mode": "onboard", "autonomous_onboard": True, "config": cfg}

        # 2. Режим 3D-симулятора или наземного контура
        with self._lock:
            self._stop_ev.clear()
            self.active = True
            self.execution_mode = "ground_sim" if getattr(self.bridge, "sim_enabled", False) else "ground_guided"
            self.link_state = "online"
            self.link_drops_survived = 0
            self.sha256_verified = False
            self.stage = "starting"
            self.phase_detail = "Подготовка камер и YOLO"
            self.legs_done = 0
            self.max_legs = cfg["max_legs"]
            self.turns_done = 0
            self.last_error = ""
            self.last_export = None
            self.last_scan = {}
            self._onboard_status_cache = None
            self._onboard_scene3d_cache = None
            self.logs.clear()
            self.scanner = ForwardNetScanner(
                stop_dist_m=cfg["stop_dist_m"],
                turn_zone_m=cfg["stop_dist_m"] + 0.26,
            )
            self.mapper = Cage3DMapper()

        self._thread = threading.Thread(
            target=self._run_ground_worker,
            args=(cfg,),
            name="vision-explorer-ground",
            daemon=True,
        )
        self._thread.start()
        return {"ok": True, "started": True, "execution_mode": self.execution_mode, "autonomous_onboard": False, "config": cfg}

    def stop(self) -> Dict[str, Any]:
        self._stop_ev.set()
        self._log("Команда СТОП -> мягкая посадка.")
        try:
            if self.execution_mode == "onboard":
                self.bridge.agent_post_json("/explore/stop", {}, timeout=3.0)
            else:
                self.bridge.command_drone("/mission/stop", {})
        except Exception:
            pass
        return {"ok": True, "stopping": True}

    # ------------------------------------------------------------------ Mode 1: Onboard Supervisor + Link-Drop Resilience
    def _supervise_onboard_worker(self, cfg: Dict[str, Any]) -> None:
        was_offline = False
        saw_active = False
        t0 = time.monotonic()

        try:
            while time.monotonic() - t0 < 300.0:
                try:
                    ob_st = self.bridge.agent_get_json("/explore/status", timeout=1.8)
                    ob_sc = self.bridge.agent_get_json("/explore/scene3d", timeout=1.8)
                except Exception:
                    if not was_offline:
                        was_offline = True
                        with self._lock:
                            self.link_drops_survived += 1
                            self.link_state = "link_lost_onboard_flying"
                            self.phase_detail = "Связь Wi-Fi потеряна — дрон автономно продолжает полёт и 3D-съёмку на борту!"
                        self._log("ОБРЫВ СВЯЗИ Wi-Fi! Бортовой контур продолжает автономный полёт без станции — жду переподключения...")
                    time.sleep(0.8)
                    continue

                if was_offline:
                    was_offline = False
                    with self._lock:
                        self.link_state = "online"
                    self._log("Связь с бортом восстановлена! Синхронизирую состояние и телеметрию...")

                with self._lock:
                    self._onboard_status_cache = ob_st
                    self._onboard_scene3d_cache = ob_sc
                    self.stage = str(ob_st.get("stage") or self.stage)
                    self.phase_detail = str(ob_st.get("phase_detail") or f"Борт автономно: {self.stage}")
                    self.legs_done = int(ob_st.get("legs_done") or 0)
                    self.turns_done = int(ob_st.get("turns_done") or 0)
                    self.last_scan = dict(ob_st.get("last_scan") or {})
                    if ob_st.get("last_run_id"):
                        self.last_run_id = str(ob_st["last_run_id"])
                    if ob_st.get("last_error"):
                        self.last_error = str(ob_st["last_error"])

                if ob_st.get("active"):
                    saw_active = True

                # Борт завершил автономный полёт и экспорт в outbox -> докачиваем всё с проверкой SHA-256!
                if not ob_st.get("active") and (saw_active or self.stage in ("complete", "stopped", "error") or (time.monotonic() - t0 > 3.0)):
                    rid = str(ob_st.get("last_run_id") or self.last_run_id or "").strip()
                    if rid:
                        with self._lock:
                            self.link_state = "reconnected_syncing"
                            self.stage = "syncing_sha256"
                            self.phase_detail = f"Загрузка 3D-модели {rid} с борта (SHA-256)..."
                        self._log(f"Борт завершил полёт ({ob_st.get('stage')}). Качаю {rid} с проверкой SHA-256...")

                        run_dir = self.received_dir / rid
                        verified_ok = False
                        v_cnt, v_tot = 0, 0
                        for _attempt in range(4):
                            self.bridge.sync_outbox_once(only_run_id=rid)
                            verified_ok, v_cnt, v_tot = verify_run_sha256(run_dir)
                            if verified_ok:
                                break
                            time.sleep(0.5)

                        # Опциональное постобрабатывающее доуточнение локальной YOLO станции по opt_key_*.jpg
                        if run_dir.is_dir():
                            self._refine_synced_run_if_needed(run_dir, cfg)
                            verified_ok, v_cnt, v_tot = verify_run_sha256(run_dir)

                        c3d = run_dir / "cage_3d.json"
                        exp_doc = json.loads(c3d.read_text(encoding="utf-8")) if c3d.is_file() else None
                        with self._lock:
                            self.sha256_verified = verified_ok
                            self.last_export = exp_doc
                            self.link_state = "synced_verified" if verified_ok else "online"
                            self.stage = str(ob_st.get("stage") or "complete")
                            self.phase_detail = (
                                f"Синхронизировано: {rid} (SHA-256 {v_cnt}/{v_tot} ✓)"
                                if verified_ok
                                else f"Синхронизировано: {rid}"
                            )
                        self._log(f"Вылет {rid} полностью синхронизирован (SHA-256: {v_cnt}/{v_tot} {'OK' if verified_ok else 'PARTIAL'}).")
                    break

                time.sleep(0.55)
        finally:
            with self._lock:
                self.active = False

    def _refine_synced_run_if_needed(self, run_dir: Path, cfg: Dict[str, Any]) -> None:
        """
        Если на борту не было весов YOLO, но были сохранены ключевые кадры opt_key_*.jpg + frames_telemetry.json,
        станция после докачки прогоняет по ним локальную оффлайн-модель YOLO с компенсацией крена/тангажа
        и обновляет detections.json + cage_3d.obj + cage_3d.ply + manifest_sha256.json!
        """
        ft_path = run_dir / "frames_telemetry.json"
        c3_path = run_dir / "cage_3d.json"
        if not ft_path.is_file() or not c3_path.is_file():
            return
        try:
            c3 = json.loads(c3_path.read_text(encoding="utf-8"))
            if c3.get("trash_items"):
                return  # На борту уже были детекции YOLO
            ft = json.loads(ft_path.read_text(encoding="utf-8"))
            kframes = ft.get("keyframes") or []
            if not kframes or not getattr(self.bridge, "yolo_enabled", False):
                return
            # Не запускаем тяжёлый инференс, если веса отсутствуют локально
            w_src, _ = self.bridge._resolve_model_source(self.bridge.yolo_weights, self.bridge.yolo_device)
            if not Path(w_src).exists():
                return
        except Exception:
            return

        try:
            self._log(f"Постобработка {len(kframes)} бортовых кадров OPT локальной YOLO станции...")
            mapper = Cage3DMapper(enable_floor_canvas=False)
            b = c3.get("cage_bounds_m") or {}
            # Восстанавливаем обнаруженные стены и траекторию из бортового cage_3d.json
            for wp in c3.get("wall_points") or []:
                mapper.wall_points.append(wp)
                wn = wp.get("wall")
                if wn in mapper._wall_bins:
                    coord = wp["y"] if wn in ("north", "south") else wp["x"]
                    mapper._wall_bins[wn].append((float(coord), float(wp.get("conf") or 0.7)))
            for tp in c3.get("trajectory") or []:
                mapper.trajectory.append(tp)

            found = 0
            for kf in kframes:
                img_p = run_dir / str(kf.get("file") or "")
                if not img_p.is_file():
                    continue
                bgr = cv2.imread(str(img_p))
                if bgr is None:
                    continue
                dets, _ms = self.bridge._predict_single_frame(bgr, "opt")
                oh, ow = bgr.shape[:2]
                for d in dets:
                    cls_name = str(d.get("class") or "trash")
                    if cls_name.lower() in ("legs", "person", "foot", "shoe"):
                        continue
                    x1, y1, x2, y2 = d["bbox"]
                    pt = project_opt_pixel_to_floor(
                        0.5 * (x1 + x2),
                        0.5 * (y1 + y2),
                        ow,
                        oh,
                        fwd_m=float(kf.get("fwd_m", 0.0)),
                        right_m=float(kf.get("right_m", 0.0)),
                        z_m=float(kf.get("z_m", 1.5)),
                        yaw_deg=float(kf.get("yaw_deg", 0.0)),
                        roll_deg=float(kf.get("roll_deg", 0.0)),
                        pitch_deg=float(kf.get("pitch_deg", 0.0)),
                    )
                    if pt is None:
                        continue
                    crop = bgr[max(0, y1 - 12) : min(oh, y2 + 12), max(0, x1 - 12) : min(ow, x2 + 12)]
                    mapper.add_trash_observation(
                        cls_name=cls_name,
                        x_m=pt[0],
                        y_m=pt[1],
                        conf=float(d.get("conf") or 0.5),
                        crop_bgr=crop,
                        source="ground_yolo_refined",
                    )
                    found += 1

            if found > 0:
                inside, outside = mapper.get_filtered_trash_items(cage_bounds=b or None)
                c3["trash_items"] = inside
                c3["outside_cage_items"] = outside
                c3["trash_count"] = len(inside)
                c3_path.write_text(json.dumps(c3, ensure_ascii=False, indent=2), encoding="utf-8")
                crops_dir = run_dir / "crops"
                crops_dir.mkdir(exist_ok=True)
                for it in inside:
                    ci = mapper._trash_crops.get(int(it["id"]))
                    if ci is not None and ci.size > 0:
                        cv2.imwrite(str(crops_dir / f"item_{int(it['id']):03d}.jpg"), ci)
                # Пересобираем detections.json и manifest_sha256.json
                det_path = run_dir / "detections.json"
                det_doc = json.loads(det_path.read_text(encoding="utf-8")) if det_path.is_file() else {}
                det_doc["items"] = inside
                det_doc["total_objects"] = len(inside)
                det_doc["filtered_outside_cage"] = len(outside)
                det_path.write_text(json.dumps(det_doc, ensure_ascii=False, indent=2), encoding="utf-8")
                checksums = {
                    p.relative_to(run_dir).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in sorted(run_dir.rglob("*"))
                    if p.is_file() and p.name != "manifest_sha256.json"
                }
                (run_dir / "manifest_sha256.json").write_text(
                    json.dumps({"run_id": run_dir.name, "files": checksums}, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                self._log(f"Локальная YOLO доуточнила карту: {len(inside)} объектов внутри клетки (отсеяно за сеткой: {len(outside)}).")
        except Exception as exc:
            self._log(f"Постобработка YOLO пропущена: {exc}")

    # ------------------------------------------------------------------ Mode 2: Ground / Simulator High-Precision Loop
    def _get_live_frames_and_dets(self) -> Tuple[Any, Any, List[Dict[str, Any]], List[Dict[str, Any]], bool]:
        is_sim = bool(getattr(self.bridge, "sim_enabled", False))
        with self.bridge._frame_lock:
            main_bgr = self.bridge._raw_main_bgr.copy() if self.bridge._raw_main_bgr is not None else None
            opt_bgr = self.bridge._raw_opt_bgr.copy() if self.bridge._raw_opt_bgr is not None else None
            dets_main = list(self.bridge._detections_main)
            dets_opt = list(self.bridge._detections_opt)
            if is_sim and not dets_opt and self.bridge._sim_opt_dets:
                dets_opt = list(self.bridge._sim_opt_dets)
            if is_sim and not dets_main and self.bridge._sim_main_dets:
                dets_main = list(self.bridge._sim_main_dets)
        if is_sim and (main_bgr is None or opt_bgr is None):
            main_bgr, dets_main = self.bridge.sim.render_main_frame()
            opt_bgr, dets_opt = self.bridge.sim.render_opt_frame()
        return main_bgr, opt_bgr, dets_main, dets_opt, is_sim

    def _get_pose(self) -> Tuple[Optional[Dict[str, Any]], float, float, float, float, float, float]:
        st = self.bridge._fast_cached_drone_status()
        if not isinstance(st, dict):
            return None, 0.0, 0.0, 0.03, 0.0, 0.0, 0.0
        np_ = st.get("nose_position")
        if isinstance(np_, (list, tuple)) and len(np_) >= 3:
            fwd_m, right_m, z_m = float(np_[0]), float(np_[1]), float(np_[2])
        else:
            rp = st.get("rel_position") or st.get("position") or [0.0, 0.0, 0.03]
            fwd_m = float(rp[0])
            right_m = -float(rp[1])
            z_m = float(rp[2])
        dist_m = st.get("dist_m")
        if isinstance(dist_m, (int, float)) and 0.05 < float(dist_m) < 3.5:
            z_m = float(dist_m)
        yaw_deg = float(st.get("yaw_deg") or 0.0)
        ori = st.get("orientation")
        roll_deg = float(ori[0]) if isinstance(ori, (list, tuple)) and len(ori) >= 2 else 0.0
        pitch_deg = float(ori[1]) if isinstance(ori, (list, tuple)) and len(ori) >= 2 else 0.0
        return st, fwd_m, right_m, z_m, yaw_deg, roll_deg, pitch_deg

    def _ingest_sensor_tick(self, *, blend_opt: bool = True) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]], Tuple[float, float, float, float]]:
        st, fwd_m, right_m, z_m, yaw_deg, roll_deg, pitch_deg = self._get_pose()
        main_bgr, opt_bgr, dets_main, dets_opt, is_sim = self._get_live_frames_and_dets()

        self.mapper.record_pose(fwd_m, right_m, z_m, yaw_deg, stage=self.stage, roll_deg=roll_deg, pitch_deg=pitch_deg)

        gimbal_deg = float((st or {}).get("gimbal_deg") if (st or {}).get("gimbal_deg") is not None else 10.0)
        tel_hint = (st or {}).get("net_ahead_m")

        scan = self.scanner.analyze(
            main_bgr,
            altitude_m=max(0.25, z_m),
            gimbal_deg=gimbal_deg,
            yolo_dets=dets_main,
            is_simulator=is_sim,
            telemetry_net_hint_m=tel_hint,
        )
        with self._lock:
            self.last_scan = scan

        if z_m >= 0.40:
            self.mapper.add_wall_observation(fwd_m, right_m, z_m, yaw_deg, scan, main_bgr=main_bgr)

        if opt_bgr is not None and z_m >= 0.45:
            if blend_opt:
                self.mapper.add_opt_frame(opt_bgr, fwd_m, right_m, z_m, yaw_deg, roll_deg=roll_deg, pitch_deg=pitch_deg)
            oh, ow = opt_bgr.shape[:2]
            for det in dets_opt:
                bbox = det.get("bbox")
                if not bbox or len(bbox) != 4:
                    continue
                x1, y1, x2, y2 = [int(round(float(v))) for v in bbox]
                cls_name = str(det.get("class") or "trash")
                if cls_name.lower() in ("legs", "person", "foot", "shoe"):
                    continue
                conf = float(det.get("conf") or 0.5)
                # Точная 3D-проекция луча с компенсацией крена и тангажа!
                pt = project_opt_pixel_to_floor(
                    0.5 * (x1 + x2),
                    0.5 * (y1 + y2),
                    ow,
                    oh,
                    fwd_m=fwd_m,
                    right_m=right_m,
                    z_m=z_m,
                    yaw_deg=yaw_deg,
                    roll_deg=roll_deg if not is_sim else 0.0,
                    pitch_deg=pitch_deg if not is_sim else 0.0,
                )
                if pt is None:
                    continue
                pad = 12
                crop = opt_bgr[max(0, y1 - pad) : min(oh, y2 + pad), max(0, x1 - pad) : min(ow, x2 + pad)]
                self.mapper.add_trash_observation(
                    cls_name=cls_name,
                    x_m=pt[0],
                    y_m=pt[1],
                    conf=conf,
                    crop_bgr=crop,
                    source="opt_yolo",
                )

        return scan, st, (fwd_m, right_m, z_m, yaw_deg)

    def _turn_in_place(self, delta_yaw_deg: float) -> bool:
        st, _f, _r, _z, start_yaw, _rl, _pt = self._get_pose()
        if not st or st.get("fly_state") != "IN_SKY":
            return False
        target_yaw = _wrap_deg(start_yaw + delta_yaw_deg)
        max_steps = max(4, int(math.ceil(abs(delta_yaw_deg) / 18.0)) + 4)

        self.scanner.reset_filter()
        for _ in range(max_steps):
            if self._stop_ev.is_set():
                return False
            st, _f, _r, _z, cur_yaw, _rl, _pt = self._get_pose()
            if not st or st.get("fly_state") != "IN_SKY":
                return False
            remaining = _angle_diff(target_yaw, cur_yaw)
            if abs(remaining) <= 9.0:
                break
            step_yaw = max(-22.5, min(22.5, remaining))
            res = self.bridge.command_drone(
                "/flight/nudge",
                {"fwd_m": 0.0, "right_m": 0.0, "up_m": 0.0, "yaw_deg": round(step_yaw, 1)},
            )
            if res.get("ok") is False:
                break
            wait_end = time.monotonic() + (0.42 if getattr(self.bridge, "sim_enabled", False) else 1.25)
            while time.monotonic() < wait_end and not self._stop_ev.is_set():
                time.sleep(0.16 if getattr(self.bridge, "sim_enabled", False) else 0.22)
                self._ingest_sensor_tick(blend_opt=False)

        self.turns_done += 1
        time.sleep(0.22 if getattr(self.bridge, "sim_enabled", False) else 0.70)
        self.scanner.reset_filter()
        self._ingest_sensor_tick(blend_opt=True)
        return True

    def _battery_low(self, st: Optional[Dict[str, Any]], min_battery_v: float) -> bool:
        if not st or st.get("is_simulator"):
            return False
        bv = st.get("battery_v")
        return isinstance(bv, (int, float)) and float(bv) <= min_battery_v

    def _run_ground_worker(self, cfg: Dict[str, Any]) -> None:
        took_off = False
        is_sim = bool(getattr(self.bridge, "sim_enabled", False))
        step_wait_s = 0.58 if is_sim else 1.65

        try:
            self.stage = "preflight"
            self.phase_detail = "Активация двух камер и YOLO (MAIN прямо + OPT вниз)"
            self.bridge.ensure_vision_running()
            self.bridge.configure_yolo(enabled=True, target="both", auto_pin=True)

            g_res = self.bridge.command_drone("/gimbal", {"angle": cfg["gimbal_deg"]})
            self._log(f"Подвес MAIN -> {cfg['gimbal_deg']:+.0f}° ({'OK' if g_res.get('ok') else g_res})")
            time.sleep(0.4 if is_sim else 0.9)

            self.stage = "takeoff"
            self.phase_detail = f"Взлёт на {cfg['altitude_m']:.2f} м"
            self._log(f"Старт автономного исследования по зрению: H={cfg['altitude_m']:.2f} м, стоп у сетки <= {cfg['stop_dist_m']:.2f} м")
            tk = self.bridge.command_drone("/flight/takeoff", {"altitude_m": cfg["altitude_m"]})
            if tk.get("ok") is False:
                raise RuntimeError(str(tk.get("error") or "Взлёт отклонён"))
            took_off = True

            t_wait = time.monotonic() + (8.0 if is_sim else 16.0)
            while time.monotonic() < t_wait and not self._stop_ev.is_set():
                st, _f, _r, z_m, _y, _rl, _pt = self._get_pose()
                if st and st.get("fly_state") == "IN_SKY" and z_m >= max(0.75, cfg["altitude_m"] - 0.25):
                    break
                time.sleep(0.25)

            time.sleep(0.45 if is_sim else 0.9)
            self.scanner.reset_filter()
            scan, st, _pose = self._ingest_sensor_tick(blend_opt=True)
            if not st or st.get("fly_state") != "IN_SKY":
                raise RuntimeError("Дрон не вышел в режим IN_SKY")

            if cfg["turn_direction"] == "left":
                turn_sign = +1.0
            elif cfg["turn_direction"] == "right":
                turn_sign = -1.0
            else:
                sc_clr = scan.get("sector_clearance") or {}
                turn_sign = +1.0 if float(sc_clr.get("left", 0.5)) >= float(sc_clr.get("right", 0.5)) else -1.0

            self._log(
                f"В воздухе! Визуально до сетки: {scan.get('visual_wall_dist_m')} м | "
                f"Направление обхода: {'влево (+90°)' if turn_sign > 0 else 'вправо (-90°)'}"
            )

            for leg_idx in range(1, cfg["max_legs"] + 1):
                if self._stop_ev.is_set():
                    break

                self.stage = "explore_forward"
                self.phase_detail = f"Проход {leg_idx}/{cfg['max_legs']}: полёт прямо по камере MAIN до сетки"
                stalls = 0
                for _step in range(14):
                    if self._stop_ev.is_set():
                        break
                    scan, st, (f0, r0, _z0, _y0) = self._ingest_sensor_tick(blend_opt=True)
                    if not st or st.get("fly_state") != "IN_SKY":
                        raise RuntimeError("Потерян режим полёта IN_SKY")
                    if self._battery_low(st, cfg["min_battery_v"]):
                        self._log(f"Достигнут резерв АКБ ({st.get('battery_v')} В) -> возврат.")
                        self._stop_ev.set()
                        break

                    vdist = scan.get("visual_wall_dist_m")
                    if scan.get("wall_reached"):
                        reason = (
                            f"Препятствие YOLO по курсу ({', '.join(scan.get('obstacles') or [])})"
                            if scan.get("obstacle_ahead")
                            else f"Сетка по камере MAIN на дистанции {vdist} м (<= {cfg['stop_dist_m']:.2f} м)"
                        )
                        self._log(f"СТОП У ГРАНИЦЫ: {reason}")
                        self.bridge.command_drone("/flight/obstacle_brake", {"reason": reason})
                        break

                    cmd_step = cfg["step_m"]
                    if isinstance(vdist, (int, float)):
                        spare = max(0.0, float(vdist) - cfg["stop_dist_m"])
                        cmd_step = max(0.16, min(cmd_step, spare * 0.72))

                    n_res = self.bridge.command_drone(
                        "/flight/nudge",
                        {"fwd_m": round(cmd_step, 2), "right_m": 0.0, "up_m": 0.0, "yaw_deg": 0.0},
                    )
                    if n_res.get("ok") is False:
                        break

                    t_step = time.monotonic() + step_wait_s
                    while time.monotonic() < t_step and not self._stop_ev.is_set():
                        time.sleep(0.22)
                        scan_mid, _, _ = self._ingest_sensor_tick(blend_opt=True)
                        if scan_mid.get("wall_reached"):
                            self.bridge.command_drone("/flight/obstacle_brake", {"reason": "Сетка/препятствие в шаге"})
                            break

                    _, f1, r1, _, _, _, _ = self._get_pose()
                    if math.hypot(f1 - f0, r1 - r0) < 0.07:
                        stalls += 1
                        if stalls >= 2:
                            break
                    else:
                        stalls = 0

                self.legs_done = leg_idx
                if self._stop_ev.is_set():
                    break

                est_now = self.mapper.get_cage_estimate()
                self._log(
                    f"Проход {leg_idx} завершён: стен={est_now['walls_discovered_count']}/4, "
                    f"клетка≈{est_now['cage_size_m'][0]:.2f}×{est_now['cage_size_m'][1]:.2f} м, "
                    f"покрытие={est_now['coverage_pct']:.0f}%, мусор={est_now['trash_count']}"
                )
                if leg_idx >= 4 and est_now["walls_discovered_count"] >= 4 and est_now["coverage_pct"] >= cfg["target_coverage_pct"]:
                    break

                if leg_idx < cfg["max_legs"]:
                    self.stage = "turn_at_net"
                    self.phase_detail = f"Разворот на месте ({'+90°' if turn_sign > 0 else '-90°'}) к следующей сетке"
                    if not self._turn_in_place(turn_sign * 90.0):
                        break
                    scan_after, _, _ = self._ingest_sensor_tick(blend_opt=False)
                    if scan_after.get("wall_reached"):
                        if not self._turn_in_place(turn_sign * 90.0):
                            break

            # Дообследование внутренних frontier-ячеек, если покрытие ещё ниже целевого
            est_post = self.mapper.get_cage_estimate()
            if (
                est_post["walls_discovered_count"] >= 4
                and est_post["coverage_pct"] < cfg["target_coverage_pct"]
                and not self._stop_ev.is_set()
            ):
                frontier = self.mapper.find_next_unexplored_target(min_wall_clearance_m=0.60)
                if frontier is not None:
                    self.stage = "interior_sweep"
                    ff, fr = frontier
                    st_f, cf, cr, _, cyaw, _, _ = self._get_pose()
                    if st_f and st_f.get("fly_state") == "IN_SKY":
                        dyaw = _angle_diff(_wrap_deg(math.degrees(math.atan2(-(fr - cr), ff - cf))), cyaw)
                        if abs(dyaw) >= 14.0:
                            self._turn_in_place(dyaw)
                        for _ in range(5):
                            _, cf2, cr2, _, _, _, _ = self._get_pose()
                            rem = math.hypot(ff - cf2, fr - cr2)
                            if rem <= 0.20:
                                break
                            self.bridge.command_drone("/flight/nudge", {"fwd_m": round(min(cfg["step_m"], rem), 2), "right_m": 0.0, "up_m": 0.0, "yaw_deg": 0.0})
                            time.sleep(step_wait_s)
                            self._ingest_sensor_tick(blend_opt=True)

            # Возврат в вычисленный центр клетки
            st_ret, cur_f, cur_r, _cur_z, cur_yaw, _, _ = self._get_pose()
            if cfg["return_to_center"] and st_ret and st_ret.get("fly_state") == "IN_SKY":
                est_fin = self.mapper.get_cage_estimate()
                cx_right, cy_fwd = est_fin["cage_center_m"]
                dfwd, dright = cy_fwd - cur_f, cx_right - cur_r
                if math.hypot(dfwd, dright) >= 0.16:
                    self.stage = "return_center"
                    desired_yaw = _wrap_deg(math.degrees(math.atan2(-dright, dfwd)))
                    dyaw = _angle_diff(desired_yaw, cur_yaw)
                    if abs(dyaw) >= 14.0:
                        self._turn_in_place(dyaw)
                    for _ in range(8):
                        st_c, cf, cr, _, _, _, _ = self._get_pose()
                        if not st_c or st_c.get("fly_state") != "IN_SKY":
                            break
                        rem = math.hypot(cy_fwd - cf, cx_right - cr)
                        if rem <= 0.18:
                            break
                        self.bridge.command_drone("/flight/nudge", {"fwd_m": round(min(cfg["step_m"], rem), 2), "right_m": 0.0, "up_m": 0.0, "yaw_deg": 0.0})
                        time.sleep(step_wait_s)
                        self._ingest_sensor_tick(blend_opt=True)

            self.stage = "soft_landing"
            self.bridge.command_drone("/mission/stop", {})
            t_land = time.monotonic() + (15.0 if is_sim else 28.0)
            while time.monotonic() < t_land:
                st_l, f_l, r_l, z_l, y_l, rl_l, pt_l = self._get_pose()
                self.mapper.record_pose(f_l, r_l, z_l, y_l, stage="soft_landing", roll_deg=rl_l, pitch_deg=pt_l)
                if st_l and st_l.get("fly_state") == "ON_LAND":
                    break
                time.sleep(0.30)

            self.stage = "exporting_3d"
            run_id = "explore_" + datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            out_dir = self.received_dir / run_id
            export_info = self.mapper.export_run(out_dir, run_id=run_id, extra_meta={"execution_mode": self.execution_mode})
            ok_sha, _, _ = verify_run_sha256(out_dir)
            with self._lock:
                self.last_run_id = run_id
                self.last_export = export_info
                self.sha256_verified = ok_sha
                self.link_state = "synced_verified" if ok_sha else "online"
            self.stage = "complete"
            self.phase_detail = f"Готово: {run_id} ({export_info['cage_size_m'][0]:.2f}×{export_info['cage_size_m'][1]:.2f} м, мусор: {export_info['trash_count']})"
            self._log(f"3D-модель и карта сохранены в {run_id} (SHA-256 {'OK' if ok_sha else 'N/A'})!")

        except Exception as exc:
            with self._lock:
                self.last_error = f"{type(exc).__name__}: {exc}"
                self.stage = "error"
                self.phase_detail = self.last_error
            self._log(f"Ошибка исследования: {self.last_error}")
            if took_off:
                try:
                    self.bridge.command_drone("/mission/stop", {})
                except Exception:
                    pass
        finally:
            with self._lock:
                self.active = False
