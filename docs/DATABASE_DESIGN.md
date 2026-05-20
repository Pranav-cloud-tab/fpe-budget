# Database Design

## Overview

PostgreSQL 15 with async access via `asyncpg` and `SQLAlchemy 2.0` ORM (DeclarativeBase).  
All models defined in: `backend/app/models/models.py`

## Entity Relationship Diagram

```mermaid
erDiagram
    User ||--o{ Account : owns
    User ||--o{ Category : owns
    User ||--o{ Tag : owns
    User ||--o{ RefreshToken : has
    User ||--o{ Budget : creates
    User ||--o{ Goal : creates
    User ||--o{ RecurringRule : creates
    User ||--o{ ImportJob : starts
    User ||--o{ AuditLog : generates
    User ||--o{ Attachment : uploads
    User ||--o{ Transaction : creates

    Account ||--o{ Transaction : contains
    Category ||--o{ Transaction : classifies
    Category ||--o{ TransactionSplit : classifies
    Category ||--o{ Budget : targets
    Category ||--o| Category : parents

    Transaction ||--o{ TransactionSplit : "splits into"
    Transaction }o--o{ Tag : "tagged with"
```

## Models

### User
| Column                | Type              | Constraints                   | Notes                                    |
|-----------------------|-------------------|-------------------------------|------------------------------------------|
| id                    | Integer           | PK, indexed                   |                                          |
| email                 | String(255)       | UNIQUE, indexed, NOT NULL     |                                          |
| password_hash         | String(255)       | NOT NULL                      | Argon2 hash                              |
| is_active             | Boolean           | NOT NULL, default=True        |                                          |
| failed_login_attempts | Integer           | NOT NULL, default=0           | Brute-force counter                      |
| locked_until          | DateTime(tz)      | nullable                      | Lock expiry timestamp                    |
| created_at            | DateTime(tz)      | NOT NULL, server_default=now  |                                          |
| updated_at            | DateTime(tz)      | server_default=now, onupdate  |                                          |

### RefreshToken
| Column      | Type         | Constraints               | Notes                                    |
|-------------|--------------|---------------------------|------------------------------------------|
| id          | Integer      | PK, indexed               |                                          |
| user_id     | Integer      | FK → users.id CASCADE     |                                          |
| token_hash  | String(255)  | UNIQUE, NOT NULL          | SHA-256 of raw token                     |
| expires_at  | DateTime(tz) | NOT NULL                  |                                          |
| revoked     | Boolean      | NOT NULL, default=False   | Set on rotation, logout, theft detection |
| user_agent  | String(512)  | nullable                  | For audit/forensics                      |
| created_at  | DateTime(tz) | NOT NULL, server_default  |                                          |

### Account
| Column      | Type         | Constraints               | Notes                           |
|-------------|--------------|---------------------------|---------------------------------|
| id          | Integer      | PK, indexed               |                                 |
| user_id     | Integer      | FK → users.id CASCADE     |                                 |
| name        | String(255)  | NOT NULL                  |                                 |
| type        | String(50)   | NOT NULL                  | bank, cash, credit_card         |
| currency    | String(3)    | NOT NULL, default=USD     | ISO 4217                        |
| is_active   | Boolean      | NOT NULL, default=True    |                                 |
| is_deleted  | Boolean      | NOT NULL, default=False   | Soft delete                     |
| deleted_at  | DateTime(tz) | nullable                  |                                 |
| created_at  | DateTime(tz) | NOT NULL, server_default  |                                 |
| updated_at  | DateTime(tz) | server_default, onupdate  |                                 |

**Indexes:** `idx_accounts_user_created(user_id, created_at)`  
**Constraints:** `uq_account_user_name(user_id, name)` — no duplicate names per user

### Category
| Column    | Type         | Constraints                     | Notes              |
|-----------|--------------|---------------------------------|--------------------|
| id        | Integer      | PK, indexed                     |                    |
| user_id   | Integer      | FK → users.id CASCADE           |                    |
| name      | String(255)  | NOT NULL                        |                    |
| parent_id | Integer      | FK → categories.id, nullable    | Self-referential   |
| is_deleted| Boolean      | NOT NULL, default=False         |                    |
| deleted_at| DateTime(tz) | nullable                        |                    |
| created_at| DateTime(tz) | NOT NULL, server_default        |                    |

**Constraints:** `uq_category_user_name_parent(user_id, name, parent_id)` — unique per parent

### Tag
| Column    | Type         | Constraints                   | Notes           |
|-----------|--------------|-------------------------------|-----------------|
| id        | Integer      | PK, indexed                   |                 |
| user_id   | Integer      | FK → users.id CASCADE         |                 |
| name      | String(100)  | NOT NULL                      |                 |
| color     | String(7)    | NOT NULL, default=#6B7280     | Hex color       |
| is_deleted| Boolean      | NOT NULL, default=False       |                 |
| deleted_at| DateTime(tz) | nullable                      |                 |
| created_at| DateTime(tz) | NOT NULL, server_default      |                 |

