"""
Auth router: register, login, refresh, logout.

Security features:
- Argon2 password hashing
- JWT access (15m) + refresh (7d) tokens
- Refresh token stored as SHA-256 hash in DB
- Brute-force protection: lock account after N failed attempts
- Audit logging on every auth action
- Dual login support: JSON body (frontend) + OAuth2 form (Swagger)
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import (
    create_access_token,
    create_audit_log,
    create_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.db.session import get_db
from app.models.models import RefreshToken, User
from app.schemas.schemas import (
    LoginRequest,
    RefreshTokenRequest,
    TokenResponse,
    UserCreate,
    UserResponse,
)
from app.api.deps import get_current_user

router = APIRouter()


# ──────────────────────────────────────────────
# Shared authentication logic
# ──────────────────────────────────────────────
async def _authenticate_user(
    email: str, password: str, db: AsyncSession
) -> User:
    """
    Core authentication: lookup, lockout check, password verify, brute-force tracking.
    Returns the authenticated User or raises HTTPException.

    SECURITY FLOW:
    1. Look up user by email. If not found, return generic "Invalid credentials"
       (never reveal whether the email exists).
    2. Check if account is locked (locked_until > now). If so, return 423.
    3. If lock has expired, reset the counter (BUG-6 FIX). Without this,
       a user whose lock expired would still have a non-zero counter and
       could get locked again after fewer than MAX_FAILED_LOGIN_ATTEMPTS.
    4. Verify password. On failure: increment counter, check threshold, lock if exceeded.
       Audit log records FAILED_LOGIN for forensics.
    5. On success: reset counter and lock, return user.
    """
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_CREDENTIALS", "message": "Invalid email or password."},
        )

    # Check account lockout — locked_until is set after MAX_FAILED_LOGIN_ATTEMPTS failures.
    if user.locked_until and user.locked_until > datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail={
                "code": "ACCOUNT_LOCKED",
                "message": f"Account is locked. Try again after {user.locked_until.isoformat()}.",
            },
        )

    # BUG-6 FIX: Reset failed login counter when lock has expired.
    # Without this, the counter carries over and the user could be locked
    # again after fewer failures than the configured threshold.
    if user.locked_until and user.locked_until <= datetime.now(timezone.utc):
        user.failed_login_attempts = 0
        user.locked_until = None

    if not verify_password(password, user.password_hash):
        # Increment failed attempts and check if threshold reached.
        # If threshold reached, lock the account for ACCOUNT_LOCK_MINUTES.
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= settings.MAX_FAILED_LOGIN_ATTEMPTS:
            user.locked_until = datetime.now(timezone.utc) + timedelta(
                minutes=settings.ACCOUNT_LOCK_MINUTES
            )
        await db.flush()
        await create_audit_log(db, user.id, "FAILED_LOGIN", "User", user.id)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_CREDENTIALS", "message": "Invalid email or password."},
        )

    # Success: reset brute-force counters so a future failure starts fresh.
    user.failed_login_attempts = 0
    user.locked_until = None

    return user


async def _issue_tokens(
    user: User, request: Request, db: AsyncSession
) -> TokenResponse:
    """
    Generate access + refresh token pair and persist the refresh token.

    The refresh token is stored as a SHA-256 hash in the DB (never raw).
    The user_agent is captured for audit/forensics only.
    Both the access and refresh tokens are returned to the client.
    """
    access_token = create_access_token(user.id)
    raw_refresh = create_refresh_token()

    rt = RefreshToken(
        user_id=user.id,
        token_hash=hash_token(raw_refresh),
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        user_agent=request.headers.get("user-agent"),
    )
    db.add(rt)
    await db.flush()

    await create_audit_log(db, user.id, "LOGIN", "User", user.id)

    return TokenResponse(access_token=access_token, refresh_token=raw_refresh)


# ──────────────────────────────────────────────
# Routes
# ──────────────────────────────────────────────
@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(data: UserCreate, db: AsyncSession = Depends(get_db)):
    """Create a new user account."""
    existing = await db.execute(select(User).where(User.email == data.email))
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "EMAIL_EXISTS", "message": "An account with this email already exists."},
        )

    user = User(
        email=data.email,
        password_hash=hash_password(data.password),
    )
    db.add(user)
    await db.flush()

    await create_audit_log(db, user.id, "CREATE", "User", user.id)
    return user


@router.post("/login", response_model=TokenResponse)
async def login(
    request: Request,
    db: AsyncSession = Depends(get_db),
    data: Optional[LoginRequest] = None,
):
    """
    Authenticate user and return access + refresh tokens.

    Supports two authentication modes:
    1. OAuth2 form-data (content-type: application/x-www-form-urlencoded) — used by Swagger UI.
    2. JSON body (content-type: application/json) — used by the frontend.

    The content-type header determines which path is taken. If neither format
    is provided, 422 is returned.
    """
    content_type = request.headers.get("content-type", "")

    if "application/x-www-form-urlencoded" in content_type:
        # Swagger / OAuth2 password flow — manually parse form data
        form = await request.form()
        email = form.get("username", "")
        password = form.get("password", "")
    elif data is not None:
        # JSON body from frontend
        email = data.email
        password = data.password
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INVALID_REQUEST", "message": "Provide credentials as JSON or form-data."},
        )

    user = await _authenticate_user(email, password, db)
    return await _issue_tokens(user, request, db)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(data: RefreshTokenRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """
    Exchange a valid refresh token for a new access + refresh token pair.

    SECURITY — REFRESH TOKEN ROTATION:
    1. Look up the token by its SHA-256 hash.
    2. If not found or expired → 401.
    3. If found but ALREADY REVOKED → TOKEN REUSE DETECTED:
       - This means a previously-used token was presented again.
       - This is a strong signal of token theft (attacker replaying a stolen token).
       - Response: revoke ALL active tokens for this user and return 401.
       - The audit log records TOKEN_REUSE_DETECTED for investigation.
    4. If valid and not revoked → revoke current token, issue new pair.
       This is standard rotation: each refresh token is single-use.
    """
    token_hash = hash_token(data.refresh_token)

    result = await db.execute(
        select(RefreshToken).where(
            RefreshToken.token_hash == token_hash,
            RefreshToken.expires_at > datetime.now(timezone.utc),
        )
    )
    rt = result.scalar_one_or_none()

    if rt is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_REFRESH_TOKEN", "message": "Refresh token is invalid or expired."},
        )

    # EDGE-B FIX: Detect token reuse — if already revoked, revoke ALL user tokens (theft detection).
    # Without this, an attacker who stole an old token could refresh indefinitely.
    if rt.revoked:
        await db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == rt.user_id, RefreshToken.revoked == False)  # noqa: E712
            .values(revoked=True)
        )
        await db.flush()
        await create_audit_log(db, rt.user_id, "TOKEN_REUSE_DETECTED", "RefreshToken", rt.id)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "TOKEN_REUSE", "message": "Possible token theft detected. All sessions revoked."},
        )

    # Revoke old refresh token (rotation) — this token is now single-use.
    rt.revoked = True

    # Issue new pair
    new_access = create_access_token(rt.user_id)
    new_raw_refresh = create_refresh_token()

    new_rt = RefreshToken(
        user_id=rt.user_id,
        token_hash=hash_token(new_raw_refresh),
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        user_agent=request.headers.get("user-agent"),
    )
    db.add(new_rt)
    await db.flush()

    return TokenResponse(access_token=new_access, refresh_token=new_raw_refresh)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    data: RefreshTokenRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Revoke a specific refresh token."""
    token_hash = hash_token(data.refresh_token)
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.token_hash == token_hash, RefreshToken.user_id == current_user.id)
        .values(revoked=True)
    )
    await create_audit_log(db, current_user.id, "LOGOUT", "User", current_user.id)


@router.post("/revoke-all", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_all_sessions(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Revoke ALL refresh tokens for the current user (log out everywhere)."""
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == current_user.id, RefreshToken.revoked == False)  # noqa: E712
        .values(revoked=True)
    )
    await create_audit_log(db, current_user.id, "REVOKE_ALL_SESSIONS", "User", current_user.id)
