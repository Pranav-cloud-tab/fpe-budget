"""
Transactions router: CRUD with split validation, optimistic locking, and pagination.

Key rules:
- sum(splits.amount) MUST equal transaction.amount (if splits exist)
- Reconciled transactions cannot be edited unless explicitly forced
- Version field enforces optimistic locking
- Duplicate hash computed on import for dedup
"""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, func as sql_func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_user
from app.core.security import create_audit_log
from app.db.session import get_db
from app.models.models import Account, Tag, Transaction, TransactionSplit, User
from app.schemas.schemas import (
    TransactionCreate,
    TransactionResponse,
    TransactionUpdate,
)

router = APIRouter()


def _validate_splits(amount: Decimal, splits: list) -> None:
    """
    Enforce the split integrity invariant: SUM(split.amount) == transaction.amount.

    CRITICAL: If splits exist, they must exactly account for the full transaction amount.
    This prevents partial or phantom money in split transactions.
    This is called both at creation (create_transaction) and when the parent
    transaction amount changes (update_transaction, BUG-1 FIX).

    WARNING: This validation is application-level only. There is no DB CHECK constraint.
    Direct DB inserts can bypass this.
    """
    if not splits:
        return
    total = sum(s.amount for s in splits)
    if total != amount:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "SPLIT_MISMATCH",
                "message": f"Split amounts ({total}) do not equal transaction amount ({amount}).",
            },
        )


