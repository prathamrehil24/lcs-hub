# Session 21 Changes — JWT Auth & User Management

**Date**: 16 May 2026  
**Status**: ✅ COMPLETE  

---

## Overview

Introduced full JWT-based authentication, role-based access control (admin/user), per-user job scoping, and a UserManagement admin page with per-user dashboards.

---

## Backend Changes

### `backend/app/db/models.py`
- Added `UserRole` enum: `ADMIN = "admin"`, `USER = "user"`
- Added `User` model: `id`, `username`, `hashed_password`, `email`, `role`, `is_active`, `created_at`, `updated_at`, `created_by_id` (self-referencing FK), `spend_limit_usd`
- Added `user_id` FK on `Job` model

### `backend/app/auth/`
- New package: `router.py`, `utils.py`, `dependencies.py`
- JWT token creation/validation with `python-jose`
- `require_admin` dependency for admin-only endpoints
- `get_current_user` dependency injected on all job endpoints
- User CRUD: create, list, update (password, email, role, is_active, spend_limit)

### `backend/app/api/endpoints/conversion.py`
- All endpoints require `current_user` via `get_current_user`
- `list_jobs` scoped: admins see all, users see only their own
- Job creation sets `user_id = current_user.id`

### `backend/app/main.py`
- Seed: default super admin created on first cold start
- Inline migration: `user_id` FK on `jobs`, `spend_limit_usd` on `users`
- Legacy jobs assigned to first admin user

---

## Frontend Changes

### `frontend/src/pages/Login.tsx` (new)
- Username/password form
- Stores JWT in `localStorage`

### `frontend/src/contexts/AuthContext.tsx` (new)
- `AuthProvider` with `token`, `user`, `isAdmin`, `login`, `logout`
- Cross-tab logout via `StorageEvent`

### `frontend/src/pages/UserManagement.tsx` (new)
- Admin-only page listing all users
- Create user modal (username, password, email, role, spend limit)
- Edit user modal (password, email, spend limit)
- Enable/disable toggle
- Per-user dashboard (`UserDashboard`) with stats (jobs, tokens, spend) and spend limit progress bar

### `frontend/src/pages/JobsList.tsx`
- Added "User" column visible to admins
- Custom dropdown filter by user

### `frontend/src/App.tsx`
- `AppInner` redirects to `<Login />` when no token
- `AppShell` renders `<UserManagement />` for admin-only `users` route
- Non-admins redirected away from `settings`/`users` routes

---

## New API Endpoints

| Method | Endpoint | Auth | Description |
|--------|----------|------|-------------|
| POST | `/api/auth/login` | Public | Issue JWT token |
| GET | `/api/auth/me` | User | Get current user profile |
| GET | `/api/auth/users` | Admin | List all users |
| POST | `/api/auth/users` | Admin | Create user |
| PATCH | `/api/auth/users/{id}` | Admin | Update user |
| GET | `/api/auth/users/{id}/stats` | Admin | Per-user stats |
