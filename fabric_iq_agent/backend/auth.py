"""Single-tenant, delegated authentication for backend Fabric IQ calls."""

import os
from functools import lru_cache
from typing import Annotated, Optional
from uuid import UUID

import jwt
import msal
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

_bearer = HTTPBearer(auto_error=False)
_POWER_BI = "https://analysis.windows.net/powerbi/api"
_SCOPES = (f"{_POWER_BI}/Item.Read.All", f"{_POWER_BI}/Item.Execute.All")


@lru_cache(maxsize=1)
def _keys(authority: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"{authority}/discovery/v2.0/keys", timeout=5)


@lru_cache(maxsize=1)
def _client(authority: str, client_id: str, secret: str) -> msal.ConfidentialClientApplication:
    return msal.ConfidentialClientApplication(
        client_id, authority=authority, client_credential=secret, timeout=10,
    )


def _unauthorized() -> HTTPException:
    return HTTPException(401, "A valid API bearer token is required.",
                         headers={"WWW-Authenticate": "Bearer"})


def fabric_token(
    credentials: Annotated[Optional[HTTPAuthorizationCredentials], Depends(_bearer)],
) -> str:
    """Return a Power BI token for server-side use on behalf of this caller only."""
    if not credentials or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise _unauthorized()
    try:
        tenant = str(UUID(os.environ["TENANT_ID"]))
        api = str(UUID(os.environ["API_CLIENT_ID"]))
        spa = str(UUID(os.environ["SPA_CLIENT_ID"]))
        secret = os.environ["API_CLIENT_SECRET"]
        if not secret.strip():
            raise ValueError
    except (KeyError, ValueError):
        raise HTTPException(503, "Backend authentication is not configured.") from None

    authority = f"https://login.microsoftonline.com/{tenant}"
    assertion = credentials.credentials
    try:
        key = _keys(authority).get_signing_key_from_jwt(assertion).key
        claims = jwt.decode(
            assertion, key, algorithms=["RS256"], audience=api, issuer=f"{authority}/v2.0",
            options={"require": ["exp", "nbf", "iss", "aud", "ver", "tid", "oid"],
                     "strict_aud": True},
        )
        if claims["ver"] != "2.0" or claims["tid"] != tenant:
            raise _unauthorized()
        UUID(str(claims["oid"]))
    except jwt.PyJWKClientConnectionError:
        raise HTTPException(503, "Token signing keys are unavailable.") from None
    except (jwt.PyJWTError, ValueError, TypeError, OverflowError):
        raise _unauthorized() from None

    scopes = claims.get("scp")
    required_scope = os.getenv("API_SCOPE_NAME", "access_as_user")
    if (claims.get("azp") != spa or claims.get("idtyp") == "app"
            or not isinstance(scopes, str) or required_scope not in scopes.split()):
        raise HTTPException(403, f"The authorized SPA must request delegated {required_scope}.")

    try:
        result = _client(authority, api, secret).acquire_token_on_behalf_of(
            user_assertion=assertion, scopes=list(_SCOPES),
        )
    except Exception:
        # SDK/transport exceptions may contain credentials or upstream response bodies.
        raise HTTPException(503, "Power BI token exchange is unavailable.") from None

    if (result.get("suberror") == "consent_required" or result.get("error") == "consent_required"
            or 65001 in (result.get("error_codes") or [])):
        raise HTTPException(403, detail={
            "code": "fabric_consent_required",
            "message": "Grant the backend app consent for the delegated Power BI Service "
                       "permissions Item.Read.All and Item.Execute.All, then sign in again.",
        })
    token = result.get("access_token")
    if result.get("error") or not isinstance(token, str) or not token.strip():
        raise HTTPException(403, "Power BI delegated token exchange failed.")
    return token
