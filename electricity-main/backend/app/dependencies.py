from typing import Any, Dict, Generator, Optional

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.clients.agent_client import AgentClient
from app.clients.rag_client import RagClient
from app.config import Settings, get_settings
from app.database.connection import get_session
from app.utils.auth import decode_access_token


def get_db() -> Generator[Session, None, None]:
    yield from get_session()


def get_request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "req-unknown")


def get_agent_client(settings: Settings = Depends(get_settings)) -> AgentClient:
    return AgentClient(settings)


def get_rag_client(settings: Settings = Depends(get_settings)) -> RagClient:
    return RagClient(settings)


def get_optional_user(
    authorization: Optional[str] = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> Optional[Dict[str, Any]]:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization[7:].strip()
    return decode_access_token(token, settings.jwt_secret_key)


def get_current_user(
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
) -> Dict[str, Any]:
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please log in.",
        )
    return user


def require_roles(*allowed_roles: str):
    def _guard(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
        role = str(user.get("role", "")).lower()
        if role not in {r.lower() for r in allowed_roles}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{role}' is not permitted for this action.",
            )
        return user

    return _guard


def verify_internal_service_token(
    x_service_token: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> None:
    expected = settings.internal_service_token
    if not expected and not settings.enforce_internal_auth:
        return
    if not expected and settings.enforce_internal_auth:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Internal service authentication is enabled but token is not configured.",
        )
    provided = x_service_token
    if not provided and authorization and authorization.lower().startswith("bearer "):
        provided = authorization[7:].strip()
    if not provided or provided != expected:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing internal service token.",
        )
