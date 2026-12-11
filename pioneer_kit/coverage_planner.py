"""Sparse frontier planner for an unknown area.

This module only plans in cells confirmed free by obstacle observations or by
the drone's own traversed path. It never treats a floor photograph as proof
that the air above it is clear. A flight controller must validate every new
segment with fresh obstacle sensing before moving.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import Dict, Iterable, Optional, Tuple

Cell = Tuple[int, int]
_NEIGHBORS = ((1, 0), (-1, 0), (0, 1), (0, -1))


@dataclass(frozen=True)
class FrontierPlan:
    target_x_m: float
    target_y_m: float
    look_x_m: float
    look_y_m: float
    path: Tuple[Cell, ...]
    unknown_neighbors: int


class SparseCoverageMap:
    def __init__(self, resolution_m: float = 0.25, max_radius_m: float = 15.0) -> None:
        if resolution_m <= 0 or max_radius_m <= resolution_m:
            raise ValueError("Invalid map geometry")
        self.resolution_m = resolution_m
        self.max_radius_m = max_radius_m
        self.free: set[Cell] = set()
        self.occupied: set[Cell] = set()
        self.covered: set[Cell] = set()
        self.free.add((0, 0))

    def cell(self, x_m: float, y_m: float) -> Cell:
        return (round(x_m / self.resolution_m), round(y_m / self.resolution_m))

    def center(self, cell: Cell) -> Tuple[float, float]:
        return cell[0] * self.resolution_m, cell[1] * self.resolution_m

    def _inside(self, cell: Cell) -> bool:
        x, y = self.center(cell)
        return math.hypot(x, y) <= self.max_radius_m

    def mark_traversed(self, x_m: float, y_m: float) -> None:
        c = self.cell(x_m, y_m)
        if self._inside(c) and c not in self.occupied:
            self.free.add(c)

    def mark_covered(self, footprint: Iterable[Tuple[float, float]]) -> None:
        for x, y in footprint:
            c = self.cell(x, y)
            if self._inside(c):
                self.covered.add(c)

    def observe_ray(self, start: Tuple[float, float], end: Tuple[float, float], hit: bool) -> None:
        """Record a measured free ray and optional obstacle at its endpoint."""
        x0, y0 = start
        x1, y1 = end
        distance = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, math.ceil(distance / (self.resolution_m * 0.5)))
        for i in range(steps + 1):
            c = self.cell(x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps)
            if not self._inside(c):
                break
            if hit and i == steps:
                self.occupied.add(c)
                self.free.discard(c)
            elif c not in self.occupied:
                self.free.add(c)

    def next_frontier(
        self, x_m: float, y_m: float, *, localization_sigma_m: float, max_sigma_m: float = 0.35
    ) -> Optional[FrontierPlan]:
        """Find a reachable, uncovered free cell beside unknown space.

        No plan is returned when localization is unreliable. The caller must
        first observe the unknown side from the target; this is not permission
        to fly into it.
        """
        if not math.isfinite(localization_sigma_m) or localization_sigma_m > max_sigma_m:
            return None
        start = self.cell(x_m, y_m)
        if start not in self.free:
            return None
        queue = deque([start])
        parent: Dict[Cell, Optional[Cell]] = {start: None}
        best: Optional[Tuple[float, Cell, int]] = None
        while queue:
            current = queue.popleft()
            unknown = sum(
                1 for dx, dy in _NEIGHBORS
                if self._inside((current[0] + dx, current[1] + dy))
                and (current[0] + dx, current[1] + dy) not in self.free
                and (current[0] + dx, current[1] + dy) not in self.occupied
            )
            if unknown:
                # Prefer unexplored boundary; a covered frontier can still be
                # used as a safe viewpoint for a new forward observation.
                depth = 0
                p = current
                while parent[p] is not None:
                    depth += 1
                    p = parent[p]  # type: ignore[assignment]
                score = 2.0 * unknown - 0.15 * depth - (0.5 if current in self.covered else 0.0)
                if best is None or score > best[0]:
                    best = (score, current, unknown)
            for dx, dy in _NEIGHBORS:
                nxt = current[0] + dx, current[1] + dy
                if nxt in self.free and nxt not in parent:
                    parent[nxt] = current
                    queue.append(nxt)
        if best is None:
            return None
        path = []
        node: Optional[Cell] = best[1]
        while node is not None:
            path.append(node)
            node = parent[node]
        path.reverse()
        tx, ty = self.center(best[1])
        look = next(
            (best[1][0] + dx, best[1][1] + dy)
            for dx, dy in _NEIGHBORS
            if self._inside((best[1][0] + dx, best[1][1] + dy))
            and (best[1][0] + dx, best[1][1] + dy) not in self.free
            and (best[1][0] + dx, best[1][1] + dy) not in self.occupied
        )
        lx, ly = self.center(look)
        return FrontierPlan(tx, ty, lx, ly, tuple(path), best[2])

    def path_to_home(self, x_m: float, y_m: float) -> Optional[Tuple[Cell, ...]]:
        """Return a route through observed free space to the launch cell."""
        start = self.cell(x_m, y_m)
        if start not in self.free or (0, 0) not in self.free:
            return None
        queue = deque([start])
        parent: Dict[Cell, Optional[Cell]] = {start: None}
        while queue:
            cur = queue.popleft()
            if cur == (0, 0):
                path = []
                node: Optional[Cell] = cur
                while node is not None:
                    path.append(node)
                    node = parent[node]
                path.reverse()
                return tuple(path)
            for dx, dy in _NEIGHBORS:
                nxt = cur[0] + dx, cur[1] + dy
                if nxt in self.free and nxt not in parent:
                    parent[nxt] = cur
                    queue.append(nxt)
        return None
