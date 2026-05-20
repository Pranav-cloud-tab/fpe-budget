# Known Limitations

This document catalogues all known risks, tradeoffs, design compromises, and scalability bottlenecks in the FPE Budget application. Nothing is sugarcoated.

---

## Critical Risks

### 1. No IP-Based Rate Limiting
**Config `AUTH_RATE_LIMIT = "5/minute"` is defined but NOT wired to any middleware.**

The only brute-force protection is per-account lockout after 5 failed attempts. An attacker can:
- Attempt logins against many different accounts without any rate limit.
- Perform credential stuffing attacks at full speed.

**File:** `config.py` (line 38), `main.py` (no rate-limit middleware)  
**Severity:** HIGH

### 2. No HTTPS Enforcement
The application does not enforce HTTPS. JWTs and credentials can be transmitted in plaintext if a reverse proxy (nginx/Traefik) is not configured.

**Severity:** HIGH (deployment-dependent)

### 3. Split Integrity Not Enforced at DB Level
The invariant `SUM(splits.amount) == transaction.amount` is enforced ONLY in `transactions.py → _validate_splits()`. There is no database CHECK constraint or trigger. Direct DB inserts or updates can violate this invariant.

**File:** `transactions.py → _validate_splits()`  
**Severity:** MEDIUM (requires DB access to exploit)

### 4. No Deep Cycle Detection for Categories
`categories.py → update_category()` only checks direct self-reference (`parent_id == own id`). It does NOT detect deep cycles (A→B→C→A). A recursive CTE query would be needed.

**File:** `categories.py → update_category()` (line 87)  
**Severity:** LOW (unlikely in practice but possible)

---

## Design Tradeoffs

### 5. Computed Balance (No Stored Balance)
Account balance is computed as `SUM(transactions.amount)` on every read.

**Pro:** Balance can never be stale or inconsistent.  
**Con:** Every balance read requires a full aggregate query over all account transactions.  
**File:** `accounts.py → _compute_balance()`  
**Impact at scale:** For accounts with 10,000+ transactions, balance computation becomes expensive.

### 6. Single-Server Architecture
JWT uses HS256 (symmetric signing). The same `SECRET_KEY` must be available on every server that validates tokens. Currently, this works because there's only one server.

**Impact:** Cannot scale to multiple servers without sharing the secret or switching to RS256 (asymmetric).

### 7. No Service Layer
All business logic lives directly in route handlers. There is no separate service layer.

**Impact:** Makes unit testing of business logic difficult. All tests require HTTP client setup.  
**Files:** `api/*.py`

### 8. SQLite in Tests, PostgreSQL in Production
Tests use SQLite (in-memory via `aiosqlite`). This means:
- `SELECT ... FOR UPDATE` is not tested (SQLite doesn't support it).
- JSONB behavior is not tested.
- PostgreSQL-specific constraint behaviors may differ.

**File:** `tests/conftest.py`  
**Impact:** Tests may pass while production-specific behaviors fail.

---

## Missing Functionality (Schema-Only Models)

### 9. RecurringRule Model Has No Implementation
The `RecurringRule` model exists in the database schema but:
- No API endpoints exist for creating/managing recurring rules
- No job scheduler exists to execute them
- The `jobs/` directory is empty

**File:** `models/models.py → RecurringRule`

### 10. ImportJob Model Has No Implementation
The `ImportJob` model exists but:
- No API endpoint for file upload/import
- No CSV/OFX parsing logic
- The `duplicate_hash` on Transaction was designed for this but is unused

**File:** `models/models.py → ImportJob`

### 11. Attachment Model Has No Implementation
The `Attachment` model exists but:
- No file upload/download endpoints
- No storage backend (S3, filesystem, etc.)
- The `checksum` field is never computed

**File:** `models/models.py → Attachment`

---

## Scalability Bottlenecks

### 12. No Database Connection Pool Tuning
Uses asyncpg defaults for connection pool size. With 4 workers, each creating their own pool, this could exhaust PostgreSQL connection limits under load.

**File:** `db/session.py`

### 13. No Caching
Every request hits the database. Balance computation, budget spending, and category listing are all live queries. No Redis, no in-memory cache.

### 14. selectin Loading on User Relationships
`User.accounts`, `User.categories`, and `User.tags` all use `lazy="selectin"`. This eagerly loads all child records on every User access, even when they're not needed.

**File:** `models/models.py → User` (relationships)  
**Impact:** N+1 is avoided, but over-fetching grows linearly with user data.

### 15. No Pagination on External Balance/Budget Queries
`GET /accounts/` computes balance for every single account. If a user has 50 accounts, this is 50 aggregate queries. No pagination.

**File:** `accounts.py → list_accounts()`

---

## Security Gaps

### 16. No Token Blacklist for Access Tokens
Access tokens are stateless JWTs with a 15-minute lifetime. If a user is compromised and their password is changed, existing access tokens remain valid for up to 15 minutes.

The `get_current_user` dependency mitigates this partially by checking the `locked_until` field, but changing a password does not lock the account.

### 17. No Audit Log Retention Policy
The `AuditLog` table grows indefinitely. There is no cleanup job, no archival process, and no TTL.

### 18. Error Handling Gaps on Unique Constraints
Only `Account` (uq_account_user_name) and `User` (unique email) have explicit `IntegrityError` handling. For `Category`, `Tag`, and `Budget` unique constraint violations:
- The error is caught by the global exception handler.
- The client receives a generic 500 `INTERNAL_ERROR`.
- No specific error code is returned.

**Files:** `categories.py`, `tags.py`, `budgets.py`

### 19. No Request Size Limits
No middleware limits request body size. A malicious client could send arbitrarily large JSON payloads.

### 20. Timing Attacks on Login
The generic "Invalid email or password" message prevents enumeration, but the timing difference between "user not found" (fast) and "user found + Argon2 verification" (slow) could reveal whether an email exists.

---

## Data Integrity Gaps

### 21. No Reconciliation Endpoint
The `reconciled` field exists on Transaction but no API endpoint allows setting it. It can only be set via direct DB access.

### 22. Goal Progress Is Manual
`Goal.current_amount` is manually updated by the user. There is no automatic tracking from transactions. Progress data could be incorrect or stale.

### 23. No Soft-Delete Cleanup
Soft-deleted records remain in the database permanently. There is no background job to hard-delete old soft-deleted records.

### 24. No Automatic Tag Cleanup on Transaction Delete
When a transaction is soft-deleted, its tag associations in the `transaction_tags` table remain. There is no cascade behavior for soft deletes.
