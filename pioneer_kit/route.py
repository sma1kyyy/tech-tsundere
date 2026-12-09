"""Build a raster in room axes centered on the launch point."""
import json
import math
from pathlib import Path

FLIGHT_SQUARE_SIDE_M = 2.50
SURVEY_CEILING_M = 2.30
BODY_RADIUS_M = 0.14  # Outside edge of the prop guards.
VERTICAL_GUARD_MARGIN_M = 0.10
VERTICAL_TARGET_MARGIN_M = 0.20


def altitude_guard(ceiling_m):
    return round(ceiling_m - VERTICAL_GUARD_MARGIN_M, 3)


def max_target_height(guard_height_m):
    return round(guard_height_m - VERTICAL_TARGET_MARGIN_M, 3)


def positive(data, key):
    value = data.get(key)
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{key}: required positive number")
    return value


def outer_offset(size, footprint, limit):
    if limit <= 0:
        raise ValueError("No flight space after margins")
    outer = max(0, (size - footprint) / 2)
    if outer > limit:
        raise ValueError("Camera cannot cover the edges with the selected clearance")
    return outer


def square_corners(dx, dy):
    return [(-dx, -dy), (dx, -dy), (dx, dy), (-dx, dy)]


def survey_points(data, length, width, x_limit, y_limit):
    shot_x = positive(data, "usable_frame_length_m")
    shot_y = positive(data, "usable_frame_width_m")
    overlap = positive(data, "overlap")
    if not 0.5 <= overlap <= 0.85:
        raise ValueError("Use 50-85% overlap")
    ox = outer_offset(length, shot_x, x_limit)
    oy = outer_offset(width, shot_y, y_limit)
    pattern = data.get("capture_pattern", "auto")
    if pattern not in ("auto", "five", "nine"):
        raise ValueError("capture_pattern must be auto, five, or nine")
    center = (0.0, 0.0)
    corners = square_corners(ox, oy)
    # Corner tiles cover the whole field if opposing footprints meet. The center
    # supplies the common alignment view even when opposing tiles overlap less.
    five_ok = (shot_x >= 2 * ox and shot_y >= 2 * oy
               and ox <= (1 - overlap) * shot_x and oy <= (1 - overlap) * shot_y)
    if pattern == "five" and not five_ok:
        raise ValueError("Five points cannot cover the field with this footprint and overlap")
    if pattern == "auto" and not (ox or oy):
        points = [center]
    elif pattern == "five" or (pattern == "auto" and five_ok):
        points = [center, *corners]
    else:
        if ox > (1 - overlap) * shot_x or oy > (1 - overlap) * shot_y:
            raise ValueError("Nine points are not enough for this footprint and overlap")
        points = [center, (-ox, -oy), (0.0, -oy), (ox, -oy), (ox, 0.0),
                  (ox, oy), (0.0, oy), (-ox, oy), (-ox, 0.0)]
    return list(dict.fromkeys(points))  # Axes already covered by one shot need no duplicate points.


def load_plan(path):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    length = positive(data, "length_m")
    width = positive(data, "width_m")
    ceiling = positive(data, "ceiling_m")
    height = positive(data, "height_m")
    side_gap = positive(data, "side_clearance_m")
    top_gap = positive(data, "top_clearance_m")
    reserve = positive(data, "position_reserve_m")
    max_z = min(altitude_guard(SURVEY_CEILING_M), ceiling - top_gap - 0.06)
    target_ceiling = max_target_height(max_z)
    if not 1.0 <= height <= target_ceiling:
        raise ValueError(f"Survey height must be between 1.00 and {target_ceiling:.2f} m")
    if side_gap < 0.3 or top_gap < 0.3 or reserve < 0.2:
        raise ValueError("Increase physical clearance or drift reserve")
    if ceiling < height + top_gap + reserve + 0.06:
        raise ValueError("Not enough clearance above the camera position")
    axis = data.get("room_x_in_sdk_deg")
    y_sign = data.get("room_y_sign")
    if type(axis) not in (float, int) or not math.isfinite(axis) or not -180 <= axis <= 180:
        raise ValueError("Measure room_x_in_sdk_deg before calculating the route")
    if type(y_sign) is not int or y_sign not in (-1, 1):
        raise ValueError("room_y_sign must be +1 or -1")
    angles = math.radians(axis)
    c, s = math.cos(angles), math.sin(angles)
    max_x = min(length / 2 - side_gap, FLIGHT_SQUARE_SIDE_M / 2) - BODY_RADIUS_M
    max_y = min(width / 2 - side_gap, FLIGHT_SQUARE_SIDE_M / 2) - BODY_RADIUS_M
    if "test_square_side_m" in data:
        side = positive(data, "test_square_side_m")
        limit = min(max_x, max_y) - reserve
        if limit <= 0 or side / 2 > limit:
            raise ValueError(f"Test square exceeds the buffered flight area; max side {2*max(0, limit):.2f} m")
        points = [(0.0, 0.0), *square_corners(side/2, side/2)]
    else:
        points = survey_points(data, length, width, max_x - reserve, max_y - reserve)
    return {
        "height_m": height,
        "position_reserve_m": reserve,
        "max_z": max_z,
        "max_x": max_x,
        "max_y": max_y,
        "rotation": (c, s, y_sign),
        "points": [(x, y, c*x - s*y_sign*y, s*x + c*y_sign*y) for x, y in points],
    }


def print_plan(plan):
    print(f"Height {plan['height_m']:.2f} m, frame count {len(plan['points'])}")
    print(f"Landing guard: |X|>{plan['max_x']:.2f} m, |Y|>{plan['max_y']:.2f} m "
          f"or Z>{plan['max_z']:.2f} m (SDK estimate).")
    for i, (x, y, dx, dy) in enumerate(plan["points"], 1):
        print(f"{i:02}  room ({x:+.2f}, {y:+.2f})  SDK offset ({dx:+.2f}, {dy:+.2f})")

