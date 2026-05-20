"""
Accounts router: CRUD + computed balance.

Balance is NEVER stored. It is always SUM(transactions.amount) for the account.
Opening balance is implemented as a system-generated transaction on account creation.
"""
from decimal import Decimal
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, func as sql_func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.security import create_audit_log
from app.db.session import get_db
from app.models.models import Account, Transaction, User
from app.schemas.schemas import AccountCreate, AccountResponse, AccountUpdate

router = APIRouter()


async def _compute_balance(db: AsyncSession, account_id: int) -> Decimal:
    """
    Compute account balance from transactions. This is the ONLY source of truth.

    DESIGN: Balance is never stored on the Account model. It is always
    SUM(transactions.amount) for non-deleted transactions in this account.
    This ensures balance can never drift out of sync with actual transactions.
    The tradeoff is a full-table scan per account on every balance read.

    Soft-deleted transactions (is_deleted=True) are excluded from the sum.
    COALESCE ensures an account with zero transactions returns 0.00 not NULL.
    """
    result = await db.execute(
        select(sql_func.coalesce(sql_func.sum(Transaction.amount), Decimal("0.00")))
        .where(
            Transaction.account_id == account_id,
            Transaction.is_deleted == False,  # noqa: E712
        )
    )
    return result.scalar_one()


@router.get("/", response_model=list[AccountResponse])
async def list_accounts(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all active accounts for the current user."""
    result = await db.execute(
        select(Account).where(
            Account.user_id == current_user.id,
            Account.is_deleted == False,  # noqa: E712
        )
    )
    accounts = result.scalars().all()

    # Compute balance for each account
    response = []
    for acct in accounts:
        balance = await _compute_balance(db, acct.id)
        response.append(
            AccountResponse(
                id=acct.id,
                name=acct.name,
                type=acct.type,
                currency=acct.currency,
                is_active=acct.is_active,
                balance=balance,
                created_at=acct.created_at,
            )
        )
    return response


@router.post("/", response_model=AccountResponse, status_code=status.HTTP_201_CREATED)
async def create_account(
    data: AccountCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Create a new account.
    If opening_balance != 0, a system transaction is created to represent it.
    """
    account = Account(
        user_id=current_user.id,
        name=data.name,
        type=data.type,
        currency=data.currency,
    )
    db.add(account)
    try:
        await db.flush()  # Get the account.id
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "DUPLICATE_ACCOUNT", "message": f"An account named '{data.name}' already exists."},
        )

    # Create opening balance transaction if non-zero.
    # This is a SYSTEM transaction (is_system=True, cleared=True).
    # It appears in the transaction list but CANNOT be edited or deleted.
    # This ensures the opening balance is permanently part of the audit trail.
    # If removed, the account's balance history would be incomplete.
    if data.opening_balance != Decimal("0.00"):
        opening_txn = Transaction(
            user_id=current_user.id,
            account_id=account.id,
            transaction_date=datetime.now(timezone.utc),
            amount=data.opening_balance,
            payee="Opening Balance",
            memo="System-generated opening balance",
            cleared=True,
            is_system=True,
        )
        db.add(opening_txn)
        await db.flush()

    await create_audit_log(
        db, current_user.id, "CREATE", "Account", account.id,
        changes={"name": data.name, "type": data.type, "currency": data.currency},
    )

    balance = await _compute_balance(db, account.id)
    return AccountResponse(
        id=account.id,
        name=account.name,
        type=account.type,
        currency=account.currency,
        is_active=account.is_active,
        balance=balance,
        created_at=account.created_at,
    )


@router.get("/{account_id}", response_model=AccountResponse)
async def get_account(
    account_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get a single account by ID."""
    result = await db.execute(
        select(Account).where(
            Account.id == account_id,
            Account.user_id == current_user.id,
            Account.is_deleted == False,  # noqa: E712
        )
    )
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Account not found."})

    balance = await _compute_balance(db, account.id)
    return AccountResponse(
        id=account.id,
        name=account.name,
        type=account.type,
        currency=account.currency,
        is_active=account.is_active,
        balance=balance,
        created_at=account.created_at,
    )


@router.patch("/{account_id}", response_model=AccountResponse)
async def update_account(
    account_id: int,
    data: AccountUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update account fields (name, type, is_active)."""
    result = await db.execute(
        select(Account).where(
            Account.id == account_id,
            Account.user_id == current_user.id,
            Account.is_deleted == False,  # noqa: E712
        )
    )
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Account not found."})

    changes = {}
    if data.name is not None:
        changes["name"] = {"old": account.name, "new": data.name}
        account.name = data.name
    if data.type is not None:
        changes["type"] = {"old": account.type, "new": data.type}
        account.type = data.type
    if data.is_active is not None:
        changes["is_active"] = {"old": account.is_active, "new": data.is_active}
        account.is_active = data.is_active

    if changes:
        await create_audit_log(db, current_user.id, "UPDATE", "Account", account.id, changes=changes)
    await db.flush()

    balance = await _compute_balance(db, account.id)
    return AccountResponse(
        id=account.id,
        name=account.name,
        type=account.type,
        currency=account.currency,
        is_active=account.is_active,
        balance=balance,
        created_at=account.created_at,
    )


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(
    account_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Soft-delete an account. Transactions are preserved for audit trail."""
    result = await db.execute(
        select(Account).where(
            Account.id == account_id,
            Account.user_id == current_user.id,
            Account.is_deleted == False,  # noqa: E712
        )
    )
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Account not found."})

    # Soft delete: mark as deleted and inactive but preserve all data.
    # Transactions under this account remain intact for historical balance queries.
    # Hard delete is prevented by the RESTRICT FK on Transaction.account_id.
    account.is_deleted = True
    account.deleted_at = datetime.now(timezone.utc)
    account.is_active = False

    await create_audit_log(db, current_user.id, "DELETE", "Account", account.id)
    await db.flush()
