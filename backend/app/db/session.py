"""
Database session and base model configuration.
Uses modern SQLAlchemy 2.0 DeclarativeBase instead of legacy declarative_base().
"""
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from app.core.config import settings

# pool_pre_ping=True: verifies connections are alive before using them.
# This prevents "connection was closed" errors after DB restarts.
# echo=settings.DEBUG: logs all SQL statements in development for debugging.
engine = create_async_engine(settings.DATABASE_URL, echo=settings.DEBUG, pool_pre_ping=True)

# expire_on_commit=False: prevents lazy-load exceptions after commit.
# Without this, accessing relationship attributes after commit raises DetachedInstanceError
# because SQLAlchemy would try to issue new SQL on an already-committed session.
AsyncSessionLocal = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)


class Base(DeclarativeBase):
    """Modern SQLAlchemy 2.0 declarative base."""
    pass


async def get_db():
    """
    Dependency that yields a database session.

    Transaction semantics:
    - On success (no exception): session.commit() is called, persisting all changes.
    - On any exception: session.rollback() is called, reverting ALL changes
      including audit logs (since create_audit_log uses flush, not commit).
    - The session is always closed via the async context manager.

    IMPORTANT: All API endpoint handlers use this dependency. The commit/rollback
    boundary is here, NOT in individual endpoint functions. Endpoint code uses
    flush() to get generated IDs, but the actual commit happens here after
    the handler returns successfully.
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
