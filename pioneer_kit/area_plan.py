"""Offline survey planner for a measured rectangular area, in local metres.

Planning never arms the drone. Every output point is inside the measured area.
The flight executor remains gated to its existing small test cage until an
external positioning system and the larger geofence are validated on hardware.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path

from .onboard_vision import NadirCalibration


@dataclass(frozen=True)
class AreaRequest:
    length_m: float
    width_m: float
    altitude_m: float
    edge_margin_m: float = 0.5
    overlap: float = 0.60
    cruise_speed_mps: float = 0.25
    max_sortie_s: float = 420.0
    max_leg_m: float = 1.0

    @classmethod
    def load(cls, path: str | Path) -> "AreaRequest":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(**data)


def _axis_centres(lo: float, hi: float, footprint: float, step: float) -> list[float]:
    if footprint >= hi - lo:
        return [0.0]
    start, end = lo + footprint / 2, hi - footprint / 2
    count = max(1, math.ceil((end - start) / step))
    return [start + (end - start) * i / count for i in range(count + 1)]


def plan_area(req: AreaRequest, cal: NadirCalibration) -> dict:
    fields = (req.length_m, req.width_m, req.altitude_m, req.edge_margin_m,
              req.overlap, req.cruise_speed_mps, req.max_sortie_s, req.max_leg_m)
    if not all(math.isfinite(v) for v in fields):
        raise ValueError("Area plan contains NaN or infinity")
    if (req.length_m <= 0 or req.width_m <= 0 or req.edge_margin_m < 0.3
            or req.length_m <= 2 * req.edge_margin_m
            or req.width_m <= 2 * req.edge_margin_m
            or not 0.5 <= req.overlap <= 0.85
            or not 0.6 <= req.altitude_m <= 2.0
            or not 0.1 <= req.cruise_speed_mps <= 1.0
            or not 0.25 <= req.max_leg_m <= 1.5
            or req.max_sortie_s > 480 or req.max_sortie_s < 60):
        raise ValueError("Area geometry or flight budget is outside the planning limits")

    fwd_lim = req.length_m / 2 - req.edge_margin_m
    right_lim = req.width_m / 2 - req.edge_margin_m
    forward_footprint = req.altitude_m * cal.height / cal.fy
    right_footprint = req.altitude_m * cal.width / cal.fx
    if forward_footprint <= 0 or right_footprint <= 0:
        raise ValueError("Camera footprint is invalid")
    fwd_ends = _axis_centres(-fwd_lim, fwd_lim, forward_footprint,
                              forward_footprint * (1 - req.overlap))
    right_lanes = _axis_centres(-right_lim, right_lim, right_footprint,
                                right_footprint * (1 - req.overlap))

    path: list[dict] = [{"fwd_m": 0.0, "right_m": 0.0, "capture": False}]
    distance = 0.0

    def add(fwd: float, right: float, capture: bool) -> None:
        nonlocal distance
        prev = path[-1]
        a, b = prev["fwd_m"], prev["right_m"]
        leg = math.hypot(fwd - a, right - b)
        count = max(1, math.ceil(leg / req.max_leg_m))
        for index in range(1, count + 1):
            fraction = index / count
            path.append({"fwd_m": round(a + (fwd - a) * fraction, 3),
                         "right_m": round(b + (right - b) * fraction, 3),
                         "capture": bool(capture and index == count)})
        distance += leg

    for lane_index, right in enumerate(right_lanes):
        ends = fwd_ends if lane_index % 2 == 0 else list(reversed(fwd_ends))
        for fwd in ends:
            add(fwd, right, True)
    add(0.0, 0.0, False)
    # Travel, turns, takeoff, landing and a fixed landing reserve. Reject plans
    # that cannot fit within the small aircraft's sortie budget.
    estimate = distance / req.cruise_speed_mps + len(path) * 2.0 + 45.0
    if estimate > req.max_sortie_s:
        raise ValueError(f"Estimated sortie {estimate:.0f}s exceeds {req.max_sortie_s:.0f}s budget")
    if any(abs(p["fwd_m"]) > fwd_lim + 0.001 or abs(p["right_m"]) > right_lim + 0.001 for p in path):
        raise AssertionError("Planner generated a point outside the measured area")
    return {"coordinate_frame": "launch_local_flu_m", "flight_enabled": False,
            "nav_required_for_execution": "verified external LPS or GNSS",
            "bounds_m": {"fwd": [-fwd_lim, fwd_lim], "right": [-right_lim, right_lim]},
            "camera_footprint_m": [round(forward_footprint, 3), round(right_footprint, 3)],
            "distance_m": round(distance, 2), "estimated_sortie_s": round(estimate, 1),
            "waypoints": path}


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="Plan a measured survey area without arming the drone")
    parser.add_argument("--area", type=Path, required=True)
    parser.add_argument("--calibration", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = plan_area(AreaRequest.load(args.area), NadirCalibration.load(args.calibration))
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Planned {len(result['waypoints'])} points, {result['distance_m']} m, "
          f"{result['estimated_sortie_s']} s. Flight disabled pending hardware validation.")


if __name__ == "__main__":
    main()
