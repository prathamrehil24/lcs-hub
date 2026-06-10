"""
Auth API Endpoints

POST /api/auth/login                           — exchange credentials for JWT
GET  /api/auth/me                              — current user profile
GET  /api/auth/users                           — admin/super_admin: list users (scoped)
POST /api/auth/users                           — admin/super_admin: create user
PATCH /api/auth/users/{id}                     — admin/super_admin: update user
DELETE /api/auth/users/{id}                    — admin/super_admin: deactivate user
GET  /api/auth/users/{id}/stats                — admin/super_admin: per-user activity + spend stats
GET  /api/auth/users/{id}/modules              — admin/super_admin: get module access list
PUT  /api/auth/users/{id}/modules              — admin/super_admin: replace module access
POST /api/auth/users/{id}/modules/{module}     — admin/super_admin: grant module
DELETE /api/auth/users/{id}/modules/{module}   — admin/super_admin: revoke module

Role hierarchy:
  super_admin → sees all users and all data globally; unrestricted module access
  admin       → manages only users they created; scoped to modules they have access to
  user        → basic access; scoped to modules they have access to
"""

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user, require_admin, require_super_admin
from app.auth.utils import create_access_token, hash_password, verify_password
from app.db.models import User, UserRole, UserModuleAccess, ModuleType, Job, JobStatus
from app.db.session import get_db

router = APIRouter(prefix="/auth", tags=["Auth"])


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: int
    username: str
    role: str


class UserResponse(BaseModel):
    id: int
    username: str
    email: Optional[str]
    role: str
    is_active: bool
    created_at: str
    created_by_id: Optional[int]
    spend_limit_usd: Optional[float]
    module_access: List[str] = []


class UserCreateRequest(BaseModel):
    username: str
    password: str
    email: Optional[str] = None
    role: str = "user"
    spend_limit_usd: Optional[float] = None
    module_access: List[str] = []


class UserUpdateRequest(BaseModel):
    password: Optional[str] = None
    email: Optional[str] = None
    role: Optional[str] = None
    is_active: Optional[bool] = None
    spend_limit_usd: Optional[float] = None


class UserStatsResponse(BaseModel):
    user_id: int
    username: str
    role: str
    is_active: bool
    spend_limit_usd: Optional[float]
    total_jobs: int
    completed_jobs: int
    failed_jobs: int
    running_jobs: int
    queued_jobs: int
    total_tokens: int
    total_spend_usd: float
    jobs_today: int
    last_active_at: Optional[str]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _user_to_response(u: User) -> UserResponse:
    return UserResponse(
        id=u.id,
        username=u.username,
        email=u.email,
        role=u.role.value,
        is_active=u.is_active,
        created_at=u.created_at.isoformat(),
        created_by_id=u.created_by_id,
        spend_limit_usd=u.spend_limit_usd,
        module_access=[ma.module.value for ma in (u.module_access or [])],
    )


