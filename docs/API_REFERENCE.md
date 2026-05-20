# API Reference

Base URL: `/api/v1`

All authenticated endpoints require `Authorization: Bearer <access_token>`.

---

## Auth (`/api/v1/auth`)

### POST `/auth/register`
**Create a new user account.**

- **Request:** `UserCreate`
  ```json
  {"email": "user@example.com", "password": "min8chars"}
  ```
- **Response:** `201 Created` → `UserResponse`
  ```json
  {"id": 1, "email": "user@example.com", "is_active": true, "created_at": "..."}
  ```
- **Errors:** `409 EMAIL_EXISTS`
- **Business Rules:** Email must be unique. Password 8–128 chars.
- **Side Effects:** AuditLog CREATE User.
- **Auth Required:** No

### POST `/auth/login`
**Authenticate and get access + refresh tokens.**

- **Request:** `LoginRequest` (JSON) or OAuth2 form-data
  ```json
  {"email": "user@example.com", "password": "password"}
  ```
- **Response:** `200 OK` → `TokenResponse`
  ```json
  {"access_token": "...", "refresh_token": "...", "token_type": "bearer"}
  ```
- **Errors:** `401 INVALID_CREDENTIALS`, `422 INVALID_REQUEST`, `423 ACCOUNT_LOCKED`
- **Business Rules:** Brute-force lockout after 5 failed attempts (30 min lock). Lock expiry resets counter.
- **Side Effects:** AuditLog LOGIN or FAILED_LOGIN. RefreshToken created in DB.
- **Auth Required:** No

### POST `/auth/refresh`
**Exchange refresh token for new token pair.**

- **Request:** `RefreshTokenRequest`
  ```json
  {"refresh_token": "raw_token_string"}
  ```
- **Response:** `200 OK` → `TokenResponse`
- **Errors:** `401 INVALID_REFRESH_TOKEN`, `401 TOKEN_REUSE`
- **Business Rules:** Old refresh token is revoked (rotation). Reuse of revoked token triggers theft detection — all user tokens revoked.
- **Side Effects:** Old RefreshToken revoked. New RefreshToken created. AuditLog TOKEN_REUSE_DETECTED if reuse detected.
- **Auth Required:** No

### POST `/auth/logout`
**Revoke a specific refresh token.**

- **Request:** `RefreshTokenRequest`
- **Response:** `204 No Content`
- **Side Effects:** RefreshToken.revoked = True. AuditLog LOGOUT.
- **Auth Required:** Yes

### POST `/auth/revoke-all`
**Revoke all refresh tokens for the current user.**

- **Request:** None
- **Response:** `204 No Content`
- **Side Effects:** All non-revoked RefreshTokens for user set to revoked=True. AuditLog REVOKE_ALL_SESSIONS.
- **Auth Required:** Yes

---

## Accounts (`/api/v1/accounts`)

### GET `/accounts/`
**List all active (non-deleted) accounts for the current user.**

- **Response:** `200 OK` → `list[AccountResponse]`
- **Business Rules:** Only returns accounts where `is_deleted=False`. Balance is computed (SUM of transactions).
- **Auth Required:** Yes

### POST `/accounts/`
**Create a new account. Optionally set opening balance.**

- **Request:** `AccountCreate`
  ```json
  {"name": "Checking", "type": "bank", "currency": "USD", "opening_balance": "1000.50"}
  ```
- **Response:** `201 Created` → `AccountResponse`
- **Errors:** `409 DUPLICATE_ACCOUNT`
- **Business Rules:** `type` must be one of: `bank`, `cash`, `credit_card`. If `opening_balance != 0`, a system transaction is created.
- **Side Effects:** Account created. System transaction created if opening_balance != 0. AuditLog CREATE Account.
- **Auth Required:** Yes

### GET `/accounts/{account_id}`
**Get a single account by ID.**

- **Response:** `200 OK` → `AccountResponse`
- **Errors:** `404 NOT_FOUND`
- **Auth Required:** Yes

### PATCH `/accounts/{account_id}`
**Update account fields.**

- **Request:** `AccountUpdate`
  ```json
  {"name": "New Name", "type": "cash", "is_active": false}
  ```
- **Response:** `200 OK` → `AccountResponse`
- **Errors:** `404 NOT_FOUND`
- **Side Effects:** AuditLog UPDATE Account (with changes JSONB). Only if actual changes made.
- **Auth Required:** Yes

### DELETE `/accounts/{account_id}`
**Soft-delete an account.**

- **Response:** `204 No Content`
- **Errors:** `404 NOT_FOUND`
- **Business Rules:** Sets `is_deleted=True`, `deleted_at=now`, `is_active=False`. Transactions are preserved.
- **Side Effects:** AuditLog DELETE Account.
- **Auth Required:** Yes

---

