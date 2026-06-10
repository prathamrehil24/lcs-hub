# Session 25 Changes — 3-Tier Role Hierarchy (super_admin / admin / user)

**Date**: 18 May 2026  
**Status**: ✅ COMPLETE  

---

## Overview

Replaced the 2-tier (admin/user) system with a 3-tier role hierarchy:

| Role | Capabilities |
|------|-------------|
| `super_admin` | Manages all admins; sees all cost/token data globally; sets spend limits on admin accounts |
| `admin` | Manages only users they created (`created_by_id == admin.id`); sees cost/token data for their users; cannot set spend limits |
| `user` | Basic access; no management; cost/token data hidden |

---

## Backend Changes

### `backend/app/db/models.py`
- Added `SUPER_ADMIN = "super_admin"` to `UserRole` enum
- **Critical note**: SQLAlchemy stores enum **names** uppercase (`'ADMIN'`, `'SUPER_ADMIN'`), not values (`'admin'`). Raw SQL migrations must use the uppercase form.

### `backend/app/auth/dependencies.py`
- `_ELEVATED_ROLES = {UserRole.ADMIN, UserRole.SUPER_ADMIN}`
- `require_admin`: checks membership in elevated roles
- `require_super_admin`: checks `role == SUPER_ADMIN` specifically

### `backend/app/auth/router.py`
- `_can_manage(admin, target)`: super_admin → always True; admin → `target.created_by_id == admin.id`
- `list_users`: scoped to `WHERE created_by_id = admin.id` for non-super_admin
- `create_user`: admin can only create `USER` role (403 if attempts to create admin)
- `update_user`: admin cannot change roles; super_admin demotion blocked (400)

### `backend/app/services/job_manager.py`
- `user_ids: Optional[List[int]] = None` parameter added to 6 query methods
- Pattern: `if user_ids is not None: q = q.where(Job.user_id.in_(user_ids))`
- `get_user_breakdown` accepts `user_ids` for admin-scoped filtering

### `backend/app/api/endpoints/conversion.py`
- `_is_elevated(user)` helper: returns True for admin + super_admin
- `_get_managed_user_ids(db, user)`: None (super_admin), managed list (admin), [user.id] (user)
- `list_jobs`: 3-branch scoping per role

### `backend/app/api/endpoints/activity.py`
- `_get_scope(db, user)` returns `(user_id, user_ids)` tuple per role
- `get_user_breakdown`: super_admin → all users; admin → managed users only

### `backend/app/main.py`
- Seed: first user created as `SUPER_ADMIN`
- Migration on startup: `UPDATE users SET role = 'SUPER_ADMIN' WHERE role = 'ADMIN' AND created_by_id IS NULL`
- Legacy jobs assigned to first `SUPER_ADMIN`

---

## Frontend Changes

### `frontend/src/types/api.ts`
- `role: 'super_admin' | 'admin' | 'user'` in `AuthUser`, `UserCreateRequest`, `UserUpdateRequest`

### `frontend/src/contexts/AuthContext.tsx`
- Added `isSuperAdmin: boolean` to context interface
- `isAdmin = role === 'admin' || role === 'super_admin'`
- Added `/api/auth/me` refresh on mount — picks up DB role changes without re-login
- `spend_limit_usd: null` added to `login()` `AuthUser` construction

### `frontend/src/pages/UserManagement.tsx`
- Navigation state machine: `detailView` ('admin-detail' | 'user-dashboard' | null) + `selectedAdmin` + `selectedUser`
- `managedCountMap`: `useMemo` → `{ [adminId]: count }` computed from `created_by_id` on loaded users (no extra API call)
- `openRow(u)`: super_admin + admin role → `AdminDetailPage`; else → `UserDashboard`
- Main table: "Users" count column and "Spend limit" column only visible to `isSuperAdmin`
- `AdminDetailPage` component: admin header stats + sub-table of managed users
- `CreateUserModal`: role toggle and spend limit field only rendered for `isSuperAdmin`
- `EditUserModal`: spend limit field only rendered for `isSuperAdmin`

### `frontend/src/pages/JobsList.tsx`
- Token/cost columns (`Tokens (in / out)`, `Cost`) gated on `isAdmin`

### `frontend/src/components/JobDrawer.tsx`
- `isAdmin: boolean` prop added
- Input tokens, output tokens, total cost stats gated on `isAdmin`

### `frontend/src/pages/Activity.tsx`
- Users tab: Tokens column and Spend column gated on `isSuperAdmin`

---

## Key Bug Fixed During Session

**DB migration case mismatch**: Initial migration used `WHERE role = 'admin'` (lowercase value) but SQLAlchemy stores enum names as `'ADMIN'` (uppercase). Fixed by using uppercase in the migration SQL and patching the live DB directly.

**Stale localStorage role**: After the DB migration, the cached JWT had `role: 'admin'`, making `isSuperAdmin` return false. Fixed by the `/api/auth/me` refresh on `AuthContext` mount.
