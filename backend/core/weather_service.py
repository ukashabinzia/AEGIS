"""Real weather data ingestion via Open-Meteo (primary) with MET Norway (secondary fallback).

Both providers are free, require no paid API key, use verified HTTPS (certifi CA bundle),
and store forecast-based risk observations strictly in WeatherObservation (never converted
into confirmed Incident records).
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone as dt_timezone
import json
import logging
import socket
import ssl
import urllib.error
import urllib.request

from django.utils import timezone
from core.models import WeatherObservation

try:
    import certifi
except ImportError:  # pragma: no cover
    certifi = None

logger = logging.getLogger("core.weather")

OPEN_METEO_ATTRIBUTION = "Open-Meteo (open-meteo.com)"
MET_NORWAY_ATTRIBUTION = "MET Norway (api.met.no)"
DEFAULT_REGION_CODE = "PK-ISB"
DEFAULT_LAT = 33.6844
DEFAULT_LON = 73.0479
MIN_REFRESH_INTERVAL_MINUTES = 10
STALE_CACHE_MINUTES = 30
REQUEST_TIMEOUT_SECONDS = 10
USER_AGENT = "AEGIS-Emergency-Platform/1.0 (https://github.com/ukashabinzia/AEGIS)"


@dataclass(frozen=True)
class WeatherFetchResult:
    observation: WeatherObservation | None
    provider_status: str  # LIVE | CACHED | DEGRADED_CACHED | UNAVAILABLE
    attribution: str
    provider_error: str = ""
    degraded_message: str = ""
    mode: str = "cached"


class WeatherProviderError(RuntimeError):
    """Structured non-secret provider failure for logging and safe API reporting."""

    def __init__(
        self,
        provider: str,
        category: str,
        detail: str,
        http_status: int | None = None,
    ):
        self.provider = provider
        self.category = category
        self.detail = detail
        self.http_status = http_status
        super().__init__(self.safe_summary())

    def safe_summary(self) -> str:
        if self.http_status is not None:
            return f"{self.provider} HTTP {self.http_status} ({self.category})"
        return f"{self.provider} {self.category}"


def _verified_ssl_context() -> ssl.SSLContext:
    """Always return a certificate-verifying SSL context backed by certifi when installed."""
    if certifi is not None:
        return ssl.create_default_context(cafile=certifi.where())
    return ssl.create_default_context()


def _parse_iso_utc(raw: str | None) -> datetime:
    """Parse ISO-8601 UTC timestamp safely, falling back to current UTC time only if absent."""
    if not raw or not isinstance(raw, str):
        return timezone.now()
    try:
        dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=dt_timezone.utc)
        return dt.astimezone(dt_timezone.utc)
    except ValueError:
        return timezone.now()


def _fetch_json(url: str, provider_name: str, max_attempts: int = 2) -> dict:
    """Perform verified HTTPS GET with bounded retries and structured error classification."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        },
    )
    ssl_ctx = _verified_ssl_context()
    last_err: WeatherProviderError | None = None

    for attempt in range(max_attempts):
        try:
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS, context=ssl_ctx) as resp:
                raw_body = resp.read().decode("utf-8")
            try:
                parsed = json.loads(raw_body)
            except json.JSONDecodeError as exc:
                raise WeatherProviderError(
                    provider_name, "INVALID_JSON", f"Malformed JSON payload: {exc.msg}"
                ) from exc
            if not isinstance(parsed, dict):
                raise WeatherProviderError(
                    provider_name, "INVALID_SCHEMA", "Expected JSON object root."
                )
            return parsed

        except WeatherProviderError:
            raise
        except urllib.error.HTTPError as exc:
            code = int(exc.code)
            category = "HTTP_429_RATE_LIMITED" if code == 429 else f"HTTP_{code}"
            last_err = WeatherProviderError(
                provider_name, category, f"HTTP status {code}", http_status=code
            )
            # Do not retry rate-limits or 4xx client errors; fall back immediately
            if code == 429 or (400 <= code < 500):
                break
        except ssl.SSLError as exc:
            last_err = WeatherProviderError(
                provider_name, "TLS_CERTIFICATE_ERROR", str(exc)[:160]
            )
            break
        except (TimeoutError, socket.timeout):
            last_err = WeatherProviderError(
                provider_name, "TIMEOUT", f"Timed out after {REQUEST_TIMEOUT_SECONDS}s"
            )
        except urllib.error.URLError as exc:
            reason = exc.reason
            if isinstance(reason, ssl.SSLError):
                last_err = WeatherProviderError(
                    provider_name, "TLS_CERTIFICATE_ERROR", str(reason)[:160]
                )
                break
            if isinstance(reason, (TimeoutError, socket.timeout)):
                last_err = WeatherProviderError(
                    provider_name, "TIMEOUT", f"Timed out after {REQUEST_TIMEOUT_SECONDS}s"
                )
            else:
                last_err = WeatherProviderError(
                    provider_name, "NETWORK_DNS_ERROR", str(reason)[:160]
                )
        except Exception as exc:
            last_err = WeatherProviderError(
                provider_name, "UNEXPECTED_ERROR", exc.__class__.__name__
            )
            break

        if attempt + 1 >= max_attempts:
            break

    assert last_err is not None
    raise last_err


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


