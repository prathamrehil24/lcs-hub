# Session 26 Changes — Visibility & Layout Fixes

**Date**: 19 May 2026  
**Status**: ✅ COMPLETE  

---

## Overview

Complete audit and enforcement of 3-tier visibility rules across all UI surfaces. Spend/token data now fully hidden from admin and user roles. Card layout improved to fill space correctly regardless of how many cards are shown.

---

## Visibility Rules (Final State)

| Data | super_admin | admin | user |
|------|-------------|-------|------|
| Spend / cost values | ✅ visible + editable | ❌ hidden | ❌ hidden |
| Token counts | ✅ visible | ❌ hidden | ❌ hidden |
| Spend limit (set/edit) | ✅ on admin accounts only | ❌ | ❌ |
| Job cost/token columns | ✅ | ✅ | ❌ |

---

## Changes by File

### `frontend/src/pages/Activity.tsx`
- **Users tab Tokens column** (`<th>` + `<td>`): gated on `isSuperAdmin` (was missing, only Spend was gated)
- **Overview KPI "Spend (all time)"** card: gated on `isSuperAdmin`
- **CostChart** (30-day cost trend line in Jobs chart): gated on `isSuperAdmin`
- **KPI row layout**: `.stat-row` changed from `grid-template-columns: repeat(4, 1fr)` to `display: flex` so 3 cards fill evenly when spend card is hidden for non-super_admin

### `frontend/src/pages/UserManagement.tsx`
- `UserDashboard` component: added `isSuperAdmin` prop (was missing — spend limit card was always rendered)
- **"Total tokens" stat card**: gated on `isSuperAdmin && user.role === 'admin'`
- **"Total spend" stat card**: gated on `isSuperAdmin && user.role === 'admin'`
- **"Spend limit" card** (input + progress bar + Set/Remove buttons): gated on `isSuperAdmin && user.role === 'admin'`
- **Key rule**: spend limit is only set on admin accounts; users under admin share admin's limit — no per-user limit exists
- `EditUserModal`: added `isSuperAdmin` prop; spend limit field gated on `isSuperAdmin`; `spend_limit_usd` only included in PATCH when `isSuperAdmin`
- All 3 `EditUserModal` call sites updated to pass `isSuperAdmin`
- **Main list scoping**: super_admin main table filtered to `users.filter(u => u.created_by_id === me.id)` — users under other admins only visible inside that admin's `AdminDetailPage`

### `frontend/src/index.css`
- `.stat-row`: `display: grid; grid-template-columns: repeat(4, 1fr)` → `display: flex; flex-wrap: wrap`
- `.kpi`: added `flex: 1 1 200px` (no max-width — stretches to fill row regardless of card count)
- `.ud-stats`: `display: grid; repeat(auto-fill, minmax(180px, 1fr))` → `display: flex; flex-wrap: wrap`
- `.ud-stat-card`: added `flex: 1 1 180px` (no max-width — fills row evenly)
- Old `@media (max-width: 980px) { .stat-row { grid-template-columns: 1fr 1fr; } }` replaced with `@media (max-width: 600px) { .stat-row .kpi { max-width: 100%; } }`
