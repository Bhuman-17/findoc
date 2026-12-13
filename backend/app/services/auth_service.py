from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional

import requests
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt  # PyJWT (python-jose replaced 2026-11-12: unmaintained, and its ecdsa dependency has unfixed CVEs)
from jwt import PyJWTError as JWTError

from app.core.settings import settings
from app.services.performance import measure,timed

bearer = HTTPBearer(auto_error=False)
_jwks_cache = {"payload": None, "at": 0.0}

PERMISSIONS = {
    # Operational roles do not grant access to other users' private evidence.
    # Cross-workspace review requires a future explicit sharing/assignment grant.
    "admin": {"ops:read", "admin:read", "review:write", "eval:read"},
    "reviewer": {"review:write", "eval:read"},
    "analyst": set(),
}

@dataclass
class CurrentUser:
    sub: str
    username: str
    email: Optional[str]
    role: str
    roles: tuple[str, ...] = ()
    permissions: tuple[str, ...] = ()
    workspace_id: Optional[str] = None


def _local_auth_enabled() -> bool:
    mode = (settings.auth_mode or "auto").strip().lower()
    env = settings.app_env.strip().lower()
    if mode == "local":
        if env != "development":
            raise RuntimeError("AUTH_MODE=local is permitted only in APP_ENV=development")
        return True
    if mode == "auth0":
        if not (settings.auth0_domain and settings.api_audience):
            raise RuntimeError("Auth0 mode requires AUTH0_DOMAIN and API_AUDIENCE")
        return False
    if env == "production":
        if not (settings.auth0_domain and settings.api_audience):
            raise RuntimeError("Production FinDoc requires Auth0 configuration")
        return False
    return not (settings.auth0_domain and settings.api_audience)


def validate_auth_configuration() -> None:
    # Fail once at startup instead of returning request-by-request 500s.
    _local_auth_enabled()


def _issuer() -> str:
    return f"https://{settings.auth0_domain}/"


@timed('auth0_jwks')
def _jwks(force: bool = False) -> dict:
    now = time.time()
    if not force and _jwks_cache["payload"] and now - _jwks_cache["at"] < 3600:
        return _jwks_cache["payload"]
    if not settings.auth0_domain:
        raise HTTPException(status_code=500, detail="AUTH0_DOMAIN is not configured")
    response = requests.get(f"{_issuer()}.well-known/jwks.json", timeout=8)
    response.raise_for_status()
    _jwks_cache.update(payload=response.json(), at=now)
    return _jwks_cache["payload"]


@timed('auth0_jwt_validation')
def _decode(token: str) -> dict:
    try:
        header = jwt.get_unverified_header(token)
        kid = header.get("kid")
        keys = _jwks().get("keys", [])
        key = next((k for k in keys if k.get("kid") == kid), None)
        if key is None:
            # Auth0 key rotation: refresh once before rejecting a valid token.
            key = next((k for k in _jwks(force=True).get("keys", []) if k.get("kid") == kid), None)
        if key is None:
            raise StopIteration
        return jwt.decode(
            token, jwt.PyJWK(key).key, algorithms=settings.auth0_algorithms,
            audience=settings.api_audience, issuer=_issuer(),
            options={"require": ["sub", "exp"]},
        )
    except (JWTError, StopIteration, requests.RequestException, ValueError) as exc:
        raise HTTPException(status_code=401, detail="Invalid or unavailable Auth0 token") from exc


def roles_of(claims: dict) -> tuple[str, ...]:
    raw = claims.get(settings.auth0_roles_claim) or claims.get(settings.auth0_role_namespace) or []
    values = raw if isinstance(raw, list) else [raw] if isinstance(raw, str) else []
    cleaned=[]
    for value in values:
        role=str(value or "").strip()
        if role and role.casefold() not in {x.casefold() for x in cleaned}:
            cleaned.append(role)
    return tuple(cleaned or ["Analyst"])


def _primary_role(roles: tuple[str, ...]) -> str:
    # Most privileged recognized role wins, independent of claim ordering.
    folded={r.casefold(): r for r in roles}
    for candidate in ("admin", "reviewer", "analyst"):
        if candidate in folded:
            return candidate.title()
    return roles[0] if roles else "Analyst"


def permissions_for_roles(roles: tuple[str, ...]) -> tuple[str, ...]:
    perms=set()
    for role in roles:
        perms.update(PERMISSIONS.get(role.casefold(), set()))
    return tuple(sorted(perms))


def has_permission(user: CurrentUser, permission: str) -> bool:
    return permission in set(user.permissions)


def is_admin_role(role: str) -> bool:
    return str(role or "").strip().casefold() == "admin"


async def get_current_user(credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer)) -> CurrentUser:
    with measure('authentication'):
        return await _authenticate(credentials)


async def _authenticate(credentials) -> CurrentUser:
    if _local_auth_enabled():
        from app.db.scope import PRINCIPAL
        PRINCIPAL.set('local-development')
        roles=(settings.local_user_role or "Analyst",)
        return CurrentUser(
            sub="local-development", username=settings.local_user_name, email=settings.local_user_email,
            role=_primary_role(roles), roles=roles, permissions=permissions_for_roles(roles),
        )
    if not credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Please log in with Auth0")
    import anyio
    claims = await anyio.to_thread.run_sync(_decode, credentials.credentials)
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject.strip() or len(subject) > 255:
        raise HTTPException(status_code=401, detail="Invalid Auth0 identity")
    roles=roles_of(claims)
    from app.db.scope import PRINCIPAL
    PRINCIPAL.set(subject)
    from app.db.identities import verified_identity
    try:workspace_id=await anyio.to_thread.run_sync(verified_identity, subject)
    except PermissionError:raise HTTPException(403,'Workspace identity is inactive') from None
    return CurrentUser(
        sub=subject,
        username=claims.get("name") or claims.get("nickname") or claims.get("email") or "Analyst",
        email=claims.get("email"), role=_primary_role(roles), roles=roles, permissions=permissions_for_roles(roles),workspace_id=workspace_id,
    )


def require_role(*roles: str):
    allowed={r.casefold() for r in roles}
    async def dependency(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if not any(r.casefold() in allowed for r in user.roles):
            raise HTTPException(status_code=403, detail="Role is not allowed")
        return user
    return dependency


def require_permission(permission: str):
    async def dependency(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if not has_permission(user, permission):
            raise HTTPException(status_code=403, detail="Not permitted")
        return user
    return dependency
