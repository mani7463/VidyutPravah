from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database.repositories import AuthRepository, ConsumerRepository, OperationsRepository
from app.dependencies import get_current_user, get_db, get_request_id
from app.utils.auth import create_access_token, verify_password

router = APIRouter(prefix="/auth", tags=["Authentication"])


class LoginRequest(BaseModel):
    identifier: str = Field(..., min_length=1, description="service_number / employee_id / admin_id or email")
    password: str = Field(..., min_length=1)


def _issue_session(
    settings: Settings,
    sub: str,
    role: str,
    profile: Dict[str, Any],
) -> Dict[str, Any]:
    token = create_access_token(
        subject=sub,
        role=role,
        secret_key=settings.jwt_secret_key,
        extra={"name": profile.get("name", sub)},
        expires_in_seconds=settings.jwt_expires_seconds,
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "role": role,
        "user": profile,
    }


@router.post("/consumer/login")
def consumer_login(
    payload: LoginRequest,
    request_id: str = Depends(get_request_id),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Dict[str, Any]:
    repo = AuthRepository(db)
    consumer = repo.get_consumer(payload.identifier)
    if not consumer or not verify_password(payload.password, consumer.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid service number or password.",
        )
    profile = {
        "id": consumer.service_number,
        "service_number": consumer.service_number,
        "name": consumer.name,
        "masked_name": consumer.masked_name,
        "substation_id": consumer.substation_id,
        "feeder_id": consumer.baseline_feeder_id,
        "transformer_id": consumer.transformer_id,
        "area": consumer.area,
        "consumer_category": consumer.consumer_category,
        "connection_phase": consumer.connection_phase,
        "sanctioned_load_kw": consumer.sanctioned_load_kw,
        "connection_status": consumer.connection_status,
        "latitude": consumer.latitude,
        "longitude": consumer.longitude,
    }
    OperationsRepository(db).log_audit(
        actor_id=consumer.service_number,
        actor_role="customer",
        action="login",
        request_id=request_id,
    )
    return _issue_session(settings, consumer.service_number, "customer", profile)


@router.post("/employee/login")
def employee_login(
    payload: LoginRequest,
    request_id: str = Depends(get_request_id),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Dict[str, Any]:
    repo = AuthRepository(db)
    emp = repo.get_employee(payload.identifier)
    if not emp or not verify_password(payload.password, emp.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid employee ID or password.",
        )
    profile = {
        "id": emp.employee_id,
        "employee_id": emp.employee_id,
        "name": emp.name,
        "substation_id": emp.substation_id,
        "role_title": emp.role,
        "qualification_level": emp.qualification_level,
        "availability_status": emp.availability_status,
        "shift": emp.shift,
    }
    OperationsRepository(db).log_audit(
        actor_id=emp.employee_id,
        actor_role="employee",
        action="login",
        request_id=request_id,
    )
    return _issue_session(settings, emp.employee_id, "employee", profile)


@router.post("/admin/login")
def admin_login(
    payload: LoginRequest,
    request_id: str = Depends(get_request_id),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Dict[str, Any]:
    repo = AuthRepository(db)
    admin = repo.get_admin(payload.identifier)
    if not admin or not verify_password(payload.password, admin.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid administrator credentials.",
        )
    profile = {
        "id": admin.admin_id,
        "admin_id": admin.admin_id,
        "name": admin.name,
        "email": admin.email,
        "designation": "Chief Grid Administrator",
    }
    OperationsRepository(db).log_audit(
        actor_id=admin.admin_id,
        actor_role="administrator",
        action="login",
        request_id=request_id,
    )
    return _issue_session(settings, admin.admin_id, "administrator", profile)


@router.get("/me")
def get_me(
    user: Dict[str, Any] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    role = user.get("role")
    sub = user.get("sub", "")
    if role == "customer":
        c = ConsumerRepository(db).get_by_service_number(sub)
        if c:
            return {"role": role, "user": ConsumerRepository.to_masked_dict(c)}
    return {"role": role, "user": {"id": sub, "name": user.get("name", sub)}}
