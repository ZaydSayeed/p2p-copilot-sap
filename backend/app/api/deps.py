"""Request dependencies: database session, LLM client, and the current user.

The user comes from a verified Cognito ID token (AUTH_MODE=cognito) or, for local
development, from the X-User / X-Role headers (AUTH_MODE=demo). See app/api/auth.py.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.api.auth import verify_cognito_token
from app.config import get_settings
from app.db.session import get_engine, make_session_factory
from app.llm import LLMClient, get_llm_client


class Role(StrEnum):
    AP_CLERK = "ap_clerk"
    AP_SUPERVISOR = "ap_supervisor"
    PROCUREMENT_MANAGER = "procurement_manager"
    AUDITOR = "auditor"


@dataclass(frozen=True)
class User:
    username: str
    role: Role

    @property
    def sees_bank_details(self) -> bool:
        return self.role in (Role.AP_SUPERVISOR, Role.AUDITOR)


def get_session() -> Iterator[Session]:
    session = make_session_factory(get_engine())()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_llm() -> LLMClient:
    return get_llm_client()


def current_user(
    authorization: str | None = Header(default=None),
    x_user: str = Header(default="demo.clerk"),
    x_role: str = Header(default=Role.AP_CLERK),
) -> User:
    if get_settings().auth_mode == "cognito":
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(401, "sign in required", headers={"WWW-Authenticate": "Bearer"})
        username, role = verify_cognito_token(authorization.split(" ", 1)[1])
        return User(username, Role(role))
    try:
        return User(x_user, Role(x_role))
    except ValueError as exc:
        raise HTTPException(403, f"unknown role '{x_role}'") from exc


def require(*roles: Role):
    def check(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, f"role {user.role} may not do this")
        return user

    return check
