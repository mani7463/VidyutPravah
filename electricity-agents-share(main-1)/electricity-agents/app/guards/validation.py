"""Input and proposed-action validation guardrails."""

from __future__ import annotations

import re

from app.config import get_settings
from app.database.kurnool_repository import NetworkRiskRepository
from app.database.repository import ElectricityRepository
from app.schemas.agent_schemas import AgentRunRequest
from app.schemas.common import Severity, WorkflowMode
from app.schemas.domain_schemas import ProposedAction
from app.schemas.guard_schemas import ValidationIssue, ValidationResult

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def sanitize_text(text: str, max_len: int = 1500) -> str:
    """Strip unsafe control characters and bound length."""
    cleaned = _CONTROL_CHARS_RE.sub(" ", text or "").strip()
    return cleaned[:max_len]


class ValidationGuard:
    """Validates operator run requests, telemetry bounds, and agent proposed actions."""

    def __init__(self, repo: ElectricityRepository | None = None) -> None:
        self.repo = repo or ElectricityRepository()
        self.settings = get_settings()

    def validate_run_request(self, request: AgentRunRequest) -> ValidationResult:
        issues: list[ValidationIssue] = []
        warnings: list[ValidationIssue] = []

        if request.horizon_hours < 1 or request.horizon_hours > self.settings.forecast_horizon_max_hours:
            issues.append(
                ValidationIssue(
                    field="horizon_hours",
                    code="HORIZON_OUT_OF_RANGE",
                    message=(
                        f"horizon_hours must be between 1 and "
                        f"{self.settings.forecast_horizon_max_hours}."
                    ),
                    severity=Severity.HIGH,
                )
            )

        if request.asset_id is not None:
            asset = self.repo.get_asset(request.asset_id)
            if asset is None:
                net_repo = NetworkRiskRepository(db_path=self.repo.db_path)
                is_kurnool_asset = False
                try:
                    is_kurnool_asset = (
                        net_repo.get_feeder(request.asset_id) is not None
                        or net_repo.get_transformer(request.asset_id) is not None
                    )
                except Exception:
                    is_kurnool_asset = False
                allow_custom = request.mode in {
                    WorkflowMode.OVERLOAD_MITIGATION,
                    WorkflowMode.METER_HEALTH_ANALYSIS,
                }
                if not is_kurnool_asset and not allow_custom:
                    issues.append(
                        ValidationIssue(
                            field="asset_id",
                            code="ASSET_NOT_FOUND",
                            message=f"Asset '{request.asset_id}' does not exist in inventory.",
                            severity=Severity.HIGH,
                        )
                    )

        if request.outage_id is not None and self.repo.get_outage(request.outage_id) is None:
            issues.append(
                ValidationIssue(
                    field="outage_id",
                    code="OUTAGE_NOT_FOUND",
                    message=f"Outage '{request.outage_id}' does not exist.",
                    severity=Severity.HIGH,
                )
            )

        if request.query and len(request.query) > 1200:
            warnings.append(
                ValidationIssue(
                    field="query",
                    code="QUERY_TRUNCATED_WARNING",
                    message="Query is lengthy and was sanitized.",
                    severity=Severity.LOW,
                )
            )

        return ValidationResult(
            is_valid=len(issues) == 0,
            issues=issues,
            warnings=warnings,
        )

    def validate_actions(self, actions: list[ProposedAction]) -> ValidationResult:
        issues: list[ValidationIssue] = []
        warnings: list[ValidationIssue] = []

        for action in actions:
            if action.target_asset_id and self.repo.get_asset(action.target_asset_id) is None:
                issues.append(
                    ValidationIssue(
                        field=f"action:{action.action_id}.target_asset_id",
                        code="TARGET_ASSET_MISSING",
                        message=f"Target asset '{action.target_asset_id}' not found.",
                        severity=Severity.HIGH,
                    )
                )
            if action.target_crew_id and self.repo.get_crew(action.target_crew_id) is None:
                issues.append(
                    ValidationIssue(
                        field=f"action:{action.action_id}.target_crew_id",
                        code="TARGET_CREW_MISSING",
                        message=f"Target crew '{action.target_crew_id}' not found.",
                        severity=Severity.HIGH,
                    )
                )
            if not (0.0 <= action.confidence <= 1.0):
                issues.append(
                    ValidationIssue(
                        field=f"action:{action.action_id}.confidence",
                        code="INVALID_CONFIDENCE",
                        message="Confidence must be in [0.0, 1.0].",
                        severity=Severity.MEDIUM,
                    )
                )
            if action.confidence < self.settings.dispatch_confidence_threshold:
                warnings.append(
                    ValidationIssue(
                        field=f"action:{action.action_id}.confidence",
                        code="LOW_CONFIDENCE",
                        message=(
                            f"Action '{action.title}' has low confidence "
                            f"({action.confidence:.2f} < {self.settings.dispatch_confidence_threshold:.2f})."
                        ),
                        severity=Severity.MEDIUM,
                    )
                )

        return ValidationResult(
            is_valid=len(issues) == 0,
            issues=issues,
            warnings=warnings,
        )