## Transactions (`/api/v1/transactions`)

### GET `/transactions/`
**List transactions with filtering, search, and pagination.**

- **Query Parameters:**
  - `account_id: int` (optional) — filter by account
  - `category_id: int` (optional) — filter by category
  - `date_from: datetime` (optional) — start date
  - `date_to: datetime` (optional) — end date
  - `min_amount: Decimal` (optional) — minimum amount
  - `max_amount: Decimal` (optional) — maximum amount
  - `search: str` (optional) — search in payee and memo (case-insensitive, LIKE wildcards escaped)
  - `cleared: bool` (optional) — filter by cleared status
  - `page: int` (default=1, min=1) — page number
  - `page_size: int` (default=50, min=1, max=200) — items per page
- **Response:** `200 OK` → `list[TransactionResponse]`
- **Business Rules:** All filters are AND-combined. Only non-deleted transactions returned. Ordered by transaction_date DESC, id DESC. Includes splits via selectinload.
- **Auth Required:** Yes

### POST `/transactions/`
**Create a new transaction with optional splits and tags.**

- **Request:** `TransactionCreate`
  ```json
  {
    "account_id": 1,
    "transaction_date": "2024-01-15T10:30:00Z",
    "amount": "-42.50",
    "payee": "Grocery Store",
    "memo": "Weekly groceries",
    "category_id": 5,
    "tag_ids": [1, 3],
    "splits": [
      {"amount": "-30.00", "category_id": 5, "memo": "Food"},
      {"amount": "-12.50", "category_id": 6, "memo": "Cleaning"}
    ]
  }
  ```
- **Response:** `201 Created` → `TransactionResponse`
- **Errors:** `404 NOT_FOUND` (account), `422 SPLIT_MISMATCH`
- **Business Rules:** Account must belong to user and not be deleted. `transaction_date` must be timezone-aware. If splits provided, `SUM(splits.amount) == amount`. Duplicate hash computed. Tags verified to belong to user.
- **Side Effects:** Transaction created. Splits created. Tags linked. AuditLog CREATE Transaction.
- **Auth Required:** Yes

### PATCH `/transactions/{transaction_id}`
**Update a transaction with optimistic locking.**

- **Request:** `TransactionUpdate`
  ```json
  {"amount": "-55.00", "payee": "Updated Payee", "version": 1}
  ```
- **Response:** `200 OK` → `TransactionResponse`
- **Errors:** `404 NOT_FOUND`, `403 SYSTEM_TRANSACTION`, `409 RECONCILED`, `409 VERSION_CONFLICT`
- **Business Rules:** `version` is REQUIRED. Must match DB version. System transactions cannot be edited. Reconciled transactions cannot be edited. If amount changes and splits exist, splits are re-validated.
- **Side Effects:** Version incremented (only if changes made). AuditLog UPDATE Transaction (only if changes made). Row-level lock acquired during update.
- **Auth Required:** Yes

### DELETE `/transactions/{transaction_id}`
**Soft-delete a transaction.**

- **Response:** `204 No Content`
- **Errors:** `404 NOT_FOUND`, `403 SYSTEM_TRANSACTION`, `409 RECONCILED`
- **Business Rules:** System transactions cannot be deleted. Reconciled transactions cannot be deleted.
- **Side Effects:** `is_deleted=True`, `deleted_at=now`. AuditLog DELETE Transaction. Row-level lock acquired during delete.
- **Auth Required:** Yes

---

## Categories (`/api/v1/categories`)

### GET `/categories/`
**List all non-deleted categories for the current user.**

- **Response:** `200 OK` → `list[CategoryResponse]`
- **Auth Required:** Yes

### POST `/categories/`
**Create a category with optional parent.**

- **Request:** `CategoryCreate`
  ```json
  {"name": "Groceries", "parent_id": 1}
  ```
- **Response:** `201 Created` → `CategoryResponse`
- **Errors:** `404 NOT_FOUND` (parent)
- **Business Rules:** If `parent_id` provided, parent must exist and belong to user.
- **Side Effects:** AuditLog CREATE Category.
- **Auth Required:** Yes

### PATCH `/categories/{category_id}`
**Update category name or parent.**

- **Request:** `CategoryUpdate`
  ```json
  {"name": "Food", "parent_id": 2}
  ```
- **Response:** `200 OK` → `CategoryResponse`
- **Errors:** `404 NOT_FOUND`, `422 CIRCULAR_REF`
- **Business Rules:** Category cannot be its own parent. Deep cycle detection NOT implemented.
- **Side Effects:** AuditLog UPDATE Category (only if changes made).
- **Auth Required:** Yes

### DELETE `/categories/{category_id}`
**Soft-delete a category.**

- **Response:** `204 No Content`
- **Errors:** `404 NOT_FOUND`
- **Side Effects:** `is_deleted=True`, `deleted_at=now`. AuditLog DELETE Category.
- **Auth Required:** Yes

