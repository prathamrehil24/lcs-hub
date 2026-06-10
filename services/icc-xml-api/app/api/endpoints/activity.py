"""
Activity & Stats API

Powers the Activity dashboard:
  GET /api/activity/stats          — header cards (jobs today, success rate, spend, …)
  GET /api/activity/events         — event stream (last N events, optional job filter)
  GET /api/activity/user-breakdown — admin/super_admin: per-user job/spend/token totals
  GET /api/activity/trends         — daily job counts + cost for last N days

Scoping rules:
  super_admin → sees all data globally
  admin       → sees only data for users they manage (created_by_id == admin.id)
  user        → sees only their own data
"""

from typing import List, Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user, require_admin
from app.db.models import User, UserRole
from app.db.session import get_db
from app.services.job_manager import job_manager

router = APIRouter()


async def _get_scope(db: AsyncSession, user: User):
    """
    Returns (user_id, user_ids) kwargs for job_manager scoped methods.
    - super_admin: (None, None) → no filter, all data
    - admin: (None, [list of managed user IDs]) → filter to their users
    - user: (user.id, None) → filter to their own jobs
    """
    if user.role == UserRole.SUPER_ADMIN:
        return None, None
    if user.role == UserRole.ADMIN:
        result = await db.execute(select(User.id).where(User.created_by_id == user.id))
        ids = list(result.scalars().all())
        return None, ids
    return user.id, None


@router.get("/activity/stats")
async def get_activity_stats(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Dashboard header cards. Super admin sees all; admin sees their users; user sees own."""
    uid, uids = await _get_scope(db, current_user)
    return await job_manager.get_daily_stats(db, user_id=uid, user_ids=uids)


@router.get("/activity/events")
async def get_activity_events(
    limit: int = Query(default=50, ge=1, le=500),
    job_id: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Event stream for Activity page. Scoped per role."""
    uid, uids = await _get_scope(db, current_user)
    events = await job_manager.get_recent_events(db, limit=limit, job_id=job_id, user_id=uid, user_ids=uids)
    return [
        {
            "id": e.id,
            "job_id": e.job_id,
            "event_type": e.event_type,
            "message": e.message,
            "extra": e.extra,
            "created_at": e.created_at.isoformat(),
        }
        for e in events
    ]


@router.get("/activity/user-breakdown")
async def get_user_breakdown(
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Per-user job/spend/token summary. Admin sees their users; super admin sees all."""
    if admin.role == UserRole.SUPER_ADMIN:
        return await job_manager.get_user_breakdown(db)
    result = await db.execute(select(User.id).where(User.created_by_id == admin.id))
    managed_ids = list(result.scalars().all())
    return await job_manager.get_user_breakdown(db, user_ids=managed_ids)


@router.get("/activity/trends")
async def get_daily_trends(
    days: int = Query(default=30, ge=7, le=90),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Daily job counts + cost for last N days. Scoped per role."""
    uid, uids = await _get_scope(db, current_user)
    return await job_manager.get_daily_trends(db, days=days, user_id=uid, user_ids=uids)


@router.get("/activity/deleted-jobs")
async def get_deleted_jobs(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Soft-deleted jobs. Scoped per role. Elevated roles see username of deleter."""
    from app.db.models import User as _User

    uid, uids = await _get_scope(db, current_user)
    is_elevated = current_user.role in (UserRole.ADMIN, UserRole.SUPER_ADMIN)
    jobs, total = await job_manager.get_deleted_jobs(db, limit=limit, offset=offset, user_id=uid, user_ids=uids)

    user_map: dict[int, str] = {}
    if is_elevated:
        owner_ids = {j.user_id for j in jobs if j.user_id is not None}
        if owner_ids:
            rows = await db.execute(select(_User).where(_User.id.in_(owner_ids)))
            for u in rows.scalars().all():
                user_map[u.id] = u.username

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [
            {
                "job_id": j.job_id,
                "input_filename": j.input_filename,
                "input_file_size": j.input_file_size,
                "status": j.status.value if hasattr(j.status, "value") else j.status,
                "cost_usd": j.cost_usd,
                "total_tokens": j.total_tokens,
                "input_tokens": j.input_tokens,
                "output_tokens": j.output_tokens,
                "model": j.model,
                "deleted_by": user_map.get(j.user_id) if is_elevated else None,
                "created_at": j.created_at.isoformat() if j.created_at else None,
                "completed_at": j.completed_at.isoformat() if j.completed_at else None,
                "deleted_at": j.deleted_at.isoformat() if j.deleted_at else None,
            }
            for j in jobs
        ],
    }
