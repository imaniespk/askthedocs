from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app import limits
from app.auth import decode_token
from app.config import settings
from app.db.database import get_pool

_bearer = HTTPBearer()


async def get_current_user(
    creds: HTTPAuthorizationCredentials = Depends(_bearer),
) -> UUID:
    try:
        user_id, version = decode_token(creds.credentials)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
        )
    limits.requests.check(user_id, settings.requests_per_minute)
    pool = await get_pool()
    current = await pool.fetchval("SELECT password_version FROM users WHERE id = $1", user_id)
    if current != version:
        raise HTTPException(401, "Session expired. Please sign in again.")
    return user_id