---

## Budgets (`/api/v1/budgets`)

### GET `/budgets/`
**List all non-deleted budgets with computed spending.**

- **Response:** `200 OK` → `list[BudgetResponse]`
  - `spent`: computed from negative transactions in the category within the budget's date range.
  - `remaining`: `budget.amount - spent`.
- **Auth Required:** Yes

### POST `/budgets/`
**Create a budget for a category.**

- **Request:** `BudgetCreate`
  ```json
  {"category_id": 5, "amount": "500.00", "period": "monthly", "start_date": "2024-01-01T00:00:00Z"}
  ```
- **Response:** `201 Created` → `BudgetResponse`
- **Business Rules:** `amount > 0`. `period` must be "monthly" or "yearly".
- **Side Effects:** AuditLog CREATE Budget.
- **Auth Required:** Yes

### PATCH `/budgets/{budget_id}`
**Update budget amount, period, or end_date.**

- **Request:** `BudgetUpdate`
  ```json
  {"amount": "600.00", "end_date": "2024-12-31T23:59:59Z"}
  ```
- **Response:** `200 OK` → `BudgetResponse`
- **Errors:** `404 NOT_FOUND`
- **Side Effects:** AuditLog UPDATE Budget (only if changes made).
- **Auth Required:** Yes

### DELETE `/budgets/{budget_id}`
**Soft-delete a budget.**

- **Response:** `204 No Content`
- **Errors:** `404 NOT_FOUND`
- **Side Effects:** AuditLog DELETE Budget.
- **Auth Required:** Yes

---

## Goals (`/api/v1/goals`)

### GET `/goals/`
**List all non-deleted goals.**

- **Response:** `200 OK` → `list[GoalResponse]`
- **Auth Required:** Yes

### POST `/goals/`
**Create a savings goal.**

- **Request:** `GoalCreate`
  ```json
  {"name": "Emergency Fund", "target_amount": "10000.00", "target_date": "2025-06-01T00:00:00Z"}
  ```
- **Response:** `201 Created` → `GoalResponse`
- **Business Rules:** `target_amount > 0`. `current_amount` starts at 0.00.
- **Side Effects:** AuditLog CREATE Goal.
- **Auth Required:** Yes

### PATCH `/goals/{goal_id}`
**Update goal fields (name, target_amount, current_amount).**

- **Request:** `GoalUpdate`
  ```json
  {"current_amount": "2500.00"}
  ```
- **Response:** `200 OK` → `GoalResponse`
- **Errors:** `404 NOT_FOUND`
- **Business Rules:** `current_amount` is manually updated by the user, not computed.
- **Side Effects:** AuditLog UPDATE Goal (only if changes made).
- **Auth Required:** Yes

### DELETE `/goals/{goal_id}`
**Soft-delete a goal.**

- **Response:** `204 No Content`
- **Errors:** `404 NOT_FOUND`
- **Side Effects:** AuditLog DELETE Goal.
- **Auth Required:** Yes

---

## Tags (`/api/v1/tags`)

### GET `/tags/`
**List all non-deleted tags.**

- **Response:** `200 OK` → `list[TagResponse]`
- **Auth Required:** Yes

### POST `/tags/`
**Create a tag.**

- **Request:** `TagCreate`
  ```json
  {"name": "Recurring", "color": "#FF5733"}
  ```
- **Response:** `201 Created` → `TagResponse`
- **Business Rules:** Color must be a valid hex code matching `^#[0-9A-Fa-f]{6}$`.
- **Side Effects:** AuditLog CREATE Tag.
- **Auth Required:** Yes

### PATCH `/tags/{tag_id}`
**Update tag name and/or color.**

- **Request:** `TagCreate` (reuses create schema)
  ```json
  {"name": "Important", "color": "#3498DB"}
  ```
- **Response:** `200 OK` → `TagResponse`
- **Errors:** `404 NOT_FOUND`
- **Side Effects:** AuditLog UPDATE Tag (only if changes made).
- **Auth Required:** Yes
- **NOTE:** Uses `TagCreate` as the request schema (not a separate update schema). Both fields are required.

### DELETE `/tags/{tag_id}`
**Soft-delete a tag.**

- **Response:** `204 No Content`
- **Errors:** `404 NOT_FOUND`
- **Side Effects:** AuditLog DELETE Tag.
- **Auth Required:** Yes

---

## Health Check

### GET `/health`
- **Response:** `200 OK` → `{"status": "ok"}`
- **Auth Required:** No

---

## OpenAPI / Swagger

- **OpenAPI JSON:** `GET /api/v1/openapi.json`
- **Swagger UI:** `GET /api/v1/docs`
- **ReDoc:** `GET /api/v1/redoc`
