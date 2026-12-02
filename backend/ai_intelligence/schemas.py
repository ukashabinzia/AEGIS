"""Strict Pydantic validation schemas for structured Gemini/ADK triage output."""

import json
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from ai_intelligence.exceptions import InvalidAIOutputError

MAX_RAW_RESPONSE_BYTES = 16_384  # 16 KB ceiling to guard against runaway responses

AllowedUrgency = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]


class GeminiRequiredResourceSchema(BaseModel):
    """Outbound Gemini v1beta-compatible resource schema (no additionalProperties)."""

    resource_type: str = Field(..., min_length=2, max_length=64)
    quantity: int = Field(..., ge=1, le=100)
    reason: str = Field(..., min_length=2, max_length=300)


class GeminiTriageOutputSchema(BaseModel):
    """Outbound Gemini v1beta-compatible response schema (omits additionalProperties=False).

    Strict local validation (including extra='forbid') is enforced separately by
    TriageAssessmentOutput in parse_and_validate_triage_output().
    """

    assessment: str = Field(..., min_length=5, max_length=600)
    suggested_urgency: AllowedUrgency
    reasoning: str = Field(..., min_length=5, max_length=1200)
    potential_risks: list[str] = Field(default_factory=list, max_length=12)
    recommended_actions: list[str] = Field(default_factory=list, max_length=12)
    required_resources: list[GeminiRequiredResourceSchema] = Field(
        default_factory=list, max_length=10
    )
    confidence: float = Field(..., ge=0.0, le=1.0)
    missing_information: list[str] = Field(default_factory=list, max_length=12)
    safety_notes: list[str] = Field(default_factory=list, max_length=12)


class RequiredResourceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resource_type: str = Field(..., min_length=2, max_length=64)
    quantity: int = Field(..., ge=1, le=100)
    reason: str = Field(..., min_length=2, max_length=300)


class TriageAssessmentOutput(BaseModel):
    """Validated structured JSON contract returned by the Incident Triage Agent."""

    model_config = ConfigDict(extra="forbid")

    assessment: str = Field(..., min_length=5, max_length=600)
    suggested_urgency: AllowedUrgency
    reasoning: str = Field(..., min_length=5, max_length=1200)
    potential_risks: list[str] = Field(default_factory=list, max_length=12)
    recommended_actions: list[str] = Field(default_factory=list, max_length=12)
    required_resources: list[RequiredResourceItem] = Field(
        default_factory=list, max_length=10
    )
    confidence: float = Field(..., ge=0.0, le=1.0)
    missing_information: list[str] = Field(default_factory=list, max_length=12)
    safety_notes: list[str] = Field(default_factory=list, max_length=12)

    @field_validator(
        "potential_risks",
        "recommended_actions",
        "missing_information",
        "safety_notes",
    )
    @classmethod
    def validate_string_items(cls, items: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in items:
            if not isinstance(item, str):
                raise ValueError("List items must be strings.")
            text = item.strip()
            if not text:
                continue
            if len(text) > 300:
                raise ValueError("Individual list item exceeds 300 characters.")
            cleaned.append(text)
        return cleaned


def parse_and_validate_triage_output(raw_text: str) -> TriageAssessmentOutput:
    """Parse raw JSON text from Gemini/ADK and enforce strict schema + size validation."""
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise InvalidAIOutputError("AI agent returned an empty response.")

    raw_bytes = raw_text.encode("utf-8")
    if len(raw_bytes) > MAX_RAW_RESPONSE_BYTES:
        raise InvalidAIOutputError(
            f"AI response exceeded maximum allowed size ({MAX_RAW_RESPONSE_BYTES} bytes)."
        )

    cleaned = raw_text.strip()
    # Gracefully unwrap markdown ```json ... ``` fences if the model adds them
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()

    try:
        parsed_json = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise InvalidAIOutputError(f"AI response was not valid JSON: {exc.msg}") from exc

    if not isinstance(parsed_json, dict):
        raise InvalidAIOutputError("AI response JSON root must be an object.")

    try:
        return TriageAssessmentOutput.model_validate(parsed_json)
    except ValidationError as exc:
        error_summary = "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}"
            for err in exc.errors()[:5]
        )
        raise InvalidAIOutputError(
            f"AI response failed schema validation: {error_summary}"
        ) from exc
