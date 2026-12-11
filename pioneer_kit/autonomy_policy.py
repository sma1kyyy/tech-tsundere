"""Fail-closed mission decisions for unknown-area exploration.

This module returns intentions, never direct motor commands. The flight loop
must enforce acceleration limits and recheck sensors before executing them.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from pioneer_kit.coverage_planner import SparseCoverageMap


@dataclass(frozen=True)
class Sensors:
    x_m: float
    y_m: float
    yaw_deg: float
    localization_sigma_m: float
    heading_healthy: bool
    nav_healthy: bool
    main_age_s: float
    opt_age_s: float
    battery_v: float
    return_reserve_v: float


@dataclass(frozen=True)
class Decision:
    action: str  # HOLD, TURN, GO, RETURN, LAND
    reason: str
    x_m: Optional[float] = None
    y_m: Optional[float] = None
    yaw_deg: Optional[float] = None


def decide(grid: SparseCoverageMap, sensors: Sensors) -> Decision:
    if not math.isfinite(sensors.battery_v) or sensors.battery_v < 7.35:
        return Decision("LAND", "critical battery")
    if not sensors.nav_healthy or not sensors.heading_healthy:
        return Decision("HOLD", "localization unavailable")
    if not math.isfinite(sensors.localization_sigma_m) or sensors.localization_sigma_m > 0.35:
        return Decision("HOLD", "localization uncertain")
    if sensors.main_age_s > 0.6 or sensors.opt_age_s > 0.6:
        return Decision("HOLD", "camera frames stale")
    if sensors.battery_v <= sensors.return_reserve_v:
        path = grid.path_to_home(sensors.x_m, sensors.y_m)
        if path is None:
            return Decision("LAND", "no known route home")
        if len(path) <= 1:
            return Decision("LAND", "home reached")
        x, y = grid.center(path[1])
        return Decision("RETURN", "battery reserve", x, y)

    plan = grid.next_frontier(
        sensors.x_m, sensors.y_m, localization_sigma_m=sensors.localization_sigma_m
    )
    if plan is None:
        return Decision("HOLD", "no reachable frontier")
    if len(plan.path) > 1:
        x, y = grid.center(plan.path[1])
        return Decision("GO", "known free path to frontier", x, y)
    heading = math.degrees(math.atan2(plan.look_y_m - plan.target_y_m, plan.look_x_m - plan.target_x_m))
    return Decision("TURN", "inspect unknown space from safe viewpoint", yaw_deg=heading)
