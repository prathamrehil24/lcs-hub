# Session 23 Changes — Security Hardening & Classifier Prompt

**Date**: 17 May 2026  
**Status**: ✅ COMPLETE  

---

## Overview

Seven security vulnerabilities fixed across the backend API; classifier prompt restructured into compact system + user split to reduce token cost and improve consistency.

---

## Security Fixes

### 1. Unauthenticated Endpoints
- `GET /api/jobs` and `GET /api/jobs/{id}` were accessible without a token
- Fix: added `current_user: User = Depends(get_current_user)` to all job endpoints

### 2. Path Traversal on Download
- `GET /api/jobs/{id}/download` did not validate that the file path stayed inside `outputs/`
- Fix: `Path(file_path).resolve().is_relative_to(settings.outputs_dir)` check; 403 if outside

### 3. Self-Demotion / Role Escalation
- Admin could `PATCH /api/auth/users/{own_id}` with `role: "super_admin"`
- Fix: `if body.role is not None and current_user.id == user.id: raise 400`

### 4. Super Admin Demotion
- `PATCH /api/auth/users/{id}` with `role: "admin"` on a super_admin succeeded
- Fix: `if user.role == UserRole.SUPER_ADMIN and body.role != "super_admin": raise 400`

### 5. SQL Injection via username
- User creation used f-string interpolation in a raw SQL check
- Fix: replaced with SQLAlchemy `select(User).where(User.username == body.username)`

### 6. Missing `updated_at` Timestamps
- User and Job rows had no `updated_at` — no audit trail for changes
- Fix: `updated_at` column added to both models with `onupdate=func.now()`

### 7. Admin Accessing Other Admin's Users
- Non-super_admin could call `GET /api/auth/users` and see all users
- Fix: `list_users` filters `WHERE created_by_id = current_user.id` for non-super_admin

---

## Classifier Prompt Improvements

### `backend/app/pipeline/classifier.py`
- Split single large prompt into `system` (rules, schema reference) and `user` (node batch JSON)
- Compact few-shot examples: 3 representative examples instead of 10 verbose ones
- Token reduction: ~40% fewer input tokens per batch
- Improved JSON reliability: explicit instruction to return only the JSON array, no prose
