"""
Tags router: CRUD for user-defined tags.
Tags can be attached to transactions via the transaction_tags M2M table.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.security import create_audit_log
from app.db.session import get_db
from app.models.models import Tag, User
from app.schemas.schemas import TagCreate, TagResponse

router = APIRouter()


@router.get("/", response_model=list[TagResponse])
async def list_tags(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Tag).where(
            Tag.user_id == current_user.id,
            Tag.is_deleted == False,  # noqa: E712
        )
    )
    return result.scalars().all()


@router.post("/", response_model=TagResponse, status_code=status.HTTP_201_CREATED)
async def create_tag(
    data: TagCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    tag = Tag(user_id=current_user.id, name=data.name, color=data.color)
    db.add(tag)
    await db.flush()
    await create_audit_log(db, current_user.id, "CREATE", "Tag", tag.id)
    return tag


@router.patch("/{tag_id}", response_model=TagResponse)
async def update_tag(
    tag_id: int,
    data: TagCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Tag).where(
            Tag.id == tag_id,
            Tag.user_id == current_user.id,
            Tag.is_deleted == False,  # noqa: E712
        )
    )
    tag = result.scalar_one_or_none()
    if not tag:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Tag not found."})

    changes = {}
    if data.name != tag.name:
        changes["name"] = {"old": tag.name, "new": data.name}
        tag.name = data.name
    if data.color != tag.color:
        changes["color"] = {"old": tag.color, "new": data.color}
        tag.color = data.color

    if changes:
        await create_audit_log(db, current_user.id, "UPDATE", "Tag", tag.id, changes=changes)
    await db.flush()
    return tag


@router.delete("/{tag_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_tag(
    tag_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Tag).where(
            Tag.id == tag_id,
            Tag.user_id == current_user.id,
            Tag.is_deleted == False,  # noqa: E712
        )
    )
    tag = result.scalar_one_or_none()
    if not tag:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Tag not found."})

    tag.is_deleted = True
    tag.deleted_at = datetime.now(timezone.utc)
    await create_audit_log(db, current_user.id, "DELETE", "Tag", tag.id)
    await db.flush()
