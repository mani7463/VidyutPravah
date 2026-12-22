"""Base agent abstraction with structured timing, step tracing, and error containment."""

from __future__ import annotations

import logging
import time
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any

from app.schemas.agent_schemas import AgentResult, AgentStepTrace
from app.schemas.common import AgentName, Severity

logger = logging.getLogger(__name__)


def make_action_id(prefix: str = "ACT") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


class BaseAgent(ABC):
    """Abstract base class implemented by all specialized electricity grid agents."""

    name: AgentName

    def run_with_trace(self, context: dict[str, Any]) -> tuple[AgentResult, AgentStepTrace]:
        """Execute the agent safely and return both its result and execution trace."""
        started_at = datetime.now(timezone.utc).isoformat()
        t0 = time.perf_counter()
        try:
            result = self.execute(context)
            duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            result.duration_ms = duration_ms
            trace = AgentStepTrace(
                agent=self.name,
                status=result.status,
                started_at=started_at,
                duration_ms=duration_ms,
                summary=result.summary,
                findings_count=len(result.findings),
                actions_proposed=len(result.proposed_actions),
                data=result.findings,
                error=result.error,
            )
            return result, trace
        except Exception as exc:
            duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            logger.exception("Agent %s failed", self.name.value)
            err_msg = str(exc)
            result = AgentResult(
                agent=self.name,
                status="failed",
                summary=f"{self.name.value} failed: {err_msg}",
                severity=Severity.HIGH,
                confidence=0.0,
                duration_ms=duration_ms,
                error=err_msg,
            )
            trace = AgentStepTrace(
                agent=self.name,
                status="failed",
                started_at=started_at,
                duration_ms=duration_ms,
                summary=result.summary,
                error=err_msg,
            )
            return result, trace

    @abstractmethod
    def execute(self, context: dict[str, Any]) -> AgentResult:
        """Perform agent reasoning using tools and shared orchestrator context."""
