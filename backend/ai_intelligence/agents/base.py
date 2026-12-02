"""Base agent contract and fault-isolated execution wrapper."""

import logging
from abc import ABC, abstractmethod
from typing import Any, Literal
from django.utils import timezone
from pydantic import BaseModel, Field

logger = logging.getLogger("ai_intelligence")


class AgentOutput(BaseModel):
    """Validated structured contract exchanged between AEGIS agents."""

    agent_name: str
    agent_type: str = "deterministic_algorithmic"
    status: Literal["SUCCESS", "DEGRADED", "FAILED"]
    executed_at: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    findings: dict[str, Any] = Field(default_factory=dict)
    evidence: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    error: str | None = None


class BaseAgent(ABC):
    """Abstract base class for specialized deterministic AEGIS agents."""

    name: str = "base_agent"

    @abstractmethod
    def execute(self, context: dict[str, Any]) -> AgentOutput:
        """Run agent-specific deterministic algorithms on structured context."""

    def safe_run(self, context: dict[str, Any]) -> AgentOutput:
        """Execute with fault isolation so a single agent failure never crashes the backend."""
        started_at = timezone.now().isoformat()
        try:
            result = self.execute(context)
            if not isinstance(result, AgentOutput):
                raise TypeError(f"{self.name} did not return an AgentOutput instance.")
            return result
        except Exception as exc:
            logger.warning(
                "agent_execution_failed agent=%s exc_type=%s",
                self.name,
                type(exc).__name__,
            )
            return AgentOutput(
                agent_name=self.name,
                status="FAILED",
                executed_at=started_at,
                confidence=0.0,
                findings={},
                evidence=[],
                missing_information=[
                    f"{self.name} failed during execution and could not contribute evidence."
                ],
                error=f"{type(exc).__name__}: {str(exc)[:180]}",
            )
