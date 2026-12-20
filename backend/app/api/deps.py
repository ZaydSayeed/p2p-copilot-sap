"""Request dependencies: database session, LLM client, and the current user.

Until Cognito is wired in (governance phase), the user and role come from the X-User and
X-Role headers. Role checks already run on the server, so swapping in verified JWT claims
changes only ``current_user``.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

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
    x_user: str = Header(default="demo.clerk"), x_role: str = Header(default=Role.AP_CLERK)
) -> User:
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
