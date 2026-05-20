# System Architecture

## Overview

FPE Budget is a personal finance application for tracking expenses, managing accounts, setting budgets, and monitoring savings goals. The backend is a **Python FastAPI** application using **async SQLAlchemy 2.0** with **PostgreSQL** (via `asyncpg`).

## Technology Stack

| Layer         | Technology                              |
|---------------|------------------------------------------|
| Framework     | FastAPI 0.109.x                          |
| ORM           | SQLAlchemy 2.0 (async, DeclarativeBase)  |
| Database      | PostgreSQL 15 (via asyncpg)              |
| Migrations    | Alembic (async-configured)               |
| Auth          | JWT (python-jose) + Argon2 (passlib)     |
| Validation    | Pydantic v2                              |
| Server        | Uvicorn (ASGI)                           |
| Container     | Docker / Docker Compose                  |
| Tests         | pytest + pytest-asyncio + httpx          |

## Directory Structure

```
backend/
├── app/
│   ├── api/              # Route handlers (auth, accounts, transactions, etc.)
│   │   ├── auth.py       # Register, login, refresh, logout, revoke-all
│   │   ├── accounts.py   # CRUD + computed balance
│   │   ├── transactions.py # CRUD + splits + optimistic locking
│   │   ├── budgets.py    # CRUD + computed spending
│   │   ├── categories.py # CRUD + hierarchical parent/child
│   │   ├── goals.py      # CRUD for savings goals
│   │   ├── tags.py       # CRUD for tags (M2M with transactions)
│   │   └── deps.py       # get_current_user dependency (JWT validation)
│   ├── core/
│   │   ├── config.py     # Pydantic Settings (env vars)
│   │   └── security.py   # Password hashing, JWT, audit logging
│   ├── db/
│   │   └── session.py    # Async engine, session factory, get_db dependency
│   ├── models/
│   │   └── models.py     # 12 SQLAlchemy models
│   ├── schemas/
│   │   └── schemas.py    # Pydantic request/response schemas
│   ├── services/         # Empty — placeholder for business logic extraction
│   ├── jobs/             # Empty — placeholder for background job scheduler
│   ├── tests/            # pytest test suite
│   └── main.py           # FastAPI app, CORS, global exception handler
├── alembic/              # Migration scripts
├── Dockerfile
├── pyproject.toml        # Poetry dependency definition
└── .env.example
```

## Async Architecture

All database operations are async (`await db.execute()`). The application uses:
- `create_async_engine` from SQLAlchemy for the async connection pool.
- `async_sessionmaker` to produce `AsyncSession` instances.
- FastAPI's `Depends()` dependency injection for session lifecycle.

**Session lifecycle** (defined in `db/session.py → get_db()`):
1. A new `AsyncSession` is created for each request.
2. The session is yielded to the route handler.
3. On success: `session.commit()` persists all changes.
4. On exception: `session.rollback()` reverts everything.
5. Session is closed via the async context manager.

Route handlers use `await db.flush()` (not `commit()`) to get DB-generated IDs mid-transaction.
The actual commit happens in `get_db()` after the handler returns.

## Data Flow

```
Client → FastAPI Router → Dependency (get_current_user) → Route Handler
                                                              ↓
                                                     SQLAlchemy (async)
                                                              ↓
                                                       PostgreSQL
```

Every authenticated request flows through `deps.py → get_current_user()`, which:
1. Extracts the JWT from the `Authorization: Bearer <token>` header.
2. Decodes and validates the access token.
3. Loads the User from the database.
4. Rejects inactive or locked users.

## Trust Boundaries

| Boundary                  | What crosses it                                | Enforcement                        |
|---------------------------|------------------------------------------------|-------------------------------------|
| Client ↔ API              | JWT access token in Authorization header       | `get_current_user` dependency       |
| API ↔ Database            | SQL queries via SQLAlchemy ORM                 | Parameterized queries (no raw SQL)  |
| User A ↔ User B data      | user_id filtering on every query               | All queries include `user_id == current_user.id` |

**IMPORTANT:** There is no admin role. All users are equal. There is no multi-tenancy isolation beyond `user_id` filtering in application code.

## Why Balance Is Computed, Not Stored

Account balance is **never stored** on the `Account` model. It is always computed as:

```sql
SELECT COALESCE(SUM(amount), 0.00)
FROM transactions
WHERE account_id = ? AND is_deleted = FALSE
```

**Rationale:**
- **Consistency**: A stored balance can drift out of sync with actual transactions (double-write problem).
- **Simplicity**: No need to update a balance column on every transaction create/update/delete.
- **Auditability**: The balance is always provable from transaction records.

**Tradeoff:**
- Every balance read requires a full aggregate query over the account's transactions.
- For accounts with many transactions (10,000+), this could become a performance bottleneck.

Enforced in: `accounts.py → _compute_balance()`

## Scalability Considerations

The current design is a **single-server monolith**. Key scaling characteristics:

| Aspect              | Current Design                          | Limitation                                    |
|---------------------|------------------------------------------|-----------------------------------------------|
| Workers             | Uvicorn with 4 workers (prod)           | Single-host only                              |
| Database            | Single PostgreSQL instance              | No read replicas, no sharding                 |
| Sessions            | Per-request async sessions              | Connection pool limit = asyncpg default       |
| Background jobs     | None (placeholder exists)               | RecurringRule model has no scheduler           |
| Caching             | None                                    | Every balance/budget read hits the DB         |
| File storage        | None (Attachment model is placeholder)  | No file upload/download implementation        |

## Modular Design

The codebase follows a layered architecture:

1. **Schemas** (`schemas/schemas.py`): Input validation and response serialization.
2. **Routes** (`api/*.py`): HTTP endpoint handlers with business logic inline.
3. **Models** (`models/models.py`): Database table definitions and relationships.
4. **Core** (`core/`): Cross-cutting concerns (config, security, auditing).
5. **DB** (`db/session.py`): Database session management.

**Note:** The `services/` and `jobs/` directories exist as empty placeholders. All business logic currently lives directly in route handlers. There is no service layer extraction.

## Audit Trail

Every data-changing operation creates an `AuditLog` entry (via `security.py → create_audit_log()`).  
The audit log records:
- `user_id`: who performed the action
- `action`: CREATE, UPDATE, DELETE, LOGIN, LOGOUT, FAILED_LOGIN, TOKEN_REUSE_DETECTED, REVOKE_ALL_SESSIONS
- `entity_type` + `entity_id`: what was affected
- `changes`: JSONB diff of old/new values
- `timestamp`: server-generated

**CRITICAL:** The audit log entry is flushed (not committed) inside the same DB transaction as the data change. If the data change is rolled back, the audit entry is also rolled back.

The `AuditLog` table is designed to be append-only (INSERT-only privileges for the app DB user, though this is a recommendation, not enforced in the current schema).
