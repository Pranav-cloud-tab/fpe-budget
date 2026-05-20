# Error Handling and Validation

## Overview

The application uses a three-layer validation approach and a consistent error response format. All errors return JSON matching the `ErrorResponse` schema.

## Error Response Format

All API errors use a consistent JSON shape:

```json
{
  "code": "ERROR_CODE",
  "message": "Human-readable description.",
  "details": null
}
```

Defined in: `schemas/schemas.py → ErrorResponse`

## Validation Layers

### Layer 1: Pydantic Schema Validation

Pydantic validates request bodies before the route handler executes. Violations return 422.

| Validation                  | Where                                  | Error on violation         |
|-----------------------------|----------------------------------------|----------------------------|
| Email format                | `UserCreate.email: EmailStr`           | 422                        |
| Password length 8–128       | `UserCreate.password: Field(min_length=8, max_length=128)` | 422 |
| Account type enum           | `AccountCreate.validate_type()`        | 422                        |
| Currency = 3 chars, uppercased | `AccountCreate.validate_currency()`  | 422                        |
| Timezone-aware datetime     | `TransactionCreate.ensure_utc()`       | 422                        |
| Budget amount > 0           | `BudgetCreate.amount: Field(gt=Decimal("0"))` | 422                 |
| Budget period enum          | `BudgetCreate.validate_period()`       | 422                        |
| Tag color hex pattern       | `TagCreate.color: Field(pattern=r"^#[0-9A-Fa-f]{6}$")` | 422       |
| Decimal precision           | `Field(decimal_places=2)` on amounts   | 422                        |

### Layer 2: Business Logic Validation

Route handlers enforce domain rules. Violations return appropriate HTTP status codes.

| Validation                           | File:Function                              | Error Code         | HTTP Status |
|--------------------------------------|--------------------------------------------|--------------------|----|
| Duplicate email on register          | `auth.py → register()`                     | EMAIL_EXISTS       | 409 |
| Invalid credentials (login)         | `auth.py → _authenticate_user()`           | INVALID_CREDENTIALS| 401 |
| Account locked                       | `auth.py → _authenticate_user()`           | ACCOUNT_LOCKED     | 423 |
| Duplicate account name              | `accounts.py → create_account()`           | DUPLICATE_ACCOUNT  | 409 |
| Account not found                    | `accounts.py` (all endpoints)              | NOT_FOUND          | 404 |
| Transaction not found                | `transactions.py` (all endpoints)          | NOT_FOUND          | 404 |
| Split sum ≠ transaction amount       | `transactions.py → _validate_splits()`     | SPLIT_MISMATCH     | 422 |
| Edit system transaction              | `transactions.py → update_transaction()`   | SYSTEM_TRANSACTION | 403 |
| Edit reconciled transaction          | `transactions.py → update_transaction()`   | RECONCILED         | 409 |
| Version conflict                     | `transactions.py → update_transaction()`   | VERSION_CONFLICT   | 409 |
| Delete system transaction            | `transactions.py → delete_transaction()`   | SYSTEM_TRANSACTION | 403 |
| Delete reconciled transaction        | `transactions.py → delete_transaction()`   | RECONCILED         | 409 |
| Category circular reference          | `categories.py → update_category()`        | CIRCULAR_REF       | 422 |
| Parent category not found            | `categories.py → create_category()`        | NOT_FOUND          | 404 |
| Refresh token invalid/expired        | `auth.py → refresh()`                      | INVALID_REFRESH_TOKEN | 401 |
| Refresh token reuse (theft)          | `auth.py → refresh()`                      | TOKEN_REUSE        | 401 |
| Invalid JWT / expired / inactive user| `deps.py → get_current_user()`             | UNAUTHORIZED       | 401 |
| Account locked (valid token)         | `deps.py → get_current_user()`             | ACCOUNT_LOCKED     | 423 |

### Layer 3: Database Constraints

The database provides the final safety net. Constraint violations are caught as `IntegrityError`.

| Constraint                           | Table           | On violation        |
|--------------------------------------|-----------------|---------------------|
| `uq_account_user_name`              | accounts        | 409 DUPLICATE_ACCOUNT (caught) |
| `uq_category_user_name_parent`      | categories      | 500 (NOT caught explicitly)    |
| `uq_tag_user_name`                  | tags            | 500 (NOT caught explicitly)    |
| `uq_budget_user_cat_period`         | budgets         | 500 (NOT caught explicitly)    |
| `unique email`                       | users           | 409 EMAIL_EXISTS (caught)      |

**WARNING:** Only `Account` and `User` have explicit `IntegrityError` handling. Category, Tag, and Budget unique constraint violations will bubble up as unhandled `IntegrityError` → caught by the global handler → generic 500.

## Global Exception Handler

Defined in: `main.py → global_exception_handler()`

```python
@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    return JSONResponse(status_code=500, content={
        "code": "INTERNAL_ERROR",
        "message": "An unexpected error occurred.",
        "details": None,
    })
```

**Purpose:** Catches all unhandled exceptions and returns a generic 500. This prevents stack traces, internal paths, and DB error details from leaking to the client.

**IMPORTANT:** This handler catches ALL exceptions, including `IntegrityError` from unique constraint violations that don't have explicit `try/except` blocks. The client receives a generic error with no indication of what actually went wrong.

## Rollback Behavior

The session dependency (`db/session.py → get_db()`) manages transaction boundaries:

1. **On success:** `await session.commit()` — all changes are persisted.
2. **On exception:** `await session.rollback()` — ALL changes including audit logs are reverted.

**Specific scenarios:**

| Scenario                            | Behavior                                    |
|-------------------------------------|---------------------------------------------|
| Route handler raises HTTPException  | Rollback (HTTPException is an Exception)    |
| Pydantic validation fails           | No DB operations occurred yet               |
| IntegrityError from DB              | Rollback                                    |
| Unhandled Python error              | Rollback + global handler returns 500       |
| Route handler returns successfully  | Commit                                      |

**NOTE on HTTPException:** When a route handler raises `HTTPException`, the session.rollback() in `get_db()` is called. However, if `flush()` was called before the exception, those flushed changes are rolled back. This is correct behavior — partial changes from a failed operation are never committed.

## Error Consistency

The application uses structured error codes (strings like `SPLIT_MISMATCH`, `VERSION_CONFLICT`) rather than relying on HTTP status codes alone. This allows the frontend to programmatically handle specific error conditions.

**Inconsistency note:** Some 404 errors use `status_code=404` directly while others use `status.HTTP_404_NOT_FOUND`. Both produce the same HTTP response. The error detail always uses the `{"code": ..., "message": ...}` format.
