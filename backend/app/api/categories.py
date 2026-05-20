"""
Categories router: CRUD with hierarchical (parent/child) support.
"""
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.security import create_audit_log
from app.db.session import get_db
from app.models.models import Category, User
from app.schemas.schemas import CategoryCreate, CategoryResponse

router = APIRouter()


class CategoryUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    parent_id: Optional[int] = None


@router.get("/", response_model=list[CategoryResponse])
async def list_categories(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Category).where(
            Category.user_id == current_user.id,
            Category.is_deleted == False,  # noqa: E712
        )
    )
    return result.scalars().all()


@router.post("/", response_model=CategoryResponse, status_code=status.HTTP_201_CREATED)
async def create_category(
    data: CategoryCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # Verify parent exists if specified
    if data.parent_id is not None:
        parent = await db.execute(
            select(Category).where(
                Category.id == data.parent_id,
                Category.user_id == current_user.id,
                Category.is_deleted == False,  # noqa: E712
            )
        )
        if not parent.scalar_one_or_none():
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Parent category not found."})

    cat = Category(user_id=current_user.id, name=data.name, parent_id=data.parent_id)
    db.add(cat)
    await db.flush()
    await create_audit_log(db, current_user.id, "CREATE", "Category", cat.id)
    return cat


@router.patch("/{category_id}", response_model=CategoryResponse)
async def update_category(
    category_id: int,
    data: CategoryUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Category).where(
            Category.id == category_id,
            Category.user_id == current_user.id,
            Category.is_deleted == False,  # noqa: E712
        )
    )
    cat = result.scalar_one_or_none()
    if not cat:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Category not found."})

    changes = {}
    if data.name is not None:
        changes["name"] = {"old": cat.name, "new": data.name}
        cat.name = data.name
    if data.parent_id is not None:
        # Prevent direct circular reference (category cannot be its own parent).
        # WARNING: This does NOT prevent deep cycles (A→B→A). Deep cycle
        # detection would require a recursive query, which is not implemented.
        if data.parent_id == category_id:
            raise HTTPException(status_code=422, detail={"code": "CIRCULAR_REF", "message": "Category cannot be its own parent."})
        changes["parent_id"] = {"old": cat.parent_id, "new": data.parent_id}
        cat.parent_id = data.parent_id

    if changes:
        await create_audit_log(db, current_user.id, "UPDATE", "Category", cat.id, changes=changes)
    await db.flush()
    return cat


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_category(
    category_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Category).where(
            Category.id == category_id,
            Category.user_id == current_user.id,
            Category.is_deleted == False,  # noqa: E712
        )
    )
    cat = result.scalar_one_or_none()
    if not cat:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Category not found."})

    cat.is_deleted = True
    cat.deleted_at = datetime.now(timezone.utc)
    await create_audit_log(db, current_user.id, "DELETE", "Category", cat.id)
    await db.flush()
