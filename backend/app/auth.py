from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt
from passlib.context import CryptContext

from app.config import settings

_pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return _pwd.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return _pwd.verify(plain, hashed)


def create_access_token(user_id: UUID, version: int = 0) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)
    return jwt.encode(
        {"sub": str(user_id), "exp": expire, "version": version, "purpose": "access"},
        settings.jwt_secret,
        algorithm="HS256",
    )


def decode_token(token: str) -> tuple[UUID, int]:
    payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"],
                         options={"require": ["exp", "sub"]})
    # Existing sessions have no purpose/version until their first password change.
    if payload.get("purpose", "access") != "access":
        raise jwt.InvalidTokenError()
    return UUID(payload["sub"]), payload.get("version", 0)
