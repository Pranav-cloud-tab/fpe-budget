# Financial Integrity

## Overview

This document describes how the FPE Budget application ensures financial data integrity: split rules, transaction immutability, system transactions, audit guarantees, and reconciliation safety.

## Money Representation

**Rule: All money uses `NUMERIC(12,2)` in PostgreSQL and `Decimal` in Python. Never float.**

- Database: `Column(Numeric(12, 2))` — supports up to 9,999,999,999.99
- Pydantic schemas: `Decimal` type with `decimal_places=2`
- Python operations: `Decimal` arithmetic only

**What would break if floats were used:** Floating-point representation errors (e.g., `0.1 + 0.2 = 0.30000000000000004`) would cause balance discrepancies and split validation failures.

**Enforced in:** `models/models.py` (all amount columns), `schemas/schemas.py` (all Decimal fields)

## Amount Sign Convention

| Amount Sign | Meaning  | Example                    |
|-------------|----------|----------------------------|
| Positive    | Income   | +500.00 = salary deposit   |
| Negative    | Expense  | -42.50 = grocery purchase  |

This convention is used throughout the system:
- `accounts.py → _compute_balance()`: SUM of all amounts (positive + negative)
- `budgets.py → _compute_spending()`: filters on `Transaction.amount < 0` (expenses only), then applies `ABS()` for display

## Split Transaction Rules

**Invariant:** If a transaction has splits, `SUM(splits.amount) == transaction.amount`.

**Enforcement:**
- `transactions.py → _validate_splits()` — called at create time
- `transactions.py → update_transaction()` — re-validates when amount changes (BUG-1 FIX)

**What would break if removed:** Split lines would not balance against the parent transaction, creating phantom or missing money in the ledger.

**WARNING:** This validation is application-level only. There is no database CHECK constraint. Direct DB inserts can bypass this invariant.

**File:Function references:**
- Validation: `transactions.py → _validate_splits()`
- Create-time check: `transactions.py → create_transaction()` line 126
- Update-time check: `transactions.py → update_transaction()` (BUG-1 FIX)

## System Transactions

System transactions are auto-generated records with `is_system=True`.

**Current use case:** Opening balance on account creation.

When an account is created with a non-zero `opening_balance`:
1. An `Account` record is created.
2. A `Transaction` is created with `is_system=True`, `cleared=True`, `payee="Opening Balance"`.
3. This transaction's amount equals the opening balance.
4. The account's computed balance immediately reflects this amount.

**Immutability:** System transactions **CANNOT** be edited or deleted.
- Edit guard: `transactions.py → update_transaction()` (BUG-A FIX)
- Delete guard: `transactions.py → delete_transaction()`

**What would break if guards were removed:** Users could alter or delete their opening balance, corrupting the account's historical balance and audit trail.

**File:Function references:**
- Creation: `accounts.py → create_account()` lines 94–107
- Edit protection: `transactions.py → update_transaction()` lines 199–203
- Delete protection: `transactions.py → delete_transaction()` lines 274–278

## Reconciliation Safety

Reconciled transactions (`reconciled=True`) are immutable. They **CANNOT** be edited or deleted.

**Purpose:** Once a transaction is reconciled with a bank statement, any modification would invalidate the reconciliation and create discrepancies between the app and the bank's records.

**Guards:**
- Edit: `transactions.py → update_transaction()` — returns 409 RECONCILED
- Delete: `transactions.py → delete_transaction()` — returns 409 RECONCILED

**KNOWN LIMITATION:** There is no API endpoint to set `reconciled=True`. The `reconciled` field exists in the model but no endpoint exposes it. The only way to set it is via direct DB update. The `TransactionUpdate` schema does not include a `reconciled` field.

## Computed Balance

Account balance = `SUM(transactions.amount WHERE account_id=X AND is_deleted=False)`

- **Never stored:** No `balance` column on `Account`.
- **Always computed:** Via `accounts.py → _compute_balance()`.
- **Includes system transactions:** Opening balance transactions are included.
- **Excludes soft-deleted:** Soft-deleted transactions are filtered out.

**What would break if balance were stored:**
1. Any transaction create/update/delete would need to also update the stored balance (double-write).
2. Concurrent modifications could cause the stored balance to drift from actual transactions.
3. Rollback scenarios would leave stale balances.

## Audit Guarantees

Every data-changing operation creates an `AuditLog` entry. The audit log is created within the same database transaction as the data change.

**Guarantee:** If the data change is committed, the audit log is committed. If the data change is rolled back, the audit log is also rolled back. There is never an orphaned audit entry.

**Implementation:** `security.py → create_audit_log()` uses `db.flush()` (not `db.commit()`), so the audit entry is part of the caller's transaction.

**Audit coverage:**

| Entity        | CREATE | UPDATE | DELETE | Notes                           |
|---------------|--------|--------|--------|---------------------------------|
| User          | ✅      | ❌      | ❌      | Only on registration            |
| Account       | ✅      | ✅      | ✅      | Changes JSONB logged            |
| Transaction   | ✅      | ✅      | ✅      | Version changes logged          |
| Category      | ✅      | ✅      | ✅      |                                 |
| Budget        | ✅      | ✅      | ✅      |                                 |
| Goal          | ✅      | ✅      | ✅      |                                 |
| Tag           | ✅      | ✅      | ✅      |                                 |

**Auth-specific audit events:** LOGIN, LOGOUT, FAILED_LOGIN, TOKEN_REUSE_DETECTED, REVOKE_ALL_SESSIONS

## Duplicate Detection

Transactions have a `duplicate_hash` field: `SHA-256(date|amount|payee)`.

- **Computed in:** `models.py → Transaction.compute_duplicate_hash()`
- **Set in:** `transactions.py → create_transaction()` line 138
- **Indexed:** `idx_transactions_duplicate_hash(duplicate_hash)`

**KNOWN LIMITATION:** The hash is computed and stored but there is **no logic that queries or compares hashes**. The `ImportJob` model (which would use this for dedup during CSV imports) has no associated API or processing logic. The duplicate detection infrastructure exists but is non-functional.