**Constraints:** `uq_tag_user_name(user_id, name)` — unique per user

### Transaction
| Column           | Type          | Constraints                    | Notes                            |
|------------------|---------------|--------------------------------|----------------------------------|
| id               | Integer       | PK, indexed                    |                                  |
| user_id          | Integer       | FK → users.id CASCADE          | Denormalized for auth queries    |
| account_id       | Integer       | FK → accounts.id RESTRICT      | Prevents account hard-delete     |
| transaction_date | DateTime(tz)  | NOT NULL                       |                                  |
| amount           | Numeric(12,2) | NOT NULL                       | Positive=income, negative=expense|
| payee            | String(255)   | nullable                       |                                  |
| memo             | String(1000)  | nullable                       |                                  |
| category_id      | Integer       | FK → categories.id SET NULL    |                                  |
| cleared          | Boolean       | NOT NULL, default=False        |                                  |
| reconciled       | Boolean       | NOT NULL, default=False        | Immutable once True              |
| version          | Integer       | NOT NULL, default=1            | Optimistic locking               |
| is_system        | Boolean       | NOT NULL, default=False        | System-generated (e.g. opening)  |
| duplicate_hash   | String(64)    | nullable                       | SHA-256 for import dedup         |
| is_deleted       | Boolean       | NOT NULL, default=False        | Soft delete                      |
| deleted_at       | DateTime(tz)  | nullable                       |                                  |
| created_at       | DateTime(tz)  | NOT NULL, server_default       |                                  |
| updated_at       | DateTime(tz)  | server_default, onupdate       |                                  |

**Indexes:**
- `idx_transactions_account_date(account_id, transaction_date)`
- `idx_transactions_user_date(user_id, transaction_date)`
- `idx_transactions_duplicate_hash(duplicate_hash)`

### TransactionSplit
| Column         | Type          | Constraints                   | Notes                        |
|----------------|---------------|-------------------------------|------------------------------|
| id             | Integer       | PK, indexed                   |                              |
| transaction_id | Integer       | FK → transactions.id CASCADE  |                              |
| category_id    | Integer       | FK → categories.id SET NULL   |                              |
| amount         | Numeric(12,2) | NOT NULL                      | SUM must equal parent amount |
| memo           | String(500)   | nullable                      |                              |

**Invariant:** `SUM(splits.amount) == parent_transaction.amount` — enforced in `transactions.py → _validate_splits()`, NOT at DB level.

### Budget
| Column      | Type          | Constraints                   | Notes                  |
|-------------|---------------|-------------------------------|------------------------|
| id          | Integer       | PK, indexed                   |                        |
| user_id     | Integer       | FK → users.id CASCADE         |                        |
| category_id | Integer       | FK → categories.id CASCADE    |                        |
| amount      | Numeric(12,2) | NOT NULL                      | Must be > 0 (schema)  |
| period      | String(20)    | NOT NULL                      | monthly, yearly        |
| start_date  | DateTime(tz)  | NOT NULL                      |                        |
| end_date    | DateTime(tz)  | nullable                      |                        |
| is_deleted  | Boolean       | NOT NULL, default=False       |                        |
| deleted_at  | DateTime(tz)  | nullable                      |                        |
| created_at  | DateTime(tz)  | NOT NULL, server_default      |                        |
| updated_at  | DateTime(tz)  | server_default, onupdate      |                        |

**Constraints:** `uq_budget_user_cat_period(user_id, category_id, period, start_date)`

### Goal
| Column         | Type          | Constraints              | Notes                         |
|----------------|---------------|--------------------------|-------------------------------|
| id             | Integer       | PK, indexed              |                               |
| user_id        | Integer       | FK → users.id CASCADE    |                               |
| name           | String(255)   | NOT NULL                 |                               |
| target_amount  | Numeric(12,2) | NOT NULL                 |                               |
| current_amount | Numeric(12,2) | NOT NULL, default=0.00   | Manually updated, not computed|
| target_date    | DateTime(tz)  | nullable                 |                               |
| is_deleted     | Boolean       | NOT NULL, default=False  |                               |
| deleted_at     | DateTime(tz)  | nullable                 |                               |
| created_at     | DateTime(tz)  | NOT NULL, server_default |                               |
| updated_at     | DateTime(tz)  | server_default, onupdate |                               |

### RecurringRule
**STATUS: Schema-only placeholder. No API endpoints or job scheduler implemented.**

