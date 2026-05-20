"""
Budgets router: CRUD + spending progress computation.
Budget amount must be > 0 (enforced in schema).
"""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select, func as sql_func
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.security import create_audit_log
from app.db.session import get_db
from app.models.models import Budget, Transaction, User
from app.schemas.schemas import BudgetCreate, BudgetResponse

router = APIRouter()


class BudgetUpdate(BaseModel):
    amount: Optional[Decimal] = Field(None, gt=Decimal("0"))
    period: Optional[str] = None
    end_date: Optional[datetime] = None


async def _compute_spending(
    db: AsyncSession, user_id: int, category_id: int, start: datetime, end: datetime | None
) -> Decimal:
    """
    Compute total spending for a category in a date range.

    DESIGN: Only negative-amount transactions are considered expenses.
    The ABS() converts them to positive for display (e.g., spent = 150.00, not -150.00).
    COALESCE returns 0.00 if no matching transactions exist.

    If end_date is None, spending is unbounded into the future.
    This is by design — budgets without end_date are "until further notice".
    """
    query = select(
        sql_func.coalesce(sql_func.sum(sql_func.abs(Transaction.amount)), Decimal("0.00"))
    ).where(
        Transaction.user_id == user_id,
        Transaction.category_id == category_id,
        Transaction.is_deleted == False,  # noqa: E712
        Transaction.amount < 0,  # Only expenses (negative amounts)
        Transaction.transaction_date >= start,
    )
    if end:
        query = query.where(Transaction.transaction_date <= end)

    result = await db.execute(query)
    return result.scalar_one()


@router.get("/", response_model=list[BudgetResponse])
async def list_budgets(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Budget).where(
            Budget.user_id == current_user.id,
            Budget.is_deleted == False,  # noqa: E712
        )
    )
    budgets = result.scalars().all()

    response = []
    for b in budgets:
        spent = await _compute_spending(db, current_user.id, b.category_id, b.start_date, b.end_date)
        remaining = b.amount - spent
        response.append(
            BudgetResponse(
                id=b.id,
                category_id=b.category_id,
                amount=b.amount,
                period=b.period,
                start_date=b.start_date,
                spent=spent,
                remaining=remaining,
            )
        )
    return response


@router.post("/", response_model=BudgetResponse, status_code=status.HTTP_201_CREATED)
async def create_budget(
    data: BudgetCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    budget = Budget(
        user_id=current_user.id,
        category_id=data.category_id,
        amount=data.amount,
        period=data.period,
        start_date=data.start_date,
    )
    db.add(budget)
    await db.flush()
    await create_audit_log(db, current_user.id, "CREATE", "Budget", budget.id)

    return BudgetResponse(
        id=budget.id,
        category_id=budget.category_id,
        amount=budget.amount,
        period=budget.period,
        start_date=budget.start_date,
        spent=Decimal("0.00"),
        remaining=budget.amount,
    )


@router.patch("/{budget_id}", response_model=BudgetResponse)
async def update_budget(
    budget_id: int,
    data: BudgetUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Budget).where(
            Budget.id == budget_id,
            Budget.user_id == current_user.id,
            Budget.is_deleted == False,  # noqa: E712
        )
    )
    budget = result.scalar_one_or_none()
    if not budget:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Budget not found."})

    changes = {}
    if data.amount is not None:
        changes["amount"] = {"old": str(budget.amount), "new": str(data.amount)}
        budget.amount = data.amount
    if data.period is not None:
        changes["period"] = {"old": budget.period, "new": data.period}
        budget.period = data.period
    if data.end_date is not None:
        changes["end_date"] = {"old": str(budget.end_date), "new": str(data.end_date)}
        budget.end_date = data.end_date

    if changes:
        await create_audit_log(db, current_user.id, "UPDATE", "Budget", budget.id, changes=changes)
    await db.flush()

    spent = await _compute_spending(db, current_user.id, budget.category_id, budget.start_date, budget.end_date)
    return BudgetResponse(
        id=budget.id,
        category_id=budget.category_id,
        amount=budget.amount,
        period=budget.period,
        start_date=budget.start_date,
        spent=spent,
        remaining=budget.amount - spent,
    )


@router.delete("/{budget_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_budget(
    budget_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Budget).where(
            Budget.id == budget_id,
            Budget.user_id == current_user.id,
            Budget.is_deleted == False,  # noqa: E712
        )
    )
    budget = result.scalar_one_or_none()
    if not budget:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Budget not found."})

    budget.is_deleted = True
    budget.deleted_at = datetime.now(timezone.utc)
    await create_audit_log(db, current_user.id, "DELETE", "Budget", budget.id)
    await db.flush()