def _can_manage(admin: User, target: User) -> bool:
    """Check if admin can manage target user."""
    if admin.role == UserRole.SUPER_ADMIN:
        return True
    # Regular admin can only manage users they created
    return target.created_by_id == admin.id


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/login", response_model=TokenResponse)
async def login(
    form: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).where(User.username == form.username))
    user = result.scalar_one_or_none()

    if not user or not verify_password(form.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is disabled")

    token = create_access_token(user.id, user.role.value)
    return TokenResponse(
        access_token=token,
        user_id=user.id,
        username=user.username,
        role=user.role.value,
    )


@router.get("/me", response_model=UserResponse)
async def me(current_user: User = Depends(get_current_user)):
    return _user_to_response(current_user)


@router.get("/users", response_model=List[UserResponse])
async def list_users(
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """List users. Super admin sees all; admin sees only users they created."""
    q = select(User).order_by(User.created_at)
    if admin.role != UserRole.SUPER_ADMIN:
        q = q.where(User.created_by_id == admin.id)
    result = await db.execute(q)
    return [_user_to_response(u) for u in result.scalars().all()]


@router.get("/users/{user_id}/stats", response_model=UserStatsResponse)
async def get_user_stats(
    user_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Full activity + spend stats for one user."""
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if not _can_manage(admin, user):
        raise HTTPException(status_code=403, detail="Access denied")

    today = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)

    def _q(extra=None):
        q = select(func.count()).where(Job.user_id == user_id, Job.deleted_at.is_(None))
        return q.where(extra) if extra is not None else q

    total_jobs     = await db.scalar(_q()) or 0
    completed_jobs = await db.scalar(_q(Job.status == JobStatus.COMPLETED)) or 0
    failed_jobs    = await db.scalar(_q(Job.status == JobStatus.FAILED)) or 0
    running_jobs   = await db.scalar(_q(Job.status == JobStatus.PROCESSING)) or 0
    queued_jobs    = await db.scalar(_q(Job.status == JobStatus.QUEUED)) or 0
    jobs_today     = await db.scalar(_q(Job.created_at >= today)) or 0

    total_tokens = await db.scalar(
        select(func.sum(Job.total_tokens)).where(Job.user_id == user_id)
    ) or 0
    total_spend = await db.scalar(
        select(func.sum(Job.cost_usd)).where(Job.user_id == user_id)
    ) or 0.0

    last_job = await db.scalar(
        select(func.max(Job.updated_at)).where(Job.user_id == user_id)
    )

    return UserStatsResponse(
        user_id=user.id,
        username=user.username,
        role=user.role.value,
        is_active=user.is_active,
        spend_limit_usd=user.spend_limit_usd,
        total_jobs=total_jobs,
        completed_jobs=completed_jobs,
        failed_jobs=failed_jobs,
        running_jobs=running_jobs,
        queued_jobs=queued_jobs,
        total_tokens=total_tokens,
        total_spend_usd=round(total_spend, 6),
        jobs_today=jobs_today,
        last_active_at=last_job.isoformat() if last_job else None,
    )


@router.post("/users", response_model=UserResponse, status_code=201)
async def create_user(
    body: UserCreateRequest,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    existing = await db.execute(select(User).where(User.username == body.username))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Username already exists")

    try:
        role = UserRole(body.role)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid role: {body.role}")

    # Admins (non-super) can only create regular users, not other admins
    if admin.role != UserRole.SUPER_ADMIN and role != UserRole.USER:
        raise HTTPException(status_code=403, detail="Admins can only create regular users")

    # Only super_admin can create other super_admins
    if role == UserRole.SUPER_ADMIN and admin.role != UserRole.SUPER_ADMIN:
        raise HTTPException(status_code=403, detail="Only super admins can create super admin accounts")

    user = User(
        username=body.username,
        email=body.email,
        hashed_password=hash_password(body.password),
        role=role,
        is_active=True,
        spend_limit_usd=body.spend_limit_usd,
        created_at=datetime.utcnow(),
        created_by_id=admin.id,
    )
    db.add(user)
    await db.flush()  # get user.id before adding module access rows

    # Assign module access if provided
    for mod_str in body.module_access:
        try:
            mod = ModuleType(mod_str)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid module: {mod_str}")
        db.add(UserModuleAccess(user_id=user.id, module=mod, granted_by_id=admin.id))

    await db.commit()
    await db.refresh(user)
    return _user_to_response(user)


@router.patch("/users/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: int,
    body: UserUpdateRequest,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if not _can_manage(admin, user):
        raise HTTPException(status_code=403, detail="Access denied")

    if user.id == admin.id and body.is_active is False:
        raise HTTPException(status_code=400, detail="Cannot deactivate your own account")

    # Protect super_admin role: no one can demote a super_admin except themselves,
    # and they cannot demote themselves either
    if user.role == UserRole.SUPER_ADMIN and body.role is not None and body.role != UserRole.SUPER_ADMIN.value:
        raise HTTPException(status_code=400, detail="Cannot demote a super admin account")

    # Admin cannot promote users to admin or super_admin
    if admin.role == UserRole.ADMIN and body.role is not None and body.role != UserRole.USER.value:
        raise HTTPException(status_code=403, detail="Admins cannot change user roles")

    if body.password is not None:
        user.hashed_password = hash_password(body.password)
    if body.email is not None:
        user.email = body.email
    if body.role is not None and admin.role == UserRole.SUPER_ADMIN:
        try:
            user.role = UserRole(body.role)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid role: {body.role}")
    if body.is_active is not None:
        user.is_active = body.is_active
    if body.spend_limit_usd is not None:
        user.spend_limit_usd = body.spend_limit_usd if body.spend_limit_usd > 0 else None

    await db.commit()
    await db.refresh(user)
    return _user_to_response(user)


@router.delete("/users/{user_id}", status_code=204)
async def delete_user(
    user_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="Cannot delete your own account")

    if not _can_manage(admin, user):
        raise HTTPException(status_code=403, detail="Access denied")

    user.is_active = False
    await db.commit()


# ---------------------------------------------------------------------------
# Module access endpoints
# ---------------------------------------------------------------------------

class ModuleAccessSetRequest(BaseModel):
    modules: List[str]


@router.get("/users/{user_id}/modules", response_model=List[str])
async def get_user_modules(
    user_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Return the list of modules a user has access to."""
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if not _can_manage(admin, user):
        raise HTTPException(status_code=403, detail="Access denied")

    # super_admin users have implicit full access
    if user.role == UserRole.SUPER_ADMIN:
        return [m.value for m in ModuleType]

    result = await db.execute(
        select(UserModuleAccess.module).where(UserModuleAccess.user_id == user_id)
    )
    return [m.value for m in result.scalars().all()]


@router.put("/users/{user_id}/modules", response_model=List[str])
async def set_user_modules(
    user_id: int,
    body: ModuleAccessSetRequest,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Replace the full module access list for a user."""
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if not _can_manage(admin, user):
        raise HTTPException(status_code=403, detail="Access denied")

    # Validate and parse modules
    modules: List[ModuleType] = []
    for m in body.modules:
        try:
            modules.append(ModuleType(m))
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid module: {m}")

    # Delete existing rows and re-insert
    existing = await db.execute(
        select(UserModuleAccess).where(UserModuleAccess.user_id == user_id)
    )
    for row in existing.scalars().all():
        await db.delete(row)
    for mod in modules:
        db.add(UserModuleAccess(user_id=user_id, module=mod, granted_by_id=admin.id))
    await db.commit()
    return [m.value for m in modules]


@router.post("/users/{user_id}/modules/{module}", status_code=201)
async def grant_module(
    user_id: int,
    module: str,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Grant a single module to a user."""
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if not _can_manage(admin, user):
        raise HTTPException(status_code=403, detail="Access denied")

    try:
        mod = ModuleType(module)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid module: {module}")

    existing = await db.execute(
        select(UserModuleAccess).where(
            UserModuleAccess.user_id == user_id,
            UserModuleAccess.module == mod,
        )
    )
    if not existing.scalar_one_or_none():
        db.add(UserModuleAccess(user_id=user_id, module=mod, granted_by_id=admin.id))
        await db.commit()
    return {"module": mod.value, "granted": True}


@router.delete("/users/{user_id}/modules/{module}", status_code=204)
async def revoke_module(
    user_id: int,
    module: str,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Revoke a single module from a user."""
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if not _can_manage(admin, user):
        raise HTTPException(status_code=403, detail="Access denied")

    try:
        mod = ModuleType(module)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid module: {module}")

    result = await db.execute(
        select(UserModuleAccess).where(
            UserModuleAccess.user_id == user_id,
            UserModuleAccess.module == mod,
        )
    )
    row = result.scalar_one_or_none()
    if row:
        await db.delete(row)
        await db.commit()


@router.get("/modules", response_model=List[str])
async def list_modules(current_user: User = Depends(get_current_user)):
    """Return all available LCS Hub module keys."""
    return [m.value for m in ModuleType]
