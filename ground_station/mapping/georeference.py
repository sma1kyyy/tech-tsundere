"""Преобразование локальных метров карты в WGS 84."""
import math
from dataclasses import dataclass

def finite_coordinate(value) -> float | None:
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError, OverflowError):
        return None


@dataclass(frozen=True)
class MapAnchor:
    lat: float
    lon: float
    heading: float

    @classmethod
    def from_query(cls, query):
        values = [finite_coordinate(query.get(key, [""])[0]) for key in ("lat", "lon", "heading")]
        if None in values:
            raise ValueError("Введите широту, долготу точки старта и азимут оси +Y.")
        lat, lon, heading = values
        if not (-90 <= lat <= 90 and -180 <= lon <= 180 and 0 <= heading <= 360):
            raise ValueError("Допустимая широта ±90°, долгота ±180°, азимут от 0° до 360°.")
        return cls(lat, lon, heading % 360)

    def to_longitude_latitude(self, x_m: float, y_m: float) -> list[float]:
        """Rotate local metres into ENU, translate in WGS84 ECEF, return [longitude, latitude]."""
        latitude, longitude, azimuth = map(math.radians, (self.lat, self.lon, self.heading))
        east = x_m * math.cos(azimuth) + y_m * math.sin(azimuth)
        north = y_m * math.cos(azimuth) - x_m * math.sin(azimuth)
        semimajor_axis = 6378137.0
        eccentricity_squared = 6.6943799901413165e-3

        sin_latitude, cos_latitude = math.sin(latitude), math.cos(latitude)
        curvature_radius = semimajor_axis / math.sqrt(1 - eccentricity_squared * sin_latitude**2)
        radial = curvature_radius * cos_latitude - north * sin_latitude
        earth_x = radial * math.cos(longitude) - east * math.sin(longitude)
        earth_y = radial * math.sin(longitude) + east * math.cos(longitude)
        earth_z = curvature_radius * (1 - eccentricity_squared) * sin_latitude + north * cos_latitude
        horizontal = math.hypot(earth_x, earth_y)

        for _ in range(5):
            sin_latitude = math.sin(latitude)
            curvature_radius = semimajor_axis / math.sqrt(1 - eccentricity_squared * sin_latitude**2)
            latitude = math.atan2(earth_z + eccentricity_squared * curvature_radius * sin_latitude, horizontal)

        longitude = math.atan2(earth_y, earth_x)
        return [round(math.degrees(longitude), 9), round(math.degrees(latitude), 9)]
