"""Real weather data ingestion via Open-Meteo (free, no API key, rate-limited, attributed).

Forecast-based risk observations are stored strictly in WeatherObservation and NEVER
converted into confirmed Incident records.
"""

import json
import urllib.request
from datetime import timedelta
from django.utils import timezone
from core.models import WeatherObservation

OPEN_METEO_ATTRIBUTION = "Open-Meteo (open-meteo.com)"
DEFAULT_REGION_CODE = "PK-ISB"
DEFAULT_LAT = 33.6844
DEFAULT_LON = 73.0479
MIN_REFRESH_INTERVAL_MINUTES = 10


def compute_deterministic_flood_risk(
    rainfall_1h: float, rainfall_24h: float, wind_kmh: float
) -> tuple[int, str]:
    """Transparent deterministic weather-hazard score (0..100)."""
    r1 = min(1.0, max(0.0, rainfall_1h) / 45.0) * 45.0
    r24 = min(1.0, max(0.0, rainfall_24h) / 120.0) * 40.0
    w = min(1.0, max(0.0, wind_kmh) / 90.0) * 15.0
    score = int(round(min(100.0, r1 + r24 + w)))

    if score >= 75:
        return score, WeatherObservation.RiskLevel.EXTREME
    if score >= 50:
        return score, WeatherObservation.RiskLevel.HIGH
    if score >= 25:
        return score, WeatherObservation.RiskLevel.MODERATE
    return score, WeatherObservation.RiskLevel.LOW


def refresh_open_meteo_observation(
    *,
    region_code: str = DEFAULT_REGION_CODE,
    latitude: float = DEFAULT_LAT,
    longitude: float = DEFAULT_LON,
    force: bool = False,
) -> tuple[WeatherObservation | None, str]:
    """Fetch current + 24h precipitation forecast from Open-Meteo with rate-limit protection."""
    now = timezone.now()
    latest = (
        WeatherObservation.objects.filter(
            region_code=region_code, source_provider=OPEN_METEO_ATTRIBUTION
        )
        .order_by("-fetched_at")
        .first()
    )
    if (
        not force
        and latest is not None
        and (now - latest.fetched_at) < timedelta(minutes=MIN_REFRESH_INTERVAL_MINUTES)
    ):
        return latest, "rate_limited_cached"

    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={latitude:.4f}&longitude={longitude:.4f}"
        "&current=temperature_2m,rain,precipitation,wind_speed_10m"
        "&hourly=precipitation&forecast_days=1&timezone=UTC"
    )
    req = urllib.request.Request(
        url, headers={"User-Agent": "AEGIS-Emergency-Platform/1.0"}
    )
    payload = None
    last_error = None
    for _attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                break
        except Exception as exc:
            last_error = exc
    if payload is None:
        raise RuntimeError(f"Open-Meteo request failed: {last_error}")

    current = payload.get("current", {})
    hourly = payload.get("hourly", {})
    precip_series = hourly.get("precipitation") or []

    rain_1h = float(current.get("precipitation") or current.get("rain") or 0.0)
    rain_24h = round(sum(float(x or 0.0) for x in precip_series[:24]), 2)
    wind_kmh = float(current.get("wind_speed_10m") or 0.0)
    temp_c = current.get("temperature_2m")

    score, risk_level = compute_deterministic_flood_risk(rain_1h, rain_24h, wind_kmh)

    obs = WeatherObservation.objects.create(
        region_code=region_code,
        source_provider=OPEN_METEO_ATTRIBUTION,
        latitude=latitude,
        longitude=longitude,
        observed_at=now,
        rainfall_mm_1h=round(rain_1h, 2),
        rainfall_mm_24h=rain_24h,
        wind_speed_kmh=round(wind_kmh, 2),
        temperature_c=float(temp_c) if temp_c is not None else None,
        deterministic_flood_risk_score=score,
        deterministic_risk_level=risk_level,
        raw_payload={"current": current, "attribution": OPEN_METEO_ATTRIBUTION},
        is_demo_data=False,
    )
    return obs, "fetched_live"
