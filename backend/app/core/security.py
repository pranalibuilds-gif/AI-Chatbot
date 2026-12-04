from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol
from uuid import UUID

import jwt
from jwt import PyJWKClient

from app.core.config import get_settings

ASYMMETRIC_ALGORITHMS = frozenset({"ES256", "RS256"})
LEGACY_ALGORITHM = "HS256"


@dataclass(frozen=True)
class CurrentUser:
    id: UUID
    email: str | None
    role: str | None


class SigningKey(Protocol):
    key: Any


class JWKKeyResolver(Protocol):
    def get_signing_key_from_jwt(self, token: str) -> SigningKey: ...


class SupabaseJWTVerifier:
    def __init__(
        self,
        *,
        supabase_url: str | None,
        audience: str,
        jwt_secret: str | None = None,
        jwks_client: JWKKeyResolver | None = None,
    ) -> None:
        self.supabase_url = supabase_url.rstrip("/") if supabase_url else None
        self.audience = audience
        self.jwt_secret = jwt_secret
        self._jwks_client = jwks_client

        if self._jwks_client is None and self.supabase_url is not None:
            self._jwks_client = PyJWKClient(
                f"{self.supabase_url}/auth/v1/.well-known/jwks.json",
                cache_keys=True,
                lifespan=300,
            )

    def verify(self, token: str) -> CurrentUser:
        if self.supabase_url is None:
            raise jwt.InvalidTokenError("SUPABASE_URL is not configured")

        header = jwt.get_unverified_header(token)
        algorithm = header.get("alg")

        if algorithm in ASYMMETRIC_ALGORITHMS:
            if self._jwks_client is None:
                raise jwt.InvalidTokenError("JWKS verification is not configured")
            signing_key = self._jwks_client.get_signing_key_from_jwt(token).key
        elif algorithm == LEGACY_ALGORITHM and self.jwt_secret:
            signing_key = self.jwt_secret
        else:
            raise jwt.InvalidAlgorithmError("Unsupported JWT signing algorithm")

        claims = jwt.decode(
            token,
            signing_key,
            algorithms=[algorithm],
            audience=self.audience,
            issuer=f"{self.supabase_url}/auth/v1",
            options={"require": ["exp", "aud", "iss", "sub"]},
        )

        subject = claims.get("sub")
        try:
            user_id = UUID(subject)
        except (ValueError, TypeError, AttributeError) as error:
            raise jwt.InvalidTokenError("JWT subject must be a UUID") from error

        email = claims.get("email")
        role = claims.get("role")
        if email is not None and not isinstance(email, str):
            raise jwt.InvalidTokenError("JWT email claim must be a string")
        if role is not None and not isinstance(role, str):
            raise jwt.InvalidTokenError("JWT role claim must be a string")

        return CurrentUser(id=user_id, email=email, role=role)


@lru_cache(maxsize=1)
def get_token_verifier() -> SupabaseJWTVerifier:
    settings = get_settings()
    return SupabaseJWTVerifier(
        supabase_url=settings.supabase_url,
        audience=settings.supabase_jwt_audience,
        jwt_secret=settings.supabase_jwt_secret,
    )
