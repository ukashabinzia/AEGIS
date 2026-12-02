"""A. Disaster Monitoring Agent — threshold detection, weighted risk scoring, and trend analysis."""

from typing import Any
from django.utils import timezone
from ai_intelligence.agents.base import AgentOutput, BaseAgent
from core.models import DisasterWarning, WeatherObservation

# Deterministic warning severity boosts
WARNING_SEVERITY_WEIGHT = {
    DisasterWarning.Severity.ADVISORY: 10,
    DisasterWarning.Severity.WATCH: 18,
    DisasterWarning.Severity.WARNING: 25,
    DisasterWarning.Severity.EMERGENCY: 35,
}


class DisasterMonitoringAgent(BaseAgent):
    """Processes existing weather observations and official warnings without fabricating data."""

    name = "disaster_monitoring_agent"

    def execute(self, context: dict[str, Any]) -> AgentOutput:
        now = timezone.now()
        observations = list(WeatherObservation.objects.order_by("-observed_at")[:6])
        active_warnings = list(
            DisasterWarning.objects.filter(
                is_active=True, effective_until__gte=now
            ).order_by("-created_at")[:10]
        )

        evidence: list[str] = []
        missing_info: list[str] = []

        if not observations and not active_warnings:
            missing_info.append(
                "No weather observations or active official disaster warnings are recorded in the database."
            )
            return AgentOutput(
                agent_name=self.name,
                status="DEGRADED",
                executed_at=now.isoformat(),
                confidence=0.25,
                findings={
                    "data_available": False,
                    "record_classification": "PREDICTED_RISK",
                    "risk_score": 0,
                    "risk_level": "UNKNOWN",
                    "trend": "INSUFFICIENT_DATA",
                    "active_warning_count": 0,
                    "active_warnings": [],
                    "threshold_triggers": [],
                },
                evidence=[
                    "No fabricated weather or government alerts were generated; monitoring data is currently empty."
                ],
                missing_information=missing_info,
            )

        # 1. Threshold-based detection & weighted risk scoring from latest observation
        weather_score = 0.0
        threshold_triggers: list[str] = []
        trend = "INSUFFICIENT_DATA"

        if observations:
            latest = observations[0]
            rain_1h_norm = min(1.0, latest.rainfall_mm_1h / 50.0)
            rain_24h_norm = min(1.0, latest.rainfall_mm_24h / 150.0)
            wind_norm = min(1.0, latest.wind_speed_kmh / 100.0)

            weather_score = (
                rain_1h_norm * 40.0 + rain_24h_norm * 35.0 + wind_norm * 15.0
            )

            if latest.rainfall_mm_1h >= 50.0:
                threshold_triggers.append("EXTREME_1H_RAINFALL")
            elif latest.rainfall_mm_1h >= 30.0:
                threshold_triggers.append("HIGH_1H_RAINFALL")
            elif latest.rainfall_mm_1h >= 15.0:
                threshold_triggers.append("MODERATE_1H_RAINFALL")

            if latest.rainfall_mm_24h >= 100.0:
                threshold_triggers.append("HEAVY_24H_ACCUMULATION")
            if latest.wind_speed_kmh >= 60.0:
                threshold_triggers.append("HIGH_WIND_SPEED")

            evidence.append(
                f"Latest weather observation ({latest.region_code}, {latest.source_provider}): "
                f"1h rain={latest.rainfall_mm_1h}mm, 24h rain={latest.rainfall_mm_24h}mm, "
                f"wind={latest.wind_speed_kmh}km/h."
            )

            # 2. Time-series trend analysis when >= 2 historical points exist
            if len(observations) >= 2:
                prev = observations[1]
                delta_rain = latest.rainfall_mm_1h - prev.rainfall_mm_1h
                delta_score = (
                    latest.deterministic_flood_risk_score
                    - prev.deterministic_flood_risk_score
                )
                if delta_rain >= 3.0 or delta_score >= 8:
                    trend = "RISING"
                elif delta_rain <= -3.0 or delta_score <= -8:
                    trend = "FALLING"
                else:
                    trend = "STABLE"
                evidence.append(
                    f"Time-series trend across {len(observations)} observations: {trend} "
                    f"(1h rain delta={delta_rain:+.1f}mm)."
                )
            else:
                missing_info.append(
                    "Only one weather observation exists; historical trend analysis requires >=2 points."
                )
        else:
            missing_info.append("No recent weather observations recorded.")

        # 3. Official warnings boost (kept strictly classified as OFFICIAL_WARNING / PREDICTED_RISK)
        warning_boost = 0
        warning_summaries: list[dict[str, Any]] = []
        for dw in active_warnings:
            warning_boost = max(
                warning_boost, WARNING_SEVERITY_WEIGHT.get(dw.severity, 10)
            )
            warning_summaries.append(
                {
                    "id": str(dw.id),
                    "classification": dw.record_classification,
                    "hazard_type": dw.hazard_type,
                    "severity": dw.severity,
                    "region_code": dw.region_code,
                    "title": dw.title,
                }
            )
            evidence.append(
                f"[{dw.record_classification}] {dw.hazard_type} ({dw.severity}) in {dw.region_code}: {dw.title}"
            )

        total_score = int(round(min(100.0, weather_score + warning_boost)))
        if total_score >= 75:
            risk_level = "EXTREME"
        elif total_score >= 50:
            risk_level = "HIGH"
        elif total_score >= 25:
            risk_level = "MODERATE"
        else:
            risk_level = "LOW"

        confidence = 0.55
        if observations:
            confidence += 0.2
        if len(observations) >= 2:
            confidence += 0.1
        if active_warnings:
            confidence += 0.1

        return AgentOutput(
            agent_name=self.name,
            status="SUCCESS",
            executed_at=now.isoformat(),
            confidence=round(min(0.95, confidence), 2),
            findings={
                "data_available": True,
                "record_classification": (
                    "OFFICIAL_WARNING" if active_warnings else "PREDICTED_RISK"
                ),
                "risk_score": total_score,
                "risk_level": risk_level,
                "trend": trend,
                "threshold_triggers": threshold_triggers,
                "active_warning_count": len(active_warnings),
                "active_warnings": warning_summaries,
            },
            evidence=evidence,
            missing_information=missing_info,
        )
