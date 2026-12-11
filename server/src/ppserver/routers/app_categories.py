from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ppserver.database import get_db
from ppserver.dependencies import get_current_admin
from ppserver.app_classification import is_utility_app
from ppserver.activity_period import day_bounds
from ppserver.models import Admin, AppCategory, ActivityInterval, Device
from ppserver.schemas import (
    AppCategoryCreate, AppCategoryUpdate, AppCategoryResponse,
)

router = APIRouter(
    prefix="/app-categories",
    tags=["App Categories"]
)


@router.get("/discovered")
async def list_discovered_apps(
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
    date_from: date | None = None,
    date_to: date | None = None,
    timezone_name: str = "UTC",
):
    active_sum = func.sum(ActivityInterval.active_seconds)
    idle_sum = func.sum(ActivityInterval.idle_seconds)
    if date_from is not None or date_to is not None:
        if date_from is None or date_to is None or date_to < date_from:
            raise HTTPException(status_code=422, detail="Supply an ordered date range")
        start, _ = day_bounds(date_from, timezone_name)
        _, end = day_bounds(date_to, timezone_name)
        in_period = and_(ActivityInterval.started_at >= start, ActivityInterval.started_at < end)
        active_sum = active_sum.filter(in_period)
        idle_sum = idle_sum.filter(in_period)

    active_seconds = func.coalesce(active_sum, 0).label("active_seconds")

    result = await db.execute(
        select(
            ActivityInterval.app_name,
            active_seconds,
            func.coalesce(idle_sum, 0).label("idle_seconds"),
            AppCategory.category,
        )
        .join(Device, Device.device_id == ActivityInterval.device_id)
        .outerjoin(
            AppCategory,
            (AppCategory.org_id == Device.org_id)
            & (AppCategory.app_name == ActivityInterval.app_name),
        )
        .where(
            Device.org_id == admin.org_id,
            ActivityInterval.app_name.notin_(("__locked__", "__none__")),
        )
        .group_by(ActivityInterval.app_name, AppCategory.category)
        .order_by(active_seconds.desc(), ActivityInterval.app_name)
    )

    return [
        {**dict(row._mapping), "is_utility": is_utility_app(row.app_name)}
        for row in result.all()
    ]


@router.get("", response_model=list[AppCategoryResponse])
async def list_app_categories(
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(AppCategory).where(AppCategory.org_id == admin.org_id)
    )
    return result.scalars().all()


@router.post("", response_model=AppCategoryResponse, status_code=status.HTTP_201_CREATED)
async def create_app_category(
    data: AppCategoryCreate,
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    if is_utility_app(data.app_name):
        raise HTTPException(status_code=422, detail="Windows utilities are excluded from work categories")
    existing = await db.execute(
        select(AppCategory).where(
            AppCategory.org_id == admin.org_id,
            AppCategory.app_name == data.app_name
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Category for this app already exists")

    category = AppCategory(
        org_id=admin.org_id,
        app_name=data.app_name,
        category=data.category,
        updated_at=admin.last_seen or admin.created_at,
        updated_by=admin.admin_id
    )
    db.add(category)
    await db.commit()
    await db.refresh(category)
    return category


@router.patch("/{app_name}", response_model=AppCategoryResponse)
async def update_app_category(
    app_name: str,
    data: AppCategoryUpdate,
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    if is_utility_app(app_name):
        raise HTTPException(status_code=422, detail="Windows utilities are excluded from work categories")
    result = await db.execute(
        select(AppCategory).where(
            AppCategory.org_id == admin.org_id,
            AppCategory.app_name == app_name
        )
    )
    category = result.scalar_one_or_none()
    if not category:
        raise HTTPException(status_code=404, detail="Category not found")

    category.category = data.category
    category.updated_at = admin.last_seen or admin.created_at
    category.updated_by = admin.admin_id

    await db.commit()
    await db.refresh(category)
    return category


@router.delete("/{app_name}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_app_category(
    app_name: str,
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(AppCategory).where(
            AppCategory.org_id == admin.org_id,
            AppCategory.app_name == app_name
        )
    )
    category = result.scalar_one_or_none()
    if not category:
        raise HTTPException(status_code=404, detail="Category not found")

    await db.delete(category)
    await db.commit()


