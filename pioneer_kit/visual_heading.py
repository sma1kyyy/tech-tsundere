"""Independent heading estimate for OPT navigation, where SDK yaw can stay at zero.

The optical measurement uses rotation between successive downward camera frames.
It is deliberately rejected when overlap is too small or it disagrees with the
gyroscope. Callers must stop horizontal flight when ``healthy`` becomes false.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np


@dataclass(frozen=True)
class VisualTurn:
    degrees: float
    inliers: int
    matches: int
    scale: float


def measure_opt_turn(before: np.ndarray, after: np.ndarray) -> Optional[VisualTurn]:
    """Return relative camera yaw, or None when the images cannot support it."""
    if before is None or after is None or before.size == 0 or after.size == 0:
        return None
    first = cv2.cvtColor(before, cv2.COLOR_BGR2GRAY) if before.ndim == 3 else before
    second = cv2.cvtColor(after, cv2.COLOR_BGR2GRAY) if after.ndim == 3 else after
    orb = cv2.ORB_create(nfeatures=3000)
    key_a, desc_a = orb.detectAndCompute(first, None)
    key_b, desc_b = orb.detectAndCompute(second, None)
    if desc_a is None or desc_b is None:
        return None
    pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(desc_a, desc_b, k=2)
    good = [m for m, n in pairs if m.distance < 0.75 * n.distance]
    if len(good) < 30:
        return None
    src = np.float32([key_a[m.queryIdx].pt for m in good])
    dst = np.float32([key_b[m.trainIdx].pt for m in good])
    transform, mask = cv2.estimateAffinePartial2D(
        src, dst, method=cv2.RANSAC, ransacReprojThreshold=3.0
    )
    if transform is None or mask is None:
        return None
    count = int(mask.sum())
    scale = math.hypot(float(transform[0, 0]), float(transform[1, 0]))
    degrees = math.degrees(math.atan2(float(transform[1, 0]), float(transform[0, 0])))
    if count < 25 or count / len(good) < 0.30 or not 0.85 <= scale <= 1.15:
        return None
    if abs(degrees) > 35.0:
        return None
    return VisualTurn(degrees, count, len(good), scale)


class HeadingTracker:
    """Fuse measured gyro rate with short-baseline OPT rotation.

    `observe_gyro` must run continuously, including after a yaw command ends.
    `observe_opt` is a cross-check; visual frames separated by more than a
    short turn may fail the overlap test. No SDK yaw is used as a fallback.
    """

    def __init__(self) -> None:
        self.yaw_deg = 0.0
        self._last_gyro_time: Optional[float] = None
        self._last_image: Optional[np.ndarray] = None
        self._gyro_at_image = 0.0
        self.healthy = False
        self.last_visual: Optional[VisualTurn] = None

    def observe_gyro(self, rate_rad_s: float, monotonic_s: float) -> None:
        if not math.isfinite(rate_rad_s) or not math.isfinite(monotonic_s):
            self.healthy = False
            return
        if self._last_gyro_time is not None:
            dt = monotonic_s - self._last_gyro_time
            if not 0.0 < dt <= 0.25:
                self.healthy = False
            else:
                self.yaw_deg += math.degrees(rate_rad_s * dt)
        self._last_gyro_time = monotonic_s

    def observe_opt(self, image: np.ndarray) -> bool:
        if self._last_image is None:
            self._last_image = image.copy()
            self._gyro_at_image = self.yaw_deg
            return False
        turn = measure_opt_turn(self._last_image, image)
        self._last_image = image.copy()
        gyro_delta = self.yaw_deg - self._gyro_at_image
        self._gyro_at_image = self.yaw_deg
        self.last_visual = turn
        if turn is None or abs(turn.degrees - gyro_delta) > 12.0:
            self.healthy = False
            return False
        # Correct slow gyro bias without allowing one frame to jump the heading.
        self.yaw_deg += 0.20 * (turn.degrees - gyro_delta)
        self.healthy = True
        return True
