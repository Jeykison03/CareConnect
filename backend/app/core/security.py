"""Password hashing, access tokens and one-time secrets."""

import hashlib
import hmac
import secrets
from datetime import timedelta
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.clock import now
from app.core.config import get_settings

_hasher = PasswordHasher()
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, hashed: str | None) -> bool:
    """Always does the hashing work, so response time does not reveal whether an account exists."""
    try:
        return _hasher.verify(hashed or _DUMMY_HASH, password) and hashed is not None
    except (VerificationError, InvalidHashError):
        return False


def create_access_token(user_id: UUID, role: str, version: int) -> str:
    settings = get_settings()
    issued = now()
    claims = {
        "sub": str(user_id),
        "role": role,
        "ver": version,
        "iat": issued,
        "exp": issued + timedelta(minutes=settings.access_token_minutes),
        "typ": "access",
    }
    return jwt.encode(claims, settings.secret_key, algorithm="HS256")


def decode_access_token(token: str) -> dict | None:
    try:
        claims = jwt.decode(
            token,
            get_settings().secret_key,
            algorithms=["HS256"],
            options={"require": ["exp", "sub", "ver", "typ"]},
        )
    except jwt.PyJWTError:
        return None
    return claims if claims["typ"] == "access" else None


def new_token() -> str:
    return secrets.token_urlsafe(32)


def new_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_secret(value: str) -> str:
    """Keyed hash, so a leaked database does not let anyone brute-force six-digit codes."""
    return hmac.new(get_settings().secret_key.encode(), value.encode(), hashlib.sha256).hexdigest()


def secrets_match(value: str, hashed: str) -> bool:
    return hmac.compare_digest(hash_secret(value), hashed)