| Column        | Type          | Constraints                   | Notes                    |
|---------------|---------------|-------------------------------|--------------------------|
| id            | Integer       | PK, indexed                   |                          |
| user_id       | Integer       | FK → users.id CASCADE         |                          |
| account_id    | Integer       | FK → accounts.id CASCADE      |                          |
| amount        | Numeric(12,2) | NOT NULL                      |                          |
| payee         | String(255)   | nullable                      |                          |
| category_id   | Integer       | FK → categories.id SET NULL   |                          |
| memo          | String(500)   | nullable                      |                          |
| frequency     | String(20)    | NOT NULL                      | daily/weekly/monthly/yearly |
| next_run_date | DateTime(tz)  | NOT NULL                      |                          |
| is_paused     | Boolean       | NOT NULL, default=False       |                          |
| last_job_key  | String(100)   | UNIQUE, nullable              | Idempotency key          |
| is_deleted    | Boolean       | NOT NULL, default=False       |                          |
| created_at    | DateTime(tz)  | NOT NULL, server_default      |                          |
| updated_at    | DateTime(tz)  | server_default, onupdate      |                          |

### ImportJob
**STATUS: Schema-only placeholder. No import processing logic implemented.**

| Column          | Type         | Constraints              | Notes           |
|-----------------|--------------|--------------------------|-----------------|
| id              | Integer      | PK, indexed              |                 |
| user_id         | Integer      | FK → users.id CASCADE    |                 |
| status          | String(20)   | NOT NULL, default=pending| pending/processing/completed/failed |
| total_rows      | Integer      | NOT NULL, default=0      |                 |
| imported_rows   | Integer      | NOT NULL, default=0      |                 |
| duplicates_found| Integer      | NOT NULL, default=0      |                 |
| error_message   | String(2000) | nullable                 |                 |
| created_at      | DateTime(tz) | NOT NULL, server_default |                 |
| completed_at    | DateTime(tz) | nullable                 |                 |

### AuditLog
| Column      | Type         | Constraints              | Notes                           |
|-------------|--------------|--------------------------|----------------------------------|
| id          | Integer      | PK, indexed              |                                  |
| user_id     | Integer      | FK → users.id SET NULL   | SET NULL: preserves logs on user delete |
| action      | String(50)   | NOT NULL                 | CREATE/UPDATE/DELETE/LOGIN/etc.  |
| entity_type | String(100)  | NOT NULL                 | e.g. "Transaction", "Account"   |
| entity_id   | Integer      | nullable                 |                                  |
| changes     | JSONB        | nullable                 | {"field": {"old": X, "new": Y}} |
| timestamp   | DateTime(tz) | NOT NULL, server_default |                                  |

**Indexes:** `idx_audit_user_time(user_id, timestamp)`

### Attachment
**STATUS: Schema-only placeholder. No file upload/download logic implemented.**

| Column      | Type         | Constraints              | Notes                     |
|-------------|--------------|--------------------------|---------------------------|
| id          | Integer      | PK, indexed              |                           |
| user_id     | Integer      | FK → users.id CASCADE    |                           |
| entity_type | String(100)  | NOT NULL                 | Polymorphic (no FK)       |
| entity_id   | Integer      | NOT NULL                 | Polymorphic (no FK)       |
| file_path   | String(500)  | NOT NULL                 |                           |
| file_name   | String(255)  | NOT NULL                 |                           |
| mime_type   | String(100)  | nullable                 |                           |
| checksum    | String(64)   | nullable                 | SHA-256 (not computed yet)|
| created_at  | DateTime(tz) | NOT NULL, server_default |                           |

### transaction_tags (Association Table)
| Column         | Type    | Constraints             | Notes              |
|----------------|---------|-------------------------|--------------------|
| transaction_id | Integer | FK → transactions.id, PK| Composite PK       |
| tag_id         | Integer | FK → tags.id, PK        | Composite PK       |

## Soft Delete Strategy

Tables with soft delete: Account, Category, Tag, Transaction, Budget, Goal, RecurringRule.

Pattern:
- `is_deleted: Boolean` — flag for filtering in queries.
- `deleted_at: DateTime` — timestamp of when the soft delete occurred.

All list/get queries filter on `is_deleted == False`.  
Soft-deleted records remain in the database for audit trail and FK integrity.

## Versioning (Optimistic Locking)

Only `Transaction` has optimistic locking via the `version` column.

Flow:
1. Client reads a transaction (version=N).
2. Client sends update with `version=N`.
3. Server checks: if `txn.version != N`, reject with 409 VERSION_CONFLICT.
4. If match, apply changes and set `version = N + 1`.

Additionally, `transactions.py` uses `SELECT ... FOR UPDATE` (pessimistic row lock) to prevent concurrent reads from the same row during updates.

## Numeric Precision and Money Handling

All money columns use `NUMERIC(12, 2)`:
- Max value: 9,999,999,999.99
- Precision: 2 decimal places
- Python type: `Decimal` (never `float`)

This prevents floating-point representation errors in financial calculations.  
Pydantic schemas enforce `Decimal` types and `decimal_places=2` on input.

## Concurrency Design

- **Session per request:** Each HTTP request gets its own `AsyncSession`.
- **Transaction boundary:** `get_db()` commits on success, rolls back on exception.
- **Row locking:** `SELECT ... FOR UPDATE` on Transaction update/delete.
- **Optimistic locking:** `version` column on Transaction.
- **No connection pooling configuration:** Uses asyncpg defaults.
