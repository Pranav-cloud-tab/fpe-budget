# Concurrency and Race Conditions

## Overview

The FPE Budget application uses two layers of concurrency control for transaction updates: pessimistic row locking (SELECT FOR UPDATE) and optimistic locking (version column). Other entities rely solely on the session-per-request model.

## Transaction Update: Dual-Layer Locking

### Layer 1: Pessimistic Locking (SELECT FOR UPDATE)

When updating or deleting a Transaction, the query uses `.with_for_update()`:

```python
select(Transaction)
    .with_for_update()
    .where(Transaction.id == transaction_id, ...)
```

**Effect:** PostgreSQL acquires an exclusive row lock on the selected transaction. Any other transaction attempting to read the same row `FOR UPDATE` will **block** until the first transaction commits or rolls back.

**Purpose:** Prevents two concurrent requests from reading the same version of a transaction simultaneously. Without this, two requests could both read `version=1`, both pass the optimistic locking check, and both write — causing a lost update.

**File:Function references:**
- `transactions.py → update_transaction()` — `.with_for_update()` on select
- `transactions.py → delete_transaction()` — `.with_for_update()` on select

### Layer 2: Optimistic Locking (Version Column)

The `Transaction` model has a `version` column (Integer, default=1).

**Flow:**
1. Client reads a transaction → receives `version: 1` in the response.
2. Client sends an update with `version: 1` in the request body.
3. Server compares `data.version` against `txn.version`.
4. If they match → apply changes, increment `version` to 2.
5. If they don't match → return 409 `VERSION_CONFLICT`.

**Purpose:** Provides user-facing conflict detection. Even though the row lock prevents true concurrent writes, optimistic locking catches the scenario where a user's read is stale (they read version 1, but someone else updated to version 2 before they submitted their edit).

**Enforced in:** `transactions.py → update_transaction()` — version check  
**Schema requirement:** `TransactionUpdate.version: int` — required field (not optional)

### Why Both?

| Scenario                                            | Pessimistic (FOR UPDATE) | Optimistic (version) |
|-----------------------------------------------------|--------------------------|----------------------|
| Two concurrent DB transactions updating same row    | ✅ Blocks second tx       | ✅ Rejects stale version |
| User A reads, User B edits, User A submits stale    | ❌ No protection          | ✅ Rejects stale version |
| Two requests arrive simultaneously                  | ✅ Serializes execution   | ✅ Second request rejected |

**The combination ensures:** No lost updates under any scenario — concurrent DB access or stale client state.

## Session-Per-Request Model

Every API request gets its own `AsyncSession` via the `get_db()` dependency:

```python
async with AsyncSessionLocal() as session:
    try:
        yield session
        await session.commit()
    except Exception:
        await session.rollback()
        raise
```

**Isolation level:** PostgreSQL's default `READ COMMITTED`.

**Implications:**
- Each request sees committed state at the time of each query (not a snapshot).
- Within a single request, multiple queries may see different states if other requests commit between them.
- This is acceptable for the current application because critical operations (transaction updates) use row-level locks.

## Failure Scenarios

### Scenario 1: Concurrent Transaction Updates
1. Request A and Request B both try to update Transaction #42.
2. Request A acquires the `FOR UPDATE` lock.
3. Request B blocks, waiting for the lock.
4. Request A applies changes, increments version from 1 to 2, commits.
5. Request B unblocks, reads the row — sees version 2.
6. Request B sent `version: 1` → version check fails → 409 returned.

**Result:** No lost updates. Second user gets a clear conflict error.

### Scenario 2: Concurrent Account Balance Reads
1. Request A reads account balance (SUM query).
2. Request B creates a new transaction for the same account.
3. Request B commits.
4. Request A's balance is now stale (it was computed before B's transaction).

**Result:** Request A returns a slightly stale balance. This is acceptable because balance is always re-computed on the next read.

### Scenario 3: Concurrent Soft Delete + Update
1. Request A tries to soft-delete Transaction #42 (acquires FOR UPDATE lock).
2. Request B tries to update Transaction #42 (blocks on FOR UPDATE).
3. Request A sets `is_deleted=True`, commits, releases lock.
4. Request B unblocks, reads row — finds `is_deleted=True` → 404 returned.

**Result:** No inconsistency. The second request correctly sees the deleted state.

### Scenario 4: Refresh Token Rotation Race
1. Client A and Client B both hold the same refresh token (e.g., shared session).
2. Client A sends refresh → old token revoked, new pair issued.
3. Client B sends refresh with the same (now revoked) token.
4. System detects reuse → revokes ALL tokens for the user → 401 TOKEN_REUSE.

**Result:** All sessions are revoked as a safety measure. Both clients must re-authenticate.

## Entities WITHOUT Concurrency Control

Only `Transaction` has optimistic locking and row-level locks.

All other entities (Account, Category, Tag, Budget, Goal) use simple read-modify-write without any locking:
- No `version` column
- No `SELECT FOR UPDATE`
- Last-write-wins semantics

**Risk:** If two users (or the same user in two tabs) update the same Account simultaneously, one update may be silently overwritten.

**Mitigation:** This is a personal finance app — single-user access is the expected pattern. Multi-user concurrent editing of the same account/category is unlikely.

## PostgreSQL Isolation Level

The application uses PostgreSQL's default: `READ COMMITTED`.

| Property        | Behavior                                         |
|-----------------|--------------------------------------------------|
| Dirty reads     | ❌ Not possible                                   |
| Non-repeatable  | ✅ Possible (another tx commits between reads)    |
| Phantom reads   | ✅ Possible                                       |
| Serializable    | ❌ Not configured                                 |

The application does not configure `SERIALIZABLE` isolation because:
1. The row-level lock on Transaction provides sufficient protection for the most critical operations.
2. `SERIALIZABLE` would add performance overhead and increase retry complexity.
