"""Mocked unit & API tests for Open-Meteo + MET Norway weather fallback and observability."""

from datetime import timedelta
import io
import json
import ssl
import urllib.error
from unittest.mock import patch

from django.utils import timezone
from rest_framework.test import APITestCase

from core.models import WeatherObservation
from core.weather_service import (
    DEFAULT_LAT,
    DEFAULT_LON,
    DEFAULT_REGION_CODE,
    MET_NORWAY_ATTRIBUTION,
    OPEN_METEO_ATTRIBUTION,
)


class _MockHttpResponse:
    def __init__(self, payload: dict):
        self._data = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return False


def _open_meteo_ok_payload(now_iso: str) -> dict:
    return {
        "current": {
            "time": now_iso,
            "temperature_2m": 21.5,
            "rain": 0.4,
            "precipitation": 0.4,
            "wind_speed_10m": 12.6,
        },
        "hourly": {"precipitation": [0.4, 0.2, 0.0, 1.0]},
    }


def _met_norway_ok_payload(now_iso: str, include_optional: bool = True) -> dict:
    instant_details = {"air_temperature": 18.2}
    if include_optional:
        instant_details["wind_speed"] = 5.0  # 5.0 m/s == 18.0 km/h
    entry_data: dict = {"instant": {"details": instant_details}}
    if include_optional:
        entry_data["next_1_hours"] = {"details": {"precipitation_amount": 1.2}}
    return {
        "properties": {
            "timeseries": [
                {"time": now_iso, "data": entry_data},
            ]
        }
    }


