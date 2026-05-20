# Future Evolution Guide

This document explains how to safely extend the FPE Budget system, what must never be changed, migration risks, and architecture boundaries.

---

## Invariants That Must NEVER Be Broken

These are the core design invariants. Violating any of them will cause data corruption or security failures.

### 1. Balance Must Be Computed, Not Stored
**Account balance = SUM(transactions.amount WHERE is_deleted=False)**

Never add a `balance` column to the `Account` model. If you need performance, add a materialized view or cache — but the source of truth must remain the transaction aggregate.

**Enforced in:** `accounts.py → _compute_balance()`

### 2. Split Sum Must Equal Transaction Amount
**SUM(splits.amount) == parent_transaction.amount**

Never bypass `_validate_splits()`. If adding bulk import or API endpoints that create transactions, ALWAYS call this function.

**Enforced in:** `transactions.py → _validate_splits()`

### 3. System Transactions Are Immutable
**Transactions with `is_system=True` cannot be edited or deleted.**

The opening balance transaction must remain untouched. If you need to adjust an opening balance, create a new adjustment transaction — never modify the system transaction.

**Enforced in:** `transactions.py → update_transaction()`, `transactions.py → delete_transaction()`

### 4. Reconciled Transactions Are Immutable
**Transactions with `reconciled=True` cannot be edited or deleted.**

Once reconciled with a bank statement, the transaction is frozen.

**Enforced in:** `transactions.py → update_transaction()`, `transactions.py → delete_transaction()`

### 5. Refresh Tokens Are Single-Use
**Each refresh token is used exactly once, then revoked.**

Never allow a refresh token to be used multiple times. Token reuse triggers theft detection.

**Enforced in:** `auth.py → refresh()`

### 6. Audit Logs Must Be Within The Same Transaction
**`create_audit_log()` uses `flush()` not `commit()`.**

If you change this to `commit()`, audit entries could exist for changes that were rolled back.

**Enforced in:** `security.py → create_audit_log()`

### 7. All Money Must Use Decimal
**Never use float for money. Always use `Decimal` in Python and `NUMERIC(12,2)` in the DB.**

**Enforced in:** `models/models.py` (columns), `schemas/schemas.py` (fields)

---

## How To Safely Extend The System

### Adding a New Model

1. Add the model class in `models/models.py`.
2. Add Pydantic schemas in `schemas/schemas.py` (Create, Update, Response).
3. Create a new router file in `api/` (e.g., `api/new_entity.py`).
4. Register the router in `main.py` with `app.include_router(...)`.
5. Run `alembic revision --autogenerate -m "add new_entity table"`.
6. Run `alembic upgrade head`.
7. Add audit logging in all create/update/delete handlers.
8. Add `user_id` FK and filter all queries by `user_id == current_user.id`.
9. Add soft delete fields (`is_deleted`, `deleted_at`) if the entity should be soft-deletable.

### Adding a New API Endpoint

1. Define the route in the appropriate router file (`api/*.py`).
2. Use `Depends(get_current_user)` for authentication.
3. Use `Depends(get_db)` for the database session.
4. Filter all queries by `user_id == current_user.id`.
5. Call `create_audit_log()` for any data mutation.
6. Raise `HTTPException` with the standard `{"code": ..., "message": ...}` detail format.
7. Add tests in `tests/`.

### Implementing Recurring Rules

The `RecurringRule` model already exists in the schema. To implement:

1. Create `api/recurring_rules.py` — CRUD endpoints.
2. Create `jobs/recurring.py` — scheduler logic.
3. The scheduler should:
   - Query `RecurringRule WHERE is_paused=False AND next_run_date <= now`.
   - For each rule, create a `Transaction` with `is_system=True`.
   - Update `next_run_date` based on `frequency`.
   - Set `last_job_key` to a deterministic key (e.g., `{rule_id}_{date}`) for idempotency.
4. Use the `last_job_key` UNIQUE constraint to prevent double-execution.
5. Consider using APScheduler, Celery, or PostgreSQL's `pg_cron` for scheduling.

### Implementing File Import

The `ImportJob` model already exists. To implement:

1. Create `api/imports.py` — upload endpoint.
2. Create `services/import_processor.py` — parsing logic.
3. Support CSV and/or OFX formats.
4. Use `Transaction.compute_duplicate_hash()` to detect duplicates.
5. Query existing `duplicate_hash` values and flag matches.
6. Update `ImportJob.status` through the lifecycle (pending → processing → completed/failed).

### Implementing Attachments

The `Attachment` model already exists. To implement:

1. Create `api/attachments.py` — upload/download endpoints.
2. Choose a storage backend (S3, local filesystem).
3. Compute SHA-256 checksum on upload and store in `Attachment.checksum`.
4. Validate file size and MIME type.
5. Link via `entity_type` + `entity_id` (polymorphic reference).

---

## Migration Risks

### Adding Non-Nullable Columns
If you add a `NOT NULL` column without a default, existing rows will fail the migration. Always use:
```python
Column(String, nullable=False, server_default="default_value")
```
Then remove the `server_default` after backfilling if needed.

### Changing Money Precision
If you change `NUMERIC(12,2)` to a different precision, ensure ALL money columns are updated simultaneously. Mixed precision will cause comparison and SUM errors.

### Renaming Tables or Columns
Alembic autogenerate may generate a `DROP TABLE` + `CREATE TABLE` instead of a rename. Always review generated migrations manually.

### Adding Indexes on Large Tables
Creating indexes on `transactions` (potentially the largest table) may lock the table during migration. Use `CREATE INDEX CONCURRENTLY` in a raw migration instead of Alembic's default.

---

## Architecture Boundaries

### What The API Layer Should NOT Do
- Heavy computation (move to `services/`)
- External API calls (move to `services/`)
- Background job scheduling (move to `jobs/`)

### What Must Stay In The API Layer
- Authorization checks (`user_id ==` filters)
- HTTP error responses
- Request/response schema binding
- Audit log calls

### What Must Stay In The Models Layer
- Table definitions and relationships
- Constraint definitions (unique, FK, check)
- Computed properties (e.g., `compute_duplicate_hash`)

### What Must Stay In The Security Module
- Password hashing
- Token creation and verification
- Audit log creation

---

## Technology Upgrade Paths

### Moving to RS256 (Asymmetric JWT)
If scaling to multiple servers, switch from HS256 to RS256:
1. Generate RSA key pair.
2. Sign with private key in `create_access_token()`.
3. Verify with public key in `decode_access_token()`.
4. Distribute public key to all verifying servers.

### Adding Redis for Caching
Good candidates for caching:
- `_compute_balance()` — cache per account, invalidate on transaction CRUD.
- `_compute_spending()` — cache per budget, invalidate on transaction CRUD.
- `get_current_user()` — cache user object by ID, invalidate on user update.

### Adding a Service Layer
To extract business logic from route handlers:
1. Create `services/accounts.py`, `services/transactions.py`, etc.
2. Move business logic (validation, computation) to service functions.
3. Keep route handlers thin: parse request → call service → return response.
4. Pass `AsyncSession` as a parameter to service functions.

### Database Sharding / Read Replicas
If scaling the database:
1. Route read queries to replicas.
2. Route write queries to the primary.
3. Accept slight replication lag on balance reads.
4. `FOR UPDATE` queries MUST go to the primary.
