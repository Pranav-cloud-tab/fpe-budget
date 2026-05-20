"""
Authentication dependency: extracts and validates JWT from Authorization header.
"""
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.models import User

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/v1/auth/login"
)


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """
    Dependency that decodes the JWT access token and returns the User.
    Raises 401 if token is invalid, expired, or user is inactive/locked.

    SECURITY: Three layers of rejection:
    1. Token validity: decoded and verified against SECRET_KEY.
    2. User existence + is_active: user must exist and be active.
    3. Account lockout: even if the access token is valid, locked accounts
       are rejected. This is critical because access tokens have a 15-minute
       lifetime — without this check, a locked user could continue operating
       for up to 15 minutes after lockout.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"code": "UNAUTHORIZED", "message": "Could not validate credentials"},
        headers={"WWW-Authenticate": "Bearer"},
    )

    payload = decode_access_token(token)
    if payload is None:
        raise credentials_exception

    user_id = payload.get("sub")
    if user_id is None:
        raise credentials_exception

    result = await db.execute(select(User).where(User.id == int(user_id)))
    user = result.scalar_one_or_none()

    if user is None or not user.is_active:
        raise credentials_exception

    # BUG-4 FIX: Reject locked users even if they hold a valid access token.
    # Without this, a user could continue operating for up to ACCESS_TOKEN_EXPIRE_MINUTES
    # after being locked out by brute-force protection.
    if user.locked_until and user.locked_until > datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail={"code": "ACCOUNT_LOCKED", "message": "Account is locked."},
        )

    return user