class WeatherServiceReliabilityTests(APITestCase):
    def setUp(self):
        WeatherObservation.objects.all().delete()

    @patch("core.weather_service.urllib.request.urlopen")
    def test_01_open_meteo_succeeds_without_calling_fallback(self, mock_urlopen):
        now_iso = timezone.now().replace(microsecond=0).isoformat().replace("+00:00", "Z")
        mock_urlopen.return_value = _MockHttpResponse(_open_meteo_ok_payload(now_iso))

        resp = self.client.get("/api/v1/monitoring/weather/")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["provider_status"], "LIVE")
        self.assertEqual(data["attribution"], OPEN_METEO_ATTRIBUTION)
        self.assertEqual(data["classification"], "FORECAST_RISK")
        self.assertEqual(data["count"], 1)
        self.assertEqual(mock_urlopen.call_count, 1)
        self.assertIn("api.open-meteo.com", mock_urlopen.call_args[0][0].full_url)

    @patch("core.weather_service.urllib.request.urlopen")
    def test_02_open_meteo_http_429_triggers_met_norway_fallback(self, mock_urlopen):
        now_iso = timezone.now().replace(microsecond=0).isoformat().replace("+00:00", "Z")
        http_429 = urllib.error.HTTPError(
            "https://api.open-meteo.com/v1/forecast", 429, "Too Many Requests", {}, io.BytesIO(b"")
        )
        mock_urlopen.side_effect = [
            http_429,
            _MockHttpResponse(_met_norway_ok_payload(now_iso, include_optional=True)),
        ]

        with self.assertLogs("core.weather", level="WARNING") as logs:
            resp = self.client.get("/api/v1/monitoring/weather/")

        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["provider_status"], "LIVE")
        self.assertEqual(data["attribution"], MET_NORWAY_ATTRIBUTION)
        self.assertIn("429", data["provider_error"])
        self.assertIn("MET Norway fallback succeeded", data["provider_error"])
        self.assertTrue(any("HTTP_429_RATE_LIMITED" in line for line in logs.output))

        obs = data["results"][0]
        self.assertEqual(obs["source_provider"], MET_NORWAY_ATTRIBUTION)
        self.assertAlmostEqual(obs["temperature_c"], 18.2, places=1)
        # 5.0 m/s * 3.6 = 18.0 km/h
        self.assertAlmostEqual(obs["wind_speed_kmh"], 18.0, places=1)
        self.assertAlmostEqual(obs["rainfall_mm_1h"], 1.2, places=1)

    @patch("core.weather_service.urllib.request.urlopen")
    def test_03_open_meteo_tls_error_attempts_met_norway_fallback(self, mock_urlopen):
        now_iso = timezone.now().replace(microsecond=0).isoformat().replace("+00:00", "Z")
        tls_err = urllib.error.URLError(ssl.SSLError("CERTIFICATE_VERIFY_FAILED"))
        mock_urlopen.side_effect = [
            tls_err,
            _MockHttpResponse(_met_norway_ok_payload(now_iso, include_optional=True)),
        ]

        resp = self.client.get("/api/v1/monitoring/weather/")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["provider_status"], "LIVE")
        self.assertIn("TLS_CERTIFICATE_ERROR", data["provider_error"])
        self.assertEqual(data["attribution"], MET_NORWAY_ATTRIBUTION)

    @patch("core.weather_service.urllib.request.urlopen")
    def test_04_met_norway_missing_optional_fields_marks_unavailable_not_fabricated(self, mock_urlopen):
        now_iso = timezone.now().replace(microsecond=0).isoformat().replace("+00:00", "Z")
        http_429 = urllib.error.HTTPError(
            "https://api.open-meteo.com/v1/forecast", 429, "Too Many Requests", {}, io.BytesIO(b"")
        )
        mock_urlopen.side_effect = [
            http_429,
            _MockHttpResponse(_met_norway_ok_payload(now_iso, include_optional=False)),
        ]

        resp = self.client.get("/api/v1/monitoring/weather/")
        self.assertEqual(resp.status_code, 200)
        obs = resp.json()["results"][0]
        self.assertTrue(obs["field_availability"]["temperature_c"])
        self.assertFalse(obs["field_availability"]["rainfall_1h"])
        self.assertFalse(obs["field_availability"]["rainfall_24h"])
        self.assertFalse(obs["field_availability"]["wind_speed_kmh"])

    @patch("core.weather_service.urllib.request.urlopen")
    def test_05_both_providers_fail_with_stale_cache_returns_degraded_cached(self, mock_urlopen):
        old_time = timezone.now() - timedelta(hours=3)
        obs = WeatherObservation.objects.create(
            region_code=DEFAULT_REGION_CODE,
            source_provider=OPEN_METEO_ATTRIBUTION,
            latitude=DEFAULT_LAT,
            longitude=DEFAULT_LON,
            observed_at=old_time,
            rainfall_mm_1h=0.2,
            rainfall_mm_24h=2.0,
            wind_speed_kmh=8.0,
            temperature_c=15.0,
            deterministic_flood_risk_score=3,
            deterministic_risk_level=WeatherObservation.RiskLevel.LOW,
        )
        WeatherObservation.objects.filter(pk=obs.pk).update(fetched_at=old_time)

        mock_urlopen.side_effect = urllib.error.URLError("DNS lookup failed")

        resp = self.client.get("/api/v1/monitoring/weather/")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["provider_status"], "DEGRADED_CACHED")
        self.assertIn("Open-Meteo", data["provider_error"])
        self.assertIn("MET Norway", data["provider_error"])
        self.assertTrue(data["degraded_message"])
        self.assertEqual(data["count"], 1)
        self.assertGreaterEqual(data["observation_age_minutes"], 170)

    @patch("core.weather_service.urllib.request.urlopen")
    def test_06_both_providers_fail_without_cache_returns_unavailable(self, mock_urlopen):
        mock_urlopen.side_effect = TimeoutError("timed out")

        resp = self.client.get("/api/v1/monitoring/weather/")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["provider_status"], "UNAVAILABLE")
        self.assertEqual(data["count"], 0)
        self.assertEqual(data["results"], [])
        self.assertIn("TIMEOUT", data["provider_error"])
        self.assertTrue(data["degraded_message"])

    @patch("core.weather_service.urllib.request.urlopen")
    def test_07_fresh_cache_returns_cached_never_labeled_live(self, mock_urlopen):
        recent = timezone.now() - timedelta(minutes=5)
        obs = WeatherObservation.objects.create(
            region_code=DEFAULT_REGION_CODE,
            source_provider=OPEN_METEO_ATTRIBUTION,
            latitude=DEFAULT_LAT,
            longitude=DEFAULT_LON,
            observed_at=recent,
            rainfall_mm_1h=0.0,
            rainfall_mm_24h=0.0,
            wind_speed_kmh=5.0,
            temperature_c=19.0,
            deterministic_flood_risk_score=1,
            deterministic_risk_level=WeatherObservation.RiskLevel.LOW,
        )
        WeatherObservation.objects.filter(pk=obs.pk).update(fetched_at=recent)

        resp = self.client.get("/api/v1/monitoring/weather/")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["provider_status"], "CACHED")
        self.assertEqual(mock_urlopen.call_count, 0)
