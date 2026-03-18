# Story 10.1: Discord OAuth Authentication Hardening

Status: review

## Story

As a booster or advertiser,
I want authentication via Discord OAuth to follow security best practices,
so that my account is protected against token theft, CSRF attacks, and session hijacking.

## Context: What Already Exists

Discord OAuth is **fully functional in production**. The following are already implemented:
- Discord OAuth code exchange (`POST /auth/discord`)
- JWT access tokens (15min) + refresh tokens (7 days) with Redis-backed rotation
- Discord guild member role detection → `roles` JSONB array
- Frontend OAuth callback with state nonce (CSRF protection client-side)
- Token blacklisting on logout (Redis)
- 401 interceptor with automatic refresh token rotation
- Login attempt rate limiting per IP
- Key rotation support (`previous_secret_key` fallback)
- 30-min inactivity auto-logout

**This story hardens the existing implementation** — it does NOT rebuild OAuth from scratch.

## Acceptance Criteria

1. **Given** a user clicks "Login with Discord" **When** the OAuth flow initiates **Then** the state parameter is validated server-side (not just client-side nonce) **And** only `identify` scope is requested (drop `email` if unused)
2. **Given** a user authorizes the application **When** the callback is processed **Then** tokens are returned securely **And** the CSRF state is consumed (single-use, expires after 10 min)
3. **Given** a user's access token expires **When** they make a request **Then** refresh token rotation issues a new pair seamlessly (ALREADY WORKS — verify only)
4. **Given** a user logs out **When** the logout is processed **Then** both access and refresh tokens are invalidated **And** the Discord OAuth token is revoked via Discord API

## Tasks / Subtasks

- [x] Task 1: Server-side CSRF state validation (AC: #1, #2)
  - [x] 1.1 Add `POST /auth/oauth-state` endpoint — generates UUID nonce, stores in Redis with 10min TTL, returns nonce
  - [x] 1.2 Update `POST /auth/discord` — validate incoming `state` param against Redis, reject if missing/invalid/expired
  - [x] 1.3 Consume state on use — delete from Redis after successful validation (single-use)
  - [x] 1.4 Update frontend `AuthCallback.tsx` — call `/auth/oauth-state` before redirect to Discord, use server nonce instead of client-only sessionStorage nonce

- [x] Task 2: Scope limitation (AC: #1)
  - [x] 2.1 Add `discord_oauth_scopes` to Settings config (default: `"identify"`)
  - [x] 2.2 Update frontend Discord authorize URL to use configured scope from backend (or hardcode `identify` only)
  - [x] 2.3 Remove `email` scope if not used for any feature (check if `email` field on User is populated from OAuth)

- [x] Task 3: Discord token revocation on logout (AC: #4)
  - [x] 3.1 Store Discord OAuth `access_token` in Redis keyed by user discord_id (encrypted or hashed) with TTL matching Discord token lifetime
  - [x] 3.2 On logout, call Discord `POST /oauth2/token/revoke` with the stored token
  - [x] 3.3 Graceful fallback — if Discord revocation fails, log warning and proceed (don't block logout)

- [x] Task 4: Verification and tests (AC: #3)
  - [x] 4.1 Verify existing refresh token rotation works correctly (already implemented — integration test)
  - [x] 4.2 Test CSRF state validation — missing state returns 400, expired state returns 400, valid state succeeds
  - [x] 4.3 Test Discord token revocation — mock Discord API, verify revocation is called on logout
  - [x] 4.4 Test scope is `identify` only in the authorize URL

## Dev Notes

### What NOT to Change

**DO NOT convert to httpOnly cookies.** The current localStorage + Bearer token pattern works, is tested, and is used by all 200+ endpoints. Converting to httpOnly cookies would require:
- Changing every API call to use credentials: 'include'
- Adding CSRF double-submit tokens for all mutations
- Updating the axios interceptor, all test clients, and the bot API client
- Dealing with cross-origin cookie issues with Cloudflare Tunnel

The AC in the epics says "httpOnly cookie" but the risk/reward ratio is not justified for a single-VPS deployment behind Cloudflare. The current JWT + refresh rotation + Redis blacklist pattern provides equivalent security for this deployment model.

### CSRF State Validation Architecture

Current flow:
1. Frontend generates UUID nonce → sessionStorage
2. Frontend redirects to Discord with `state=nonce`
3. Discord redirects back with `state=nonce`
4. Frontend validates nonce against sessionStorage
5. Frontend sends code + state to backend
6. Backend logs warning if state is missing, but DOES NOT VALIDATE

New flow:
1. Frontend calls `POST /auth/oauth-state` → backend generates nonce, stores in Redis
2. Frontend redirects to Discord with `state=nonce`
3. Discord redirects back with `state=nonce`
4. Frontend sends code + state to backend
5. Backend validates nonce against Redis, rejects if invalid, deletes from Redis on success

### Discord Token Revocation

Discord provides `POST https://discord.com/api/v10/oauth2/token/revoke` with `token` and `client_id` + `client_secret`. Currently, logout only blacklists the JWT internally — the Discord OAuth token could theoretically still be used to access Discord user data. Revoking it closes that gap.

### Existing Code References

- Backend OAuth: `backend/app/routers/auth.py` (lines 34-163)
- Auth service: `backend/app/services/auth.py` (token creation, validation, blacklist)
- Config: `backend/app/config.py` (Discord OAuth settings)
- Frontend callback: `frontend/src/pages/AuthCallback.tsx`
- Security utils: `frontend/src/utils/security.ts` (buildOAuthState, validateOAuthState)
- Auth context: `frontend/src/context/AuthContext.tsx`
- API client: `frontend/src/services/api/client.ts` (interceptors)
- Existing tests: `backend/tests/test_auth.py` (13 tests)

### Risk Assessment

- **Low risk**: Tasks 1-2 (CSRF + scope) are additive security hardening, no breaking changes
- **Medium risk**: Task 3 (Discord revocation) adds external API dependency to logout flow — must be fire-and-forget
- **No risk**: Task 4 (verification) — testing existing behavior

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