def _parse_open_meteo_payload(payload: dict) -> dict:
    current = payload.get("current")
    if not isinstance(current, dict):
        raise WeatherProviderError(
            "Open-Meteo", "INVALID_SCHEMA", "Missing 'current' block in Open-Meteo response."
        )
    hourly = payload.get("hourly") if isinstance(payload.get("hourly"), dict) else {}
    precip_series = hourly.get("precipitation") if isinstance(hourly.get("precipitation"), list) else []

    raw_rain_1h = current.get("precipitation")
    if raw_rain_1h is None:
        raw_rain_1h = current.get("rain")
    rain_1h_avail = raw_rain_1h is not None
    rain_1h = float(raw_rain_1h) if rain_1h_avail else 0.0

    valid_precip = [float(x) for x in precip_series[:24] if x is not None]
    rain_24h_avail = len(valid_precip) > 0
    rain_24h = round(sum(valid_precip), 2) if rain_24h_avail else 0.0

    raw_wind = current.get("wind_speed_10m")
    wind_avail = raw_wind is not None
    wind_kmh = float(raw_wind) if wind_avail else 0.0

    raw_temp = current.get("temperature_2m")
    temp_avail = raw_temp is not None
    temp_c = float(raw_temp) if temp_avail else None

    if not any([rain_1h_avail, rain_24h_avail, wind_avail, temp_avail]):
        raise WeatherProviderError(
            "Open-Meteo", "INVALID_SCHEMA", "No valid weather readings in Open-Meteo payload."
        )

    observed_at = _parse_iso_utc(current.get("time"))
    return {
        "source_provider": OPEN_METEO_ATTRIBUTION,
        "observed_at": observed_at,
        "rainfall_mm_1h": round(max(0.0, rain_1h), 2),
        "rainfall_mm_24h": max(0.0, rain_24h),
        "wind_speed_kmh": round(max(0.0, wind_kmh), 2),
        "temperature_c": round(temp_c, 2) if temp_c is not None else None,
        "field_availability": {
            "rainfall_1h": rain_1h_avail,
            "rainfall_24h": rain_24h_avail,
            "wind_speed_kmh": wind_avail,
            "temperature_c": temp_avail,
        },
        "raw_current": current,
    }


