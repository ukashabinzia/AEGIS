"""Google ADK Incident Triage Agent factory and controlled execution helper."""

import asyncio
import json
import logging
import os
import re
import time
import uuid

from django.conf import settings
from google.adk.agents import LlmAgent
from google.adk.runners import InMemoryRunner
from google.genai import types

from ai_intelligence.exceptions import (
    AIModelError,
    AINetworkError,
    AIQuotaExceededError,
    AITimeoutError,
    MissingApiKeyError,
)
from ai_intelligence.prompts import TRIAGE_AGENT_INSTRUCTION
from ai_intelligence.schemas import GeminiTriageOutputSchema

logger = logging.getLogger("ai_intelligence")

TRIAGE_AGENT_NAME = "aegis_incident_triage_agent"
ADK_APP_NAME = "aegis_emergency_intelligence"


def get_ai_runtime_config() -> dict:
    """Read current Gemini/ADK settings from Django settings without exposing secrets.

    Uses Django `settings.GOOGLE_API_KEY` as the single source of truth (populated from
    environment/.env in config/settings.py), so `@override_settings(GOOGLE_API_KEY="")`
    reliably simulates an unconfigured state without leaking process environment keys.
    """
    if hasattr(settings, "GOOGLE_API_KEY"):
        api_key = getattr(settings, "GOOGLE_API_KEY") or ""
    else:
        api_key = os.environ.get("GOOGLE_API_KEY", "")
    model = getattr(settings, "GEMINI_MODEL", "gemini-3.8-flash")
    temperature = float(getattr(settings, "GEMINI_TEMPERATURE", 0.2))
    timeout = float(getattr(settings, "GEMINI_TIMEOUT", 30.0))
    max_retries = int(getattr(settings, "GEMINI_MAX_RETRIES", 2))
    return {
        "api_key_present": bool(api_key.strip()),
        "api_key": api_key.strip(),
        "model": model,
        "temperature": temperature,
        "timeout": timeout,
        "max_retries": max(0, min(max_retries, 3)),
    }


def build_triage_agent(model_name: str, temperature: float) -> LlmAgent:
    """Create the Google ADK Incident Triage LlmAgent with Gemini v1beta-compatible JSON schema."""
    return LlmAgent(
        name=TRIAGE_AGENT_NAME,
        model=model_name,
        description="Analyses emergency incident context and produces structured triage assessments.",
        instruction=TRIAGE_AGENT_INSTRUCTION,
        output_schema=GeminiTriageOutputSchema,
        generate_content_config=types.GenerateContentConfig(
            temperature=temperature,
            response_mime_type="application/json",
        ),
    )


async def _run_adk_triage_once(
    context_payload: dict,
    model_name: str,
    temperature: float,
    timeout_seconds: float,
) -> str:
    """Execute one ADK InMemoryRunner turn for the Incident Triage Agent with a hard timeout."""
    agent = build_triage_agent(model_name=model_name, temperature=temperature)
    runner = InMemoryRunner(agent=agent, app_name=ADK_APP_NAME)
    user_id = "aegis_orchestrator"
    session_id = f"triage_{uuid.uuid4().hex}"

    await runner.session_service.create_session(
        app_name=ADK_APP_NAME,
        user_id=user_id,
        session_id=session_id,
    )

    prompt_text = (
        "Analyze the following structured AEGIS emergency incident context and return ONLY "
        "the required JSON triage assessment.\n\n"
        f"{json.dumps(context_payload, ensure_ascii=False)}"
    )
    user_message = types.Content(
        role="user",
        parts=[types.Part.from_text(text=prompt_text)],
    )

    async def _collect_final_text() -> str:
        final_text = ""
        async for event in runner.run_async(
            user_id=user_id,
            session_id=session_id,
            new_message=user_message,
        ):
            if event.content and event.content.parts:
                part_texts = [
                    p.text for p in event.content.parts if getattr(p, "text", None)
                ]
                if part_texts:
                    final_text = "".join(part_texts)
        return final_text

    return await asyncio.wait_for(_collect_final_text(), timeout=timeout_seconds)


def _extract_safe_upstream_diagnostics(exc: Exception, api_key: str = "") -> dict:
    """Extract safe, redacted upstream error metadata for structured logging."""
    raw_msg = getattr(exc, "message", None) or str(exc) or ""
    if api_key:
        raw_msg = raw_msg.replace(api_key, "[REDACTED]")
    # Redact any Google API key-like tokens defensively
    raw_msg = re.sub(r"AIza[0-9A-Za-z\-_]{10,}", "[REDACTED]", raw_msg)
    short_reason = " ".join(raw_msg.split())[:220]
    return {
        "upstream_exc_type": type(exc).__name__,
        "upstream_http_status": getattr(exc, "code", None),
        "upstream_api_status": getattr(exc, "status", None),
        "safe_reason": short_reason,
    }


