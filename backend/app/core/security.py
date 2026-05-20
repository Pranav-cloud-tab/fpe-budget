"""
Security utilities: password hashing (Argon2), JWT creation/verification, audit logging.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.models import AuditLog


# ──────────────────────────────────────────────
# Password Hashing — Argon2 with explicit parameters
# Argon2 is chosen over bcrypt because it is the winner of the Password Hashing
# Competition (2015) and provides resistance to GPU and ASIC attacks via its
# memory-hard design. The time_cost, memory_cost, and parallelism parameters
# are configurable via environment variables to tune for the deployment hardware.
# ──────────────────────────────────────────────
pwd_context = CryptContext(
    schemes=["argon2"],
    deprecated="auto",
    argon2__time_cost=settings.ARGON2_TIME_COST,
    argon2__memory_cost=settings.ARGON2_MEMORY_COST,
    argon2__parallelism=settings.ARGON2_PARALLELISM,
)


def hash_password(plain: str) -> str:
    return pwd_context.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


# ──────────────────────────────────────────────
# JWT — Access + Refresh tokens
# ──────────────────────────────────────────────
def create_access_token(user_id: int) -> str:
    """Short-lived access token (default 15 minutes)."""
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {
        "sub": str(user_id),
        "exp": expire,
        "type": "access",
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_refresh_token() -> str:
    """
    Generate a cryptographically random refresh token.
    The raw token is returned to the client. A SHA-256 hash is stored in DB.
    """
    return secrets.token_urlsafe(64)


def hash_token(token: str) -> str:
    """
    Hash a refresh token for safe storage.

    Security pattern: the raw token is sent to the client; only the SHA-256 hash
    is stored in the DB. On refresh, the client presents the raw token, we hash it
    and compare. If the DB is compromised, the attacker has hashes, not raw tokens,
    so they cannot forge refresh requests.
    """
    return hashlib.sha256(token.encode()).hexdigest()


def decode_access_token(token: str) -> dict | None:
    """
    Decode and validate an access token.
    Returns the payload dict or None if invalid/expired.

    The "type" check prevents a refresh token (if it were a JWT) from being
    used as an access token. Currently refresh tokens are opaque (secrets.token_urlsafe),
    so this is defense-in-depth.
    """
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        if payload.get("type") != "access":
            return None
        return payload
    except JWTError:
        return None


# ──────────────────────────────────────────────
# Audit Logging
# ──────────────────────────────────────────────
async def create_audit_log(
    db: AsyncSession,
    user_id: int | None,
    action: str,
    entity_type: str,
    entity_id: int | None = None,
    changes: dict | None = None,
) -> None:
    """
    Create an immutable audit log entry.

    CRITICAL: This uses flush() not commit() so the audit log is part of the SAME
    database transaction as the data change. If the data change is rolled back,
    the audit entry is also rolled back — ensuring they are always consistent.
    If this were changed to commit(), an audit entry could exist for a change
    that was never committed.
    """
    entry = AuditLog(
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        changes=changes,
    )
    db.add(entry)
    # Flush (not commit) so it's part of the same transaction
    await db.flush()
