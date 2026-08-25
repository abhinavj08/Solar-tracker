"""
=================================================================================================
SOLAR MATHEMATICS & ASTRONOMICAL POSITIONING ENGINE
Calculates exact theoretical solar trajectory (Azimuth and Elevation/Altitude)
using NOAA / PSA Solar Position Algorithms, converting them into physical servo angles.
=================================================================================================
"""

import math
import datetime
from typing import Tuple, Dict, Any

class SolarPositionEngine:
    """
    Computes precise Sun Azimuth and Solar Elevation angles for any GPS coordinate and timestamp.
    Used for predictive fallback alignment during cloudy, overcast, or twilight conditions.
    """

    def __init__(self, default_lat: float = 30.7046, default_lon: float = 76.7179, timezone_offset: float = 5.5):
        """
        Default location set to Mohali / Chandigarh, Punjab, India (CGC University location):
        Latitude: ~30.70° N, Longitude: ~76.72° E, Timezone: UTC+5.5 (IST)
        """
        self.latitude = default_lat
        self.longitude = default_lon
        self.timezone_offset = timezone_offset

    def update_location(self, lat: float, lon: float, tz_offset: float = 5.5):
        self.latitude = lat
        self.longitude = lon
        self.timezone_offset = tz_offset

    def calculate_sun_position(self, dt: datetime.datetime = None) -> Dict[str, float]:
        """
        Computes solar altitude (elevation above horizon) and solar azimuth (degrees from North).
        Returns a dictionary containing:
          - elevation_deg: Sun altitude (-90 to +90 degrees)
          - azimuth_deg: Sun bearing (0 to 360 degrees, where 0=North, 90=East, 180=South, 270=West)
          - is_daylight: Boolean indicating if sun is above the horizon
          - servo_pan_target: Mapped servo pan angle (0 to 180)
          - servo_tilt_target: Mapped servo tilt angle (15 to 165)
        """
        if dt is None:
            dt = datetime.datetime.now()

        # Day of year and decimal hours
        day_of_year = dt.timetuple().tm_yday
        hour = dt.hour + dt.minute / 60.0 + dt.second / 3600.0

        # Fractional year in radians (gamma)
        gamma = (2 * math.pi / 365.0) * (day_of_year - 1 + (hour - 12) / 24.0)

        # Equation of Time (EoT) in minutes
        eot = 229.18 * (
            0.000075 + 0.001868 * math.cos(gamma) - 0.032077 * math.sin(gamma)
            - 0.014615 * math.cos(2 * gamma) - 0.040849 * math.sin(2 * gamma)
        )

        # Solar Declination angle (delta) in radians
        declination = (
            0.006918 - 0.399912 * math.cos(gamma) + 0.070257 * math.sin(gamma)
            - 0.006758 * math.cos(2 * gamma) + 0.000907 * math.sin(2 * gamma)
            - 0.002697 * math.cos(3 * gamma) + 0.001480 * math.sin(3 * gamma)
        )

        # Time offset in minutes
        time_offset = eot + (4.0 * self.longitude) - (60.0 * self.timezone_offset)

        # True Solar Time (TST) in minutes
        tst = (hour * 60.0) + time_offset

        # Solar Hour Angle (H) in degrees (-180 to +180)
        solar_hour_angle = (tst / 4.0) - 180.0
        ha_rad = math.radians(solar_hour_angle)
        lat_rad = math.radians(self.latitude)

        # Solar Zenith Angle (theta_z) in radians
        cos_zenith = (
            math.sin(lat_rad) * math.sin(declination) +
            math.cos(lat_rad) * math.cos(declination) * math.cos(ha_rad)
        )
        cos_zenith = max(-1.0, min(1.0, cos_zenith))
        zenith_rad = math.acos(cos_zenith)

        # Solar Elevation / Altitude (alpha) in degrees
        elevation_deg = 90.0 - math.degrees(zenith_rad)

        # Solar Azimuth Angle (gamma_s) in degrees clockwise from North
        sin_zenith = math.sin(zenith_rad)
        if sin_zenith != 0:
            cos_azimuth = (
                (math.sin(lat_rad) * math.cos(zenith_rad) - math.sin(declination)) /
                (math.cos(lat_rad) * sin_zenith)
            )
            cos_azimuth = max(-1.0, min(1.0, cos_azimuth))
            azimuth_deg = 180.0 - math.degrees(math.acos(cos_azimuth))
            if solar_hour_angle > 0:
                azimuth_deg = 360.0 - azimuth_deg
        else:
            azimuth_deg = 180.0

        # Daylight status
        is_daylight = elevation_deg > 0.0

        # Physical Mount Coordinate Mapping:
        # Assumes tracker horizontal pan faces South at 90 deg:
        # East (Azimuth 90°) => Servo Pan = 30°
        # South (Azimuth 180°) => Servo Pan = 90°
        # West (Azimuth 270°) => Servo Pan = 150°
        # Elevation (0° horizon to 90° zenith) => Tilt = 30° to 90° / 120°
        
        # Pan mapping: Azimuth span 60° to 300° mapped linearly to 0° - 180°
        pan_servo = ((azimuth_deg - 60.0) / (300.0 - 60.0)) * 180.0
        pan_servo = max(0.0, min(180.0, pan_servo))

        # Tilt mapping: Elevation span 0° to 90° mapped to 30° - 90°
        tilt_servo = 30.0 + (elevation_deg / 90.0) * 60.0
        tilt_servo = max(15.0, min(165.0, tilt_servo))

        return {
            "elevation_deg": round(elevation_deg, 2),
            "azimuth_deg": round(azimuth_deg, 2),
            "is_daylight": is_daylight,
            "servo_pan_target": int(round(pan_servo)),
            "servo_tilt_target": int(round(tilt_servo)),
            "equation_of_time_min": round(eot, 2),
            "declination_deg": round(math.degrees(declination), 2)
        }

    def generate_day_profile(self, target_date: datetime.date = None) -> list:
        """
        Generates 24-hour astronomical trajectory profile for charting and comparison.
        """
        if target_date is None:
            target_date = datetime.date.today()
        
        profile = []
        for minute_step in range(0, 1440, 15): # Every 15 minutes
            h = minute_step // 60
            m = minute_step % 60
            dt = datetime.datetime.combine(target_date, datetime.time(h, m, 0))
            pos = self.calculate_sun_position(dt)
            profile.append({
                "time": dt.strftime("%H:%M"),
                "hour_decimal": h + m / 60.0,
                "elevation_deg": pos["elevation_deg"],
                "azimuth_deg": pos["azimuth_deg"],
                "servo_pan_target": pos["servo_pan_target"],
                "servo_tilt_target": pos["servo_tilt_target"],
                "is_daylight": pos["is_daylight"]
            })
        return profile