def _parse_met_norway_payload(payload: dict) -> dict:
    props = payload.get("properties")
    timeseries = props.get("timeseries") if isinstance(props, dict) else None
    if not isinstance(timeseries, list) or not timeseries:
        raise WeatherProviderError(
            "MET Norway", "INVALID_SCHEMA", "Missing 'properties.timeseries' in MET Norway response."
        )

    now = timezone.now()
    # Select the entry closest to current UTC time
    best_entry = min(
        (e for e in timeseries if isinstance(e, dict) and isinstance(e.get("data"), dict)),
        key=lambda e: abs((_parse_iso_utc(e.get("time")) - now).total_seconds()),
        default=None,
    )
    if best_entry is None:
        raise WeatherProviderError(
            "MET Norway", "INVALID_SCHEMA", "No valid timeseries entry in MET Norway response."
        )

    observed_at = _parse_iso_utc(best_entry.get("time"))
    data = best_entry["data"]
    instant_details = (
        data.get("instant", {}).get("details", {})
        if isinstance(data.get("instant"), dict)
        else {}
    )
    if not isinstance(instant_details, dict):
        instant_details = {}

    raw_temp = instant_details.get("air_temperature")
    temp_avail = raw_temp is not None
    temp_c = float(raw_temp) if temp_avail else None

    # MET Norway wind_speed is in m/s -> convert to km/h (x 3.6)
    raw_wind_ms = instant_details.get("wind_speed")
    wind_avail = raw_wind_ms is not None
    wind_kmh = round(max(0.0, float(raw_wind_ms) * 3.6), 2) if wind_avail else 0.0

    next_1h = data.get("next_1_hours", {}) if isinstance(data.get("next_1_hours"), dict) else {}
    next_1h_details = next_1h.get("details", {}) if isinstance(next_1h.get("details"), dict) else {}
    raw_rain_1h = next_1h_details.get("precipitation_amount")
    rain_1h_avail = raw_rain_1h is not None
    rain_1h = round(max(0.0, float(raw_rain_1h)), 2) if rain_1h_avail else 0.0

    # Accumulate up to 24h of hourly precipitation without fabricating missing hours
    rain_24h_samples: list[float] = []
    cutoff_end = observed_at + timedelta(hours=24)
    for entry in timeseries:
        if not isinstance(entry, dict):
            continue
        t = _parse_iso_utc(entry.get("time"))
        if t < observed_at or t >= cutoff_end:
            continue
        ed = entry.get("data") if isinstance(entry.get("data"), dict) else {}
        n1 = ed.get("next_1_hours") if isinstance(ed.get("next_1_hours"), dict) else {}
        n1d = n1.get("details") if isinstance(n1.get("details"), dict) else {}
        amt = n1d.get("precipitation_amount")
        if amt is not None:
            rain_24h_samples.append(max(0.0, float(amt)))

    rain_24h_avail = len(rain_24h_samples) > 0
    rain_24h = round(sum(rain_24h_samples), 2) if rain_24h_avail else 0.0

    if not any([rain_1h_avail, rain_24h_avail, wind_avail, temp_avail]):
        raise WeatherProviderError(
            "MET Norway", "INVALID_SCHEMA", "No valid weather readings in MET Norway payload."
        )

    return {
        "source_provider": MET_NORWAY_ATTRIBUTION,
        "observed_at": observed_at,
        "rainfall_mm_1h": rain_1h,
        "rainfall_mm_24h": rain_24h,
        "wind_speed_kmh": wind_kmh,
        "temperature_c": round(temp_c, 2) if temp_c is not None else None,
        "field_availability": {
            "rainfall_1h": rain_1h_avail,
            "rainfall_24h": rain_24h_avail,
            "wind_speed_kmh": wind_avail,
            "temperature_c": temp_avail,
        },
        "raw_current": {
            "time": best_entry.get("time"),
            "instant": instant_details,
            "next_1_hours": next_1h_details,
        },
    }


def _persist_observation(
    *,
    parsed: dict,
    region_code: str,
    latitude: float,
    longitude: float,
) -> WeatherObservation:
    score, risk_level = compute_deterministic_flood_risk(
        parsed["rainfall_mm_1h"],
        parsed["rainfall_mm_24h"],
        parsed["wind_speed_kmh"],
    )
    obs, _ = WeatherObservation.objects.update_or_create(
        region_code=region_code,
        source_provider=parsed["source_provider"],
        observed_at=parsed["observed_at"],
        defaults={
            "latitude": latitude,
            "longitude": longitude,
            "rainfall_mm_1h": parsed["rainfall_mm_1h"],
            "rainfall_mm_24h": parsed["rainfall_mm_24h"],
            "wind_speed_kmh": parsed["wind_speed_kmh"],
            "temperature_c": parsed["temperature_c"],
            "deterministic_flood_risk_score": score,
            "deterministic_risk_level": risk_level,
            "raw_payload": {
                "current": parsed["raw_current"],
                "attribution": parsed["source_provider"],
                "field_availability": parsed["field_availability"],
            },
            "is_demo_data": False,
        },
    )
    # Refresh fetched_at so cache freshness reflects latest verified live check
    WeatherObservation.objects.filter(pk=obs.pk).update(fetched_at=timezone.now())
    obs.refresh_from_db()
    return obs


