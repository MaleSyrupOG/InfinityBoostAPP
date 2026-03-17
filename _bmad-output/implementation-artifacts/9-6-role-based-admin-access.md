# Story 9.6: Role-Based Admin Access

Status: done

## Story

As a system,
I want to support role-based admin access with configurable permission levels,
so that different admin roles have appropriate access without over-privileging junior admins.

## Acceptance Criteria

1. **Given** an admin is assigned a permission level **When** they access the dashboard **Then** they can only access features allowed by their permissions
2. **Given** a senior admin configures permission levels **When** they define a permission set **Then** granular permissions cover: order management, payment processing, user management, recruitment, tier management, audit log access, system configuration
3. **Given** a junior admin attempts a restricted feature **When** the access check fails **Then** "insufficient permissions" message is displayed **And** the attempt is audit-logged
4. **Given** a new admin account is created **When** no permissions are configured **Then** they have no admin access by default (must be explicitly granted)

## Tasks / Subtasks

- [x] Task 1: Add `admin_permissions` JSONB column to User model (AC: #1, #4)
  - [x] 1.1 Add `admin_permissions: Mapped[list | None] = mapped_column(JSONB, nullable=True)` to User model
  - [x] 1.2 Create migration `040_admin_permissions` adding the column
  - [x] 1.3 Backfill existing admin users with full permissions (`["*"]` wildcard) so nothing breaks

- [x] Task 2: Define permission constants and create auth dependency (AC: #1, #2, #3)
  - [x] 2.1 Create `backend/app/permissions.py` with permission constants: `MANAGE_ORDERS`, `MANAGE_PAYMENTS`, `MANAGE_USERS`, `MANAGE_RECRUITMENT`, `MANAGE_TIERS`, `VIEW_AUDIT_LOGS`, `MANAGE_SYSTEM`, `MANAGE_CATALOG`
  - [x] 2.2 Create `require_permission(permission: str)` FastAPI dependency that checks `user.admin_permissions` contains the permission or `"*"` wildcard
  - [x] 2.3 On failure: return 403 with "Insufficient permissions" + log to AuditLog

- [x] Task 3: Apply permissions to admin routes (AC: #1, #2)
  - [x] 3.1 Replace `get_admin_user` with `require_permission(MANAGE_ORDERS)` on order endpoints
  - [x] 3.2 Replace with `require_permission(MANAGE_PAYMENTS)` on payment endpoints
  - [x] 3.3 Replace with `require_permission(MANAGE_USERS)` on user management endpoints
  - [x] 3.4 Replace with `require_permission(MANAGE_RECRUITMENT)` on application endpoints
  - [x] 3.5 Replace with `require_permission(VIEW_AUDIT_LOGS)` on audit endpoints
  - [x] 3.6 Replace with `require_permission(MANAGE_SYSTEM)` on webhook/config endpoints
  - [x] 3.7 Replace with `require_permission(MANAGE_CATALOG)` on service/game/bundle endpoints
  - [x] 3.8 Replace with `require_permission(MANAGE_TIERS)` on tier endpoints

- [x] Task 4: Add permission management UI for senior admins (AC: #2)
  - [x] 4.1 In UsersTab.tsx, when viewing an admin user's detail panel, show permission checkboxes
  - [x] 4.2 Add `PATCH /admin/users/{id}/permissions` endpoint to update permissions
  - [x] 4.3 Only admins with `"*"` (superadmin) can modify other admins' permissions

- [x] Task 5: Frontend permission gating (AC: #1, #3)
  - [x] 5.1 Extend User interface with `admin_permissions?: string[]`
  - [x] 5.2 Add `hasPermission(permission: string)` helper to AuthContext
  - [x] 5.3 Hide sidebar nav items the admin doesn't have permission for
  - [x] 5.4 Show "Insufficient permissions" message on gated pages

- [x] Task 6: Add Discord role sync on role changes (AC: #2)
  - [x] 6.1 In `PATCH /admin/users/{id}` handler, when `role` field changes: send webhook to `bot:8080/webhook/role-change` with `{discord_id, old_role, new_role}`
  - [x] 6.2 Add `handle_role_change()` webhook handler in `bot/main.py`: adds/removes Discord roles (`BOOSTER_ROLE_ID`, `ADVERTISER_ROLE_ID`, `ADMIN_ROLE_ID`) based on new_role
  - [x] 6.3 Register route `app.router.add_post("/webhook/role-change", handle_role_change)` in bot webhook server

- [x] Task 7: Write tests (AC: #1, #3, #4)
  - [x] 7.1 Test admin with `["*"]` can access all endpoints
  - [x] 7.2 Test admin with `["MANAGE_ORDERS"]` can access order endpoints but not payment endpoints
  - [x] 7.3 Test admin with no permissions (`null` or `[]`) gets 403 on all admin endpoints
  - [x] 7.4 Test permission update endpoint (only superadmin can modify)

## Dev Notes

### Critical Context: Currently Monolithic Admin Role

Current state: **all 97 admin endpoints** use `get_admin_user()` which checks `user.role == ADMIN` with no granular permissions. Every admin has equal access to everything.

### Design Decision: JSONB Permissions Array

Use a simple JSONB array on the User model rather than a separate permissions table:
- `admin_permissions: ["MANAGE_ORDERS", "MANAGE_PAYMENTS"]` for limited admin
- `admin_permissions: ["*"]` for superadmin (full access)
- `admin_permissions: null` for new admin (no access until configured) — AC #4

This avoids: join tables, permission group management, complex RBAC frameworks.

### Permission Constants

| Permission | Routes Covered |
|-----------|---------------|
| `MANAGE_ORDERS` | Order CRUD, assignment, reassignment, status changes |
| `MANAGE_PAYMENTS` | Booster/advertiser payouts, payment confirmations |
| `MANAGE_USERS` | User listing, ban/unban, role changes, delete |
| `MANAGE_RECRUITMENT` | Application review, approve/reject |
| `MANAGE_TIERS` | Tier config, overrides, loyalty tiers |
| `VIEW_AUDIT_LOGS` | Audit log listing and detail |
| `MANAGE_SYSTEM` | Webhooks, system configuration |
| `MANAGE_CATALOG` | Services, games, bundles, flash sales |
| `*` | Superadmin wildcard — all permissions |

### Discord Role Sync on Role Change

When an admin changes a user's role via the web panel (e.g., customer → booster), the backend sends a webhook to the bot which adds/removes the corresponding Discord roles in real-time:

- `customer` → remove all special roles
- `booster` → add `BOOSTER_ROLE_ID`, remove advertiser/admin roles
- `advertiser` → add `ADVERTISER_ROLE_ID`, remove booster/admin roles
- `admin` → add `ADMIN_ROLE_ID`, remove booster/advertiser roles

Pattern already exists for ban/unban sync (`POST /webhook/notification`). This adds `POST /webhook/role-change`.

### Migration Strategy

1. Add nullable `admin_permissions` column
2. Backfill existing admins with `["*"]` to maintain current access
3. New admins created after migration get `null` (no access)
4. Gradually assign granular permissions as needed

### `require_permission` Dependency Pattern

```python
def require_permission(permission: str):
    async def checker(user: User = Depends(get_admin_user)):
        perms = user.admin_permissions or []
        if "*" in perms or permission in perms:
            return user
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    return Depends(checker)
```

### Architecture Compliance

- JSONB column avoids enum migration issues (new permissions added without migration)
- `get_admin_user` remains as the base check (is this user an admin?) — permission check layers on top
- Frontend sidebar gating prevents confusion; backend enforces actual access
- Audit log already captures user_id on every request via middleware

### References

- [Source: _bmad-output/planning-artifacts/epics.md — Story 9.6, lines 2372-2396]
- [Source: backend/app/services/auth.py — get_admin_user dependency]
- [Source: backend/app/models/user.py — User model, UserRole enum]
- [Source: backend/app/routers/admin.py — 38 admin endpoints using get_admin_user]

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
