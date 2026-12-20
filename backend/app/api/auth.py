"""Sign-in: verify Amazon Cognito tokens and map Cognito groups to app roles.

AUTH_MODE=cognito (deployed): every request carries ``Authorization: Bearer <ID token>``
from the Cognito Hosted UI. The token's signature is checked against the user pool's
published keys (JWKS), and so are its issuer, audience (the app client), use ("id") and
expiry. The role is the user's Cognito group.

AUTH_MODE=demo (local development only): the user and role come from X-User / X-Role
headers so the app can be tried without an AWS account. Startup refuses demo mode when
APP_ENV is "production".
"""

from __future__ import annotations

from functools import lru_cache

import jwt
from fastapi import HTTPException

from app.config import get_settings

GROUP_PRIORITY = ["ap_supervisor", "auditor", "procurement_manager", "ap_clerk"]


@lru_cache
def _jwks_client(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, cache_keys=True, lifespan=3600)


def issuer() -> str:
    s = get_settings()
    return f"https://cognito-idp.{s.cognito_region}.amazonaws.com/{s.cognito_user_pool_id}"


def verify_cognito_token(token: str) -> tuple[str, str]:
    """Return (username, role) or raise 401/403."""
    s = get_settings()
    try:
        key = _jwks_client(f"{issuer()}/.well-known/jwks.json").get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            key.key,
            algorithms=["RS256"],
            audience=s.cognito_app_client_id,
            issuer=issuer(),
            options={"require": ["exp", "iat", "iss", "aud", "token_use"]},
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(401, f"invalid token: {exc}") from exc
    if claims.get("token_use") != "id":
        raise HTTPException(401, "an ID token is required")
    groups = claims.get("cognito:groups", [])
    role = next((g for g in GROUP_PRIORITY if g in groups), None)
    if role is None:
        raise HTTPException(403, "your account is not in any P2P Copilot group")
    username = claims.get("email") or claims.get("cognito:username") or claims["sub"]
    return username, role