def _classify_provider_exception(exc: Exception, model_name: str) -> tuple[Exception, bool]:
    """Map raw ADK/Gemini exceptions to safe AEGIS errors and indicate if retryable."""
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        return (
            AITimeoutError(
                "Gemini triage request timed out. Please retry or check network connectivity."
            ),
            True,
        )

    http_code = getattr(exc, "code", None)
    api_status = str(getattr(exc, "status", "") or "").upper()
    msg = str(exc)
    lower = msg.lower()

    if http_code == 429 or api_status == "RESOURCE_EXHAUSTED" or "429" in lower or "quota" in lower or "resource_exhausted" in lower or "rate limit" in lower:
        return (
            AIQuotaExceededError(
                "Gemini API quota or rate limit exceeded. Wait and retry or check your API plan."
            ),
            False,
        )

    if http_code == 404 or api_status == "NOT_FOUND" or "404" in lower or "not found" in lower or "unsupported model" in lower or "is not supported" in lower:
        return (
            AIModelError(
                f"Configured Gemini model '{model_name}' is unavailable for this API. "
                "Update GEMINI_MODEL in backend/.env to a supported model without changing code."
            ),
            False,
        )

    if http_code in (401, 403) or api_status in ("UNAUTHENTICATED", "PERMISSION_DENIED") or "401" in lower or "403" in lower or "api key" in lower or "permission_denied" in lower:
        return (
            AIModelError(
                "Gemini API rejected authentication or permissions. Verify GOOGLE_API_KEY in backend/.env.",
                http_status=502,
            ),
            False,
        )

    if http_code == 400 or api_status == "INVALID_ARGUMENT" or "invalid_argument" in lower:
        return (
            AIModelError(
                f"Gemini API rejected the request parameters for model '{model_name}' (HTTP 400 INVALID_ARGUMENT).",
                http_status=502,
            ),
            False,
        )

    if http_code in (500, 502, 503, 504) or any(
        token in lower
        for token in ("503", "500", "502", "504", "connection", "network", "dns", "temporarily unavailable")
    ):
        return (
            AINetworkError(
                "Transient network or upstream service failure communicating with Gemini API."
            ),
            True,
        )

    return (
        AIModelError(
            f"Gemini model '{model_name}' failed to process the triage request."
        ),
        False,
    )


def invoke_triage_agent(context_payload: dict) -> tuple[str, str]:
    """Run the ADK Incident Triage Agent with bounded retries for transient errors only.

    Returns (raw_json_text, model_name).
    """
    cfg = get_ai_runtime_config()
    if not cfg["api_key_present"]:
        raise MissingApiKeyError(
            "GOOGLE_API_KEY is not configured. Set GOOGLE_API_KEY in backend/.env to enable AI analysis."
        )

    # Ensure google-genai picks up the configured key without ever logging it
    os.environ["GOOGLE_API_KEY"] = cfg["api_key"]
    model_name = cfg["model"]
    max_attempts = 1 + cfg["max_retries"]

    last_error: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            raw_text = asyncio.run(
                _run_adk_triage_once(
                    context_payload=context_payload,
                    model_name=model_name,
                    temperature=cfg["temperature"],
                    timeout_seconds=cfg["timeout"],
                )
            )
            return raw_text, model_name
        except Exception as exc:
            mapped_error, is_retryable = _classify_provider_exception(exc, model_name)
            diag = _extract_safe_upstream_diagnostics(exc, api_key=cfg["api_key"])
            last_error = mapped_error
            logger.warning(
                "triage_agent_call_failed attempt=%s/%s model=%s error_code=%s retryable=%s "
                "upstream_exc_type=%s upstream_http_status=%s upstream_api_status=%s safe_reason=%r",
                attempt,
                max_attempts,
                model_name,
                getattr(mapped_error, "code", "UNKNOWN"),
                is_retryable,
                diag["upstream_exc_type"],
                diag["upstream_http_status"],
                diag["upstream_api_status"],
                diag["safe_reason"],
            )
            if not is_retryable or attempt >= max_attempts:
                raise mapped_error from None
            time.sleep(0.5 * attempt)

    raise last_error or AIModelError("Unexpected AI execution failure.")
