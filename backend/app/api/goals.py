"""
Goals router: CRUD for savings goals / buckets.

IMPORTANT: current_amount is MANUALLY updated by the user, NOT automatically
computed from transactions. There is no linkage between goals and transaction data.
Progress toward a goal is entirely user-reported.
"""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.security import create_audit_log
from app.db.session import get_db
from app.models.models import Goal, User
from app.schemas.schemas import GoalCreate, GoalResponse

router = APIRouter()


class GoalUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    target_amount: Optional[Decimal] = None
    current_amount: Optional[Decimal] = None
    target_date: Optional[str] = None


@router.get("/", response_model=list[GoalResponse])
async def list_goals(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Goal).where(
            Goal.user_id == current_user.id,
            Goal.is_deleted == False,  # noqa: E712
        )
    )
    return result.scalars().all()


@router.post("/", response_model=GoalResponse, status_code=status.HTTP_201_CREATED)
async def create_goal(
    data: GoalCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    goal = Goal(
        user_id=current_user.id,
        name=data.name,
        target_amount=data.target_amount,
        current_amount=Decimal("0.00"),
        target_date=data.target_date,
    )
    db.add(goal)
    await db.flush()
    await create_audit_log(db, current_user.id, "CREATE", "Goal", goal.id)
    return goal


@router.patch("/{goal_id}", response_model=GoalResponse)
async def update_goal(
    goal_id: int,
    data: GoalUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Goal).where(
            Goal.id == goal_id,
            Goal.user_id == current_user.id,
            Goal.is_deleted == False,  # noqa: E712
        )
    )
    goal = result.scalar_one_or_none()
    if not goal:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Goal not found."})

    changes = {}
    if data.name is not None:
        changes["name"] = {"old": goal.name, "new": data.name}
        goal.name = data.name
    if data.target_amount is not None:
        changes["target_amount"] = {"old": str(goal.target_amount), "new": str(data.target_amount)}
        goal.target_amount = data.target_amount
    if data.current_amount is not None:
        changes["current_amount"] = {"old": str(goal.current_amount), "new": str(data.current_amount)}
        goal.current_amount = data.current_amount

    if changes:
        await create_audit_log(db, current_user.id, "UPDATE", "Goal", goal.id, changes=changes)
    await db.flush()
    return goal


@router.delete("/{goal_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_goal(
    goal_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Goal).where(
            Goal.id == goal_id,
            Goal.user_id == current_user.id,
            Goal.is_deleted == False,  # noqa: E712
        )
    )
    goal = result.scalar_one_or_none()
    if not goal:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Goal not found."})

    goal.is_deleted = True
    goal.deleted_at = datetime.now(timezone.utc)
    await create_audit_log(db, current_user.id, "DELETE", "Goal", goal.id)
    await db.flush()
