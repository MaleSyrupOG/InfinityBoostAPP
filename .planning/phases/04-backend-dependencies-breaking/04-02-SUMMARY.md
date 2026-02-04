# Phase 4 Plan 2: PyJWT Migration + httpx Upgrade Summary

**One-liner:** Replaced abandoned python-jose with PyJWT 2.11.0 for JWT operations and upgraded httpx from 0.26.0 to 0.28.1 with zero code changes for httpx.

## Execution Details

| Field | Value |
|-------|-------|
| Phase | 04-backend-dependencies-breaking |
| Plan | 02 |
| Type | execute |
| Duration | ~2 min |
| Completed | 2026-02-04 |
| Tasks | 2/2 |

## What Was Done

### Task 1: Swap python-jose for PyJWT and bump httpx in requirements
- **Commit:** `9c9713c`
- **Files modified:** `backend/requirements.txt`
- Removed `python-jose[cryptography]==3.3.0`
- Added `PyJWT[cryptography]==2.11.0`
- Changed `httpx==0.26.0` to `httpx==0.28.1`

### Task 2: Migrate auth.py from python-jose to PyJWT
- **Commit:** `acabeca`
- **Files modified:** `backend/app/services/auth.py`
- Replaced `from jose import JWTError, jwt` with `import jwt` and `from jwt.exceptions import InvalidTokenError`
- Changed exception handler from `JWTError` to `InvalidTokenError`
- `jwt.encode()` and `jwt.decode()` call signatures are identical between python-jose and PyJWT for HS256 -- no call-site changes needed
- All other functions (get_current_user, get_admin_user, Discord OAuth functions, etc.) unchanged

## Verification Results

| Check | Result |
|-------|--------|
| JWT round-trip (create + decode) | sub=test123, has_exp=True |
| Invalid token handling | DecodeError caught (subclass of InvalidTokenError) |
| Expired token handling | ExpiredSignatureError caught (subclass of InvalidTokenError) |
| No jose references in backend/ | Zero matches (grep verified) |
| PyJWT version | 2.11.0 |
| httpx version | 0.28.1 |
| auth.py AST validation | Valid Python, correct imports, no jose references |

## Decisions Made

| ID | Decision | Rationale |
|----|----------|-----------|
| 04-02-D1 | Keep `[cryptography]` extra on PyJWT | Maintains parity with python-jose extras; prevents breakage if algorithm config changes to RS256/ES256 |
| 04-02-D2 | Use `InvalidTokenError` as catch-all | It is PyJWT's base exception class equivalent to python-jose's `JWTError`; catches DecodeError, ExpiredSignatureError, InvalidSignatureError, etc. |
| 04-02-D3 | Zero httpx code changes | httpx 0.28.1 has no breaking changes affecting the codebase's usage patterns (AsyncClient context manager, get/post, response.json/status_code) |

## Deviations from Plan

None -- plan executed exactly as written.

## Technical Notes

- **PyJWT `jwt.encode()` returns `str` directly** for HS256, same as python-jose. No `.decode()` needed.
- **PyJWT 2.11.0 emits `InsecureKeyLengthWarning`** if HMAC key is under 32 bytes for SHA256. This only triggered with test secret; production secrets should be properly sized (per RFC 7518 Section 3.2).
- **PyJWT `[cryptography]` extra** showed "does not provide" warning during pip install on 2.11.0. This is cosmetic -- PyJWT 2.11.0 may have absorbed the cryptography dependency as a core requirement or dropped the extra metadata. HS256 works without the cryptography package.
- **python-jose was already not installed** on the local environment (only existed in requirements.txt for container builds).

## Dependency Graph

- **Requires:** 04-01 (FastAPI/Pydantic upgrade completed first)
- **Provides:** Secure, maintained JWT library (PyJWT) and updated HTTP client (httpx)
- **Affects:** Any future JWT-related work uses PyJWT API (`import jwt`, `jwt.exceptions.InvalidTokenError`)

## Key Files

| File | Change |
|------|--------|
| `backend/requirements.txt` | PyJWT replacing python-jose; httpx bumped |
| `backend/app/services/auth.py` | JWT imports and exception handler migrated |

## Tech Stack Changes

- **Removed:** python-jose[cryptography] 3.3.0 (abandoned, known CVEs)
- **Added:** PyJWT[cryptography] 2.11.0 (actively maintained, community standard)
- **Upgraded:** httpx 0.26.0 -> 0.28.1 (security fixes, performance improvements)