def fetch_weather_with_fallback(
    *,
    region_code: str = DEFAULT_REGION_CODE,
    latitude: float = DEFAULT_LAT,
    longitude: float = DEFAULT_LON,
    force: bool = False,
    max_cache_age_minutes: int = MIN_REFRESH_INTERVAL_MINUTES,
) -> WeatherFetchResult:
    """Fetch live weather from Open-Meteo -> MET Norway fallback -> safe cache / UNAVAILABLE."""
    now = timezone.now()
    latest = (
        WeatherObservation.objects.filter(region_code=region_code)
        .order_by("-fetched_at")
        .first()
    )

    if (
        not force
        and latest is not None
        and (now - latest.fetched_at) < timedelta(minutes=max_cache_age_minutes)
    ):
        return WeatherFetchResult(
            observation=latest,
            provider_status="CACHED",
            attribution=latest.source_provider,
            mode="rate_limited_cached",
        )

    errors: list[str] = []

    # 1. Primary Provider: Open-Meteo
    open_meteo_url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={latitude:.4f}&longitude={longitude:.4f}"
        "&current=temperature_2m,rain,precipitation,wind_speed_10m"
        "&hourly=precipitation&forecast_days=1&timezone=UTC"
    )
    try:
        om_payload = _fetch_json(open_meteo_url, "Open-Meteo", max_attempts=2)
        parsed = _parse_open_meteo_payload(om_payload)
        obs = _persist_observation(
            parsed=parsed, region_code=region_code, latitude=latitude, longitude=longitude
        )
        return WeatherFetchResult(
            observation=obs,
            provider_status="LIVE",
            attribution=OPEN_METEO_ATTRIBUTION,
            mode="fetched_live",
        )
    except WeatherProviderError as exc:
        errors.append(exc.safe_summary())
        logger.warning(
            "weather_provider_failed provider=%s http_status=%s category=%s detail=%s fallback=MET_NORWAY",
            exc.provider,
            exc.http_status,
            exc.category,
            exc.detail,
        )

    # 2. Secondary Provider: MET Norway Locationforecast 2.0 (free, no API key)
    met_no_url = (
        "https://api.met.no/weatherapi/locationforecast/2.0/compact"
        f"?lat={latitude:.4f}&lon={longitude:.4f}"
    )
    try:
        met_payload = _fetch_json(met_no_url, "MET Norway", max_attempts=2)
        parsed = _parse_met_norway_payload(met_payload)
        obs = _persist_observation(
            parsed=parsed, region_code=region_code, latitude=latitude, longitude=longitude
        )
        summary = f"{'; '.join(errors)}; MET Norway fallback succeeded"
        logger.info(
            "weather_fallback_succeeded provider=MET_NORWAY primary_error=%s",
            "; ".join(errors),
        )
        return WeatherFetchResult(
            observation=obs,
            provider_status="LIVE",
            attribution=MET_NORWAY_ATTRIBUTION,
            provider_error=summary,
            mode="fetched_live_fallback",
        )
    except WeatherProviderError as exc:
        errors.append(exc.safe_summary())
        logger.warning(
            "weather_provider_failed provider=%s http_status=%s category=%s detail=%s fallback=CACHE cached_available=%s",
            exc.provider,
            exc.http_status,
            exc.category,
            exc.detail,
            latest is not None,
        )

    # 3. Safe Cache Fallback or Explicit UNAVAILABLE
    combined_error = "; ".join(errors)
    if latest is not None:
        return WeatherFetchResult(
            observation=latest,
            provider_status="DEGRADED_CACHED",
            attribution=latest.source_provider,
            provider_error=combined_error,
            degraded_message=(
                "Live weather providers (Open-Meteo and MET Norway) are temporarily unreachable. "
                "Showing last verified cached observation."
            ),
            mode="degraded_cached",
        )

    return WeatherFetchResult(
        observation=None,
        provider_status="UNAVAILABLE",
        attribution=OPEN_METEO_ATTRIBUTION,
        provider_error=combined_error,
        degraded_message=(
            "Live weather providers (Open-Meteo and MET Norway) are currently unavailable "
            "and no cached observation exists."
        ),
        mode="unavailable",
    )


def refresh_open_meteo_observation(
    *,
    region_code: str = DEFAULT_REGION_CODE,
    latitude: float = DEFAULT_LAT,
    longitude: float = DEFAULT_LON,
    force: bool = False,
) -> tuple[WeatherObservation | None, str]:
    """Backward-compatible wrapper returning (observation, mode) or raising on total failure."""
    res = fetch_weather_with_fallback(
        region_code=region_code,
        latitude=latitude,
        longitude=longitude,
        force=force,
        max_cache_age_minutes=MIN_REFRESH_INTERVAL_MINUTES,
    )
    if res.provider_status in ("DEGRADED_CACHED", "UNAVAILABLE"):
        raise RuntimeError(res.provider_error or "Weather providers unavailable.")
    return res.observation, res.mode
