"""Scoped task routes allowing Staff to view/update ONLY their own assigned tasks."""

from __future__ import annotations

from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.models import Task
from app.database.repositories import OperationsRepository
from app.dependencies import get_db, get_request_id, require_roles

router = APIRouter(prefix="/tasks", tags=["Tasks"])


class TaskStatusPatch(BaseModel):
    status: str = Field(..., pattern="^(OPEN|IN_PROGRESS|COMPLETED)$")


@router.get("/mine", response_model=List[Dict[str, Any]])
def list_my_tasks(
    user: Dict[str, Any] = Depends(require_roles("employee", "administrator")),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    if user["role"] == "administrator":
        return OperationsRepository(db).list_tasks()
    return OperationsRepository(db).list_tasks(assigned_employee_id=user["sub"])


@router.patch("/{task_id}/status", response_model=Dict[str, Any])
def update_task_status(
    task_id: str,
    payload: TaskStatusPatch,
    request_id: str = Depends(get_request_id),
    user: Dict[str, Any] = Depends(require_roles("employee", "administrator")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Task '{task_id}' not found.")
    if user["role"] == "employee" and task.assigned_employee_id != user["sub"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Staff members can only update tasks assigned to themselves.",
        )
    old_status = task.status
    task.status = payload.status
    db.commit()
    OperationsRepository(db).log_audit(
        actor_id=user["sub"],
        actor_role=user["role"],
        action="task_status_updated",
        entity_type="task",
        entity_id=task_id,
        details={"old_status": old_status, "new_status": task.status},
        request_id=request_id,
    )
    return {
        "task_id": task.task_id,
        "issue": task.issue,
        "status": task.status,
        "assigned_employee_id": task.assigned_employee_id,
        "asset_id": task.asset_id,
        "priority": task.priority,
    }
