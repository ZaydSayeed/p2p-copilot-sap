"""Cognito token verification with a locally generated RSA key standing in for the user
pool's signing key, plus the production guard against demo (header) auth."""

import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api import auth
from app.config import get_settings

POOL, CLIENT, REGION = "us-east-1_TestPool1", "test-client-id", "us-east-1"
ISS = f"https://cognito-idp.{REGION}.amazonaws.com/{POOL}"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class FakeJWKS:
    def get_signing_key_from_jwt(self, token):
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key()))
        return jwt.PyJWK(jwk, algorithm="RS256")


def token(key=KEY, **overrides):
    now = int(time.time())
    claims = {
        "sub": "abc-123",
        "email": "alex@ridgeline.example",
        "iss": ISS,
        "aud": CLIENT,
        "token_use": "id",
        "iat": now,
        "exp": now + 3600,
        "cognito:groups": ["ap_clerk"],
        **overrides,
    }
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "test"})


@pytest.fixture(autouse=True)
def cognito(monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "cognito")
    monkeypatch.setenv("COGNITO_USER_POOL_ID", POOL)
    monkeypatch.setenv("COGNITO_APP_CLIENT_ID", CLIENT)
    monkeypatch.setenv("COGNITO_REGION", REGION)
    get_settings.cache_clear()
    monkeypatch.setattr(auth, "_jwks_client", lambda url: FakeJWKS())
    yield
    get_settings.cache_clear()


def test_valid_token_maps_group_to_role():
    assert auth.verify_cognito_token(token()) == ("alex@ridgeline.example", "ap_clerk")
    # the most privileged group wins when a user is in several
    assert (
        auth.verify_cognito_token(token(**{"cognito:groups": ["ap_clerk", "ap_supervisor"]}))[1]
        == "ap_supervisor"
    )


@pytest.mark.parametrize(
    ("make", "status"),
    [
        (lambda: token(exp=int(time.time()) - 10), 401),
        (lambda: token(aud="some-other-app"), 401),
        (lambda: token(iss="https://evil.example"), 401),
        (lambda: token(token_use="access"), 401),
        (lambda: token(key=OTHER_KEY), 401),
        (lambda: token(**{"cognito:groups": ["marketing"]}), 403),
        (lambda: "not-a-jwt", 401),
    ],
)
def test_bad_tokens_are_refused(make, status):
    with pytest.raises(HTTPException) as err:
        auth.verify_cognito_token(make())
    assert err.value.status_code == status


def test_api_requires_a_bearer_token_and_ignores_role_headers():
    from app.main import app

    with TestClient(app) as client:
        assert client.get("/api/kpis", headers={"X-Role": "ap_supervisor"}).status_code == 401
        cfg = client.get("/api/config").json()
        assert cfg["auth_mode"] == "cognito" and cfg["cognito"]["client_id"] == CLIENT


def test_demo_auth_is_refused_in_production(monkeypatch):
    import importlib

    import app.main

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AUTH_MODE", "demo")
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="not allowed in production"):
        importlib.reload(app.main)
    monkeypatch.setenv("APP_ENV", "development")
    get_settings.cache_clear()
    importlib.reload(app.main)