@router.get("/", response_model=list[TransactionResponse])
async def list_transactions(
    account_id: Optional[int] = Query(None),
    category_id: Optional[int] = Query(None),
    date_from: Optional[datetime] = Query(None),
    date_to: Optional[datetime] = Query(None),
    min_amount: Optional[Decimal] = Query(None),
    max_amount: Optional[Decimal] = Query(None),
    search: Optional[str] = Query(None),
    cleared: Optional[bool] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    List transactions with filtering, search, and pagination.
    All filters are AND-combined.
    """
    query = (
        select(Transaction)
        .options(selectinload(Transaction.splits))
        .where(
            Transaction.user_id == current_user.id,
            Transaction.is_deleted == False,  # noqa: E712
        )
        .order_by(Transaction.transaction_date.desc(), Transaction.id.desc())
    )

    if account_id is not None:
        query = query.where(Transaction.account_id == account_id)
    if category_id is not None:
        query = query.where(Transaction.category_id == category_id)
    if date_from is not None:
        query = query.where(Transaction.transaction_date >= date_from)
    if date_to is not None:
        query = query.where(Transaction.transaction_date <= date_to)
    if min_amount is not None:
        query = query.where(Transaction.amount >= min_amount)
    if max_amount is not None:
        query = query.where(Transaction.amount <= max_amount)
    if cleared is not None:
        query = query.where(Transaction.cleared == cleared)
    if search:
        # Search payee and memo (case-insensitive).
        # BUG-C FIX: Escape LIKE wildcards (% and _) to prevent unintended matches.
        # Without escaping, user input containing % or _ would match as wildcards,
        # allowing users to inadvertently (or maliciously) craft broad pattern matches.
        escaped = search.replace("%", "\\%").replace("_", "\\_")
        like_pattern = f"%{escaped}%"
        query = query.where(
            (Transaction.payee.ilike(like_pattern)) | (Transaction.memo.ilike(like_pattern))
        )

    # Pagination
    offset = (page - 1) * page_size
    query = query.offset(offset).limit(page_size)

    result = await db.execute(query)
    return result.scalars().all()


@router.post("/", response_model=TransactionResponse, status_code=status.HTTP_201_CREATED)
async def create_transaction(
    data: TransactionCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new transaction with optional splits and tags."""
    # Verify account belongs to user
    acct_result = await db.execute(
        select(Account).where(
            Account.id == data.account_id,
            Account.user_id == current_user.id,
            Account.is_deleted == False,  # noqa: E712
        )
    )
    if not acct_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Account not found."})

    # Validate splits
    _validate_splits(data.amount, data.splits)

    txn = Transaction(
        user_id=current_user.id,
        account_id=data.account_id,
        transaction_date=data.transaction_date,
        amount=data.amount,
        payee=data.payee,
        memo=data.memo,
        category_id=data.category_id,
    )
    # Compute duplicate hash
    txn.duplicate_hash = txn.compute_duplicate_hash()
    db.add(txn)
    await db.flush()

    # Add splits
    for split_data in data.splits:
        split = TransactionSplit(
            transaction_id=txn.id,
            category_id=split_data.category_id,
            amount=split_data.amount,
            memo=split_data.memo,
        )
        db.add(split)

    # Add tags
    if data.tag_ids:
        tag_result = await db.execute(
            select(Tag).where(Tag.id.in_(data.tag_ids), Tag.user_id == current_user.id)
        )
        tags = tag_result.scalars().all()
        txn.tags = list(tags)

    await db.flush()

    await create_audit_log(
        db, current_user.id, "CREATE", "Transaction", txn.id,
        changes={"amount": str(data.amount), "payee": data.payee, "account_id": data.account_id},
    )

    # Reload with splits
    await db.refresh(txn, attribute_names=["splits"])
    return txn


@router.patch("/{transaction_id}", response_model=TransactionResponse)
async def update_transaction(
    transaction_id: int,
    data: TransactionUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Update a transaction with optimistic locking.

    CONCURRENCY CONTROL — TWO LAYERS:
    1. SELECT ... FOR UPDATE (with_for_update): acquires a row-level lock in the DB.
       This prevents concurrent writes from reading the same row simultaneously.
       If another transaction holds the lock, this query blocks until it's released.
    2. Optimistic locking (version check): the client must send the current version.
       If the version doesn't match (another edit happened between read and write),
       409 VERSION_CONFLICT is returned. This provides user-facing conflict detection.

    IMMUTABILITY GUARDS:
    - System transactions (is_system=True) cannot be edited (BUG-A FIX).
    - Reconciled transactions (reconciled=True) cannot be edited.
    Both guards raise appropriate HTTP errors.

    SPLIT INTEGRITY:
    - If the transaction amount changes and splits exist, splits are re-validated
      (BUG-1 FIX). Without this, changing the amount could break the invariant
      SUM(splits.amount) == transaction.amount.

    VERSION INCREMENT:
    - Version is only incremented when actual field changes occur (BUG-5 FIX).
      Without this, no-op updates would increment the version, causing
      unnecessary conflicts for other clients.
    """
    result = await db.execute(
        select(Transaction)
        .options(selectinload(Transaction.splits))
        # Row-level lock: prevents concurrent modifications.
        .with_for_update()
        .where(
            Transaction.id == transaction_id,
            Transaction.user_id == current_user.id,
            Transaction.is_deleted == False,  # noqa: E712
        )
    )
    txn = result.scalar_one_or_none()
    if not txn:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Transaction not found."})

    # BUG-A FIX: System transactions (e.g., opening balance) cannot be edited.
    # Removing this would allow users to alter system-generated records.
    if txn.is_system:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "SYSTEM_TRANSACTION", "message": "Cannot edit a system-generated transaction."},
        )

    # Guard: reconciled transactions are immutable.
    # Once reconciled with a bank statement, editing would invalidate the reconciliation.
    if txn.reconciled:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "RECONCILED", "message": "Cannot edit a reconciled transaction."},
        )

    # Optimistic locking: reject if client's version doesn't match DB version.
    if data.version != txn.version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "VERSION_CONFLICT",
                "message": f"Version conflict: expected {txn.version}, got {data.version}. "
                           "Another edit may have occurred.",
            },
        )

    changes = {}
    if data.transaction_date is not None:
        changes["transaction_date"] = {"old": txn.transaction_date.isoformat(), "new": data.transaction_date.isoformat()}
        txn.transaction_date = data.transaction_date
    if data.amount is not None:
        # BUG-1 FIX: Re-validate splits when amount changes.
        # Without this, changing the parent amount would silently break the
        # SUM(splits) == amount invariant.
        if txn.splits:
            _validate_splits(data.amount, txn.splits)
        changes["amount"] = {"old": str(txn.amount), "new": str(data.amount)}
        txn.amount = data.amount
    if data.payee is not None:
        changes["payee"] = {"old": txn.payee, "new": data.payee}
        txn.payee = data.payee
    if data.memo is not None:
        changes["memo"] = {"old": txn.memo, "new": data.memo}
        txn.memo = data.memo
    if data.category_id is not None:
        changes["category_id"] = {"old": txn.category_id, "new": data.category_id}
        txn.category_id = data.category_id
    if data.cleared is not None:
        changes["cleared"] = {"old": txn.cleared, "new": data.cleared}
        txn.cleared = data.cleared

    # BUG-5 FIX: Only increment version when actual changes occurred.
    # Without this, no-op updates inflate the version counter.
    if changes:
        txn.version += 1
        await create_audit_log(db, current_user.id, "UPDATE", "Transaction", txn.id, changes=changes)
    await db.flush()
    return txn


@router.delete("/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_transaction(
    transaction_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Soft-delete a transaction. Reconciled and system transactions cannot be deleted."""
    result = await db.execute(
        select(Transaction)
        # Row-level lock prevents concurrent delete + update race condition.
        .with_for_update()
        .where(
            Transaction.id == transaction_id,
            Transaction.user_id == current_user.id,
            Transaction.is_deleted == False,  # noqa: E712
        )
    )
    txn = result.scalar_one_or_none()
    if not txn:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Transaction not found."})

    # System transactions (e.g., opening balance) cannot be deleted.
    if txn.is_system:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "SYSTEM_TRANSACTION", "message": "Cannot delete a system-generated transaction."},
        )

    # Reconciled transactions cannot be deleted — this would invalidate reconciliation.
    if txn.reconciled:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "RECONCILED", "message": "Cannot delete a reconciled transaction."},
        )

    # Soft delete: mark as deleted but preserve the record.
    # The transaction is excluded from balance computation and listings.
    txn.is_deleted = True
    txn.deleted_at = datetime.now(timezone.utc)

    await create_audit_log(db, current_user.id, "DELETE", "Transaction", txn.id)
    await db.flush()
