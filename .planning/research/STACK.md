# Technology Stack Upgrade Guide

**Project:** WoW POS (infinityboost.me) -- Dependency Modernization
**Researched:** 2026-02-03
**Scope:** Safe upgrade path from current pinned versions to modern targets
**Overall Confidence:** HIGH (most changes verified via official docs/changelogs)

---

## Current vs Target Versions

### Backend (Python)

| Package | Current | Target | Breaking? | Risk |
|---------|---------|--------|-----------|------|
| Python | 3.11 | 3.12 | Minor | LOW |
| FastAPI | 0.109.0 | 0.128.x | YES | MEDIUM |
| SQLAlchemy | 2.0.25 | 2.0.46 | Minor | LOW |
| Pydantic | 2.5.3 | 2.12.x | Minor | LOW |
| pydantic-settings | 2.1.0 | 2.7.x | Minor | LOW |
| uvicorn | 0.27.0 | 0.40.x | YES | LOW |
| discord.py | 2.3.2 | 2.6.x | Minor | LOW |
| alembic | 1.13.1 | 1.18.x | YES | LOW |
| asyncpg | 0.29.0 | 0.31.x | Minor | LOW |
| httpx | 0.26.0 | 0.28.x | YES | MEDIUM |
| python-jose | 3.3.0 | REPLACE | YES | MEDIUM |
| websockets | 12.0 | 14.x | Minor | LOW |
| aiohttp | 3.9.1 | 3.11.x | Minor | LOW |
| python-multipart | 0.0.6 | 0.0.20+ | Minor | LOW |

### Frontend (Node.js)

| Package | Current | Target | Breaking? | Risk |
|---------|---------|--------|-----------|------|
| React | 18.2 | 19.x | YES | MEDIUM |
| react-dom | 18.2 | 19.x | YES | MEDIUM |
| react-router-dom | 6.21 | 7.x | YES | MEDIUM |
| Vite | 5.0.8 | 7.x | YES | MEDIUM |
| Tailwind CSS | 3.4 | 4.x | YES | HIGH |
| TypeScript | 5.9.3 | 5.7+ | Minor | LOW |
| @tanstack/react-query | 5.14 | 5.x latest | Minor | LOW |

### Infrastructure

| Component | Current | Target | Breaking? | Risk |
|-----------|---------|--------|-----------|------|
| Docker Python base | 3.11-slim | 3.12-slim | Minor | LOW |
| docker-compose version key | '3.8' | Remove | Cosmetic | NONE |
| Node.js (frontend build) | 20-alpine | 22-alpine | Minor | LOW |

---

## Detailed Breaking Changes Per Dependency

### 1. FastAPI 0.109 --> 0.128

**Confidence: HIGH** (verified via official release notes and docs)

#### Critical: Security status code change (v0.122.0)

FastAPI security classes (`HTTPBearer`, `HTTPBasic`, `OAuth2PasswordBearer`, etc.) now return **401 Unauthorized** instead of **403 Forbidden** when authentication fails, per RFC 7235/9110.

**Impact on this codebase:** The codebase uses `HTTPBearer(auto_error=False)` in `backend/app/services/auth.py:16`, meaning the security class itself never auto-raises. The code manually raises `HTTPException(status_code=401)` in the `get_current_user` function. **This means the breaking change has minimal impact** -- the codebase already uses 401 manually. However, if `auto_error=True` were used anywhere, the status codes would change.

**Action required:**
- Verify no tests or frontend code expects 403 for authentication failures from security classes.
- The existing `auto_error=False` pattern insulates from this change.

#### Minor: Python 3.8 support dropped (v0.125.0)

Not relevant -- this codebase runs Python 3.11+.

#### Minor: Dependency caching change (v0.123.0)

Dependencies are now cached using `functools.cached_property`. Only affects apps using security scopes with dependency caching.

**Impact on this codebase:** None. No security scope usage detected.

#### Info: Pydantic v1 deprecation warnings (v0.126+)

Warnings emitted when using `pydantic.v1` compatibility imports.

**Impact on this codebase:** None. The codebase uses Pydantic v2 natively (BaseModel, field_validator, etc.).

**Sources:**
- [FastAPI Release Notes](https://fastapi.tiangolo.com/release-notes/)
- [FastAPI 401 vs 403 Guide](https://fastapi.tiangolo.com/how-to/authentication-error-status-code/)

---

### 2. SQLAlchemy 2.0.25 --> 2.0.46

**Confidence: HIGH** (verified via official changelog)

#### Critical: Greenlet no longer auto-installed (v2.0.46)

The `greenlet` dependency for asyncio support is no longer installed by default. You must explicitly install `sqlalchemy[asyncio]` or add `greenlet` to requirements.

**Impact on this codebase:** The requirements already specify `sqlalchemy[asyncio]==2.0.25`. As long as the `[asyncio]` extra is maintained in the target version pin, greenlet will be installed. **No code changes needed, but verify the extra is kept.**

**Action required:**
- Keep `sqlalchemy[asyncio]==2.0.46` (with the `[asyncio]` extra) in requirements.txt.

#### Minor: Mypy plugin deprecation

The mypy plugin is deprecated and broken with mypy 1.11+.

**Impact on this codebase:** No mypy usage detected. Not relevant.

#### Minor: PEP 695 type alias handling

Affects code using `TypeAliasType` with mapped columns.

**Impact on this codebase:** No PEP 695 types detected. Not relevant.

#### Minor: Dataclass mixin deprecation

Affects `MappedAsDataclass` with mixin inheritance.

**Impact on this codebase:** The codebase uses `DeclarativeBase` and standard `Mapped` columns, not dataclass-style. Not relevant.

**Sources:**
- [SQLAlchemy 2.0 Changelog](https://www.sqlalchemy.org/changelog/CHANGES_2_0_44)
- [SQLAlchemy GitHub Releases](https://github.com/sqlalchemy/sqlalchemy/releases)

---

### 3. Pydantic 2.5.3 --> 2.12.x

**Confidence: HIGH** (verified via changelog and release notes)

#### No breaking changes for this codebase's usage patterns.

The codebase uses:
- `BaseModel` with `class Config: from_attributes = True` (supported, not deprecated in v2 -- `model_config` is preferred but inner Config still works)
- `field_validator` (v2 API, fully supported)
- `Field`, `HttpUrl`, `BaseModel` (all stable)

#### Notable improvements available:
- v2.11: Up to 2x faster schema build times, 2-5x memory reduction for large model sets.
- v2.12: `exclude_if` field-level support, `ValidateAs` annotation helper.

#### Minor behavior change (v2.9): `json_schema_extra` dict merging

If the codebase uses `json_schema_extra` with dicts, the merging behavior changed. No usage detected in this codebase.

#### Minor (v2.12): Decimal constraint coercion removed

If using `Decimal` fields with constraints, coercion behavior changed. No Decimal constraint usage detected.

**Action required:**
- No code changes needed. Drop-in upgrade.
- Optional: Migrate `class Config` inner classes to `model_config = ConfigDict(...)` for modern style.

**Sources:**
- [Pydantic Changelog](https://docs.pydantic.dev/latest/changelog/)
- [Pydantic v2.12 Release](https://github.com/pydantic/pydantic/releases/tag/v2.12.0)

---

### 4. pydantic-settings 2.1.0 --> 2.7.x

**Confidence: MEDIUM** (verified via GitHub releases, some details from community)

#### Minor: Requires pydantic >= 2.7.0

v2.5.0+ of pydantic-settings requires pydantic >= 2.8.2. Must upgrade pydantic first.

#### Minor: env_prefix fix

A fix prevents fallback to env vars without prefix. The codebase does not use `env_prefix`, so this is not relevant.

#### Breaking: inner `class Config` --> `model_config`

The codebase uses `class Config: env_file = ".env"; extra = "ignore"` in `backend/app/config.py`. This still works in pydantic-settings 2.7 but is the older style. The modern approach is:

```python
model_config = SettingsConfigDict(env_file=".env", extra="ignore")
```

**Action required:**
- Upgrade pydantic first (to >= 2.8.2), then upgrade pydantic-settings.
- Optional but recommended: migrate `class Config` to `model_config = SettingsConfigDict(...)`.

**Sources:**
- [pydantic-settings GitHub Releases](https://github.com/pydantic/pydantic-settings/releases)

---

### 5. uvicorn 0.27 --> 0.40

**Confidence: MEDIUM** (official changelog partially verified)

#### Breaking: Python 3.8 dropped (v0.34), Python 3.9 dropped (v0.40)

uvicorn 0.40 requires Python 3.10+.

**Impact on this codebase:** Running Python 3.11 (upgrading to 3.12). No impact.

#### Breaking: WatchGod support removed (v0.33)

The `--reload` flag now only supports `watchfiles`. The `watchgod` library is no longer supported.

**Impact on this codebase:** The docker-compose uses `uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload`. This uses the default file watcher. Ensure `watchfiles` is installed (it comes with `uvicorn[standard]`).

**Action required:**
- Keep using `uvicorn[standard]` in requirements.txt.
- No code changes needed.

**Sources:**
- [Uvicorn Release Notes](https://uvicorn.dev/release-notes/)
- [Uvicorn GitHub Releases](https://github.com/encode/uvicorn/releases)

---

### 6. discord.py 2.3.2 --> 2.6.x

**Confidence: HIGH** (verified via official changelog)

#### No breaking changes. Additive/backward-compatible release series.

Notable additions:
- v2.4: General improvements.
- v2.5: Default file size limit changed to 10 MiB (matches Discord). AEAD XChaCha20 Poly1305 voice encryption.
- v2.6: Components v2 (`ui.LayoutView`), `TextInput.label` deprecated in favor of `ui.Label`.

#### Deprecations to note:
- `abc.Messageable.pins()` is now an async iterator (old `await` style deprecated).
- `discord.ui.TextInput.label` is optional, deprecated in favor of `discord.ui.Label`.

**Impact on this codebase:** The bot uses app_commands, Views, Modals, and standard message sending. No `pins()` usage detected. If any `TextInput.label` usage exists in modals, it still works but emits deprecation warnings.

**Action required:**
- No code changes needed. Drop-in upgrade.
- Optional: update any `TextInput` usage to use `ui.Label` for forward-compatibility.

**Sources:**
- [discord.py Changelog](https://discordpy.readthedocs.io/en/latest/whats_new.html)
- [discord.py GitHub Releases](https://github.com/Rapptz/discord.py/releases)

---

### 7. alembic 1.13.1 --> 1.18.x

**Confidence: HIGH** (verified via official changelog)

#### Breaking: Python 3.10+ required (v1.18)

Alembic 1.18 requires Python >= 3.10.

**Impact on this codebase:** Moving to Python 3.12. No issue.

#### Breaking: `include_symbol` hook removed

The deprecated `include_symbol` has been removed in favor of `include_name`.

**Impact on this codebase:** No alembic imports detected in the application code (alembic is used as a CLI tool with migration files). The `alembic.ini` and `env.py` would need to be checked if `include_symbol` is used. **LOW risk** -- this hook is only relevant if the alembic env.py explicitly configures it.

#### New: pyproject.toml support, plugin system, bulk reflection

These are additive features. The bulk reflection in v1.18 improves autogenerate performance with PostgreSQL.

#### Warning: v1.18.0 had a regression with `NoReferencedTableError`

Fixed in 1.18.2+. Pin to >= 1.18.2.

**Action required:**
- Pin to `alembic>=1.18.2` (avoid the 1.18.0 regression).
- Check `env.py` for any `include_symbol` usage and migrate to `include_name`.

**Sources:**
- [Alembic Changelog](https://alembic.sqlalchemy.org/en/latest/changelog.html)

---

### 8. asyncpg 0.29 --> 0.31

**Confidence: LOW** (web search unavailable, based on training data)

#### Generally backward-compatible minor releases.

asyncpg follows a conservative release strategy. Changes between 0.29 and 0.31 are primarily:
- Python version support updates
- PostgreSQL compatibility improvements
- Bug fixes

**Action required:**
- Drop-in upgrade. Test database connections and queries.
- Verify SSL connection behavior hasn't changed (the codebase uses `?ssl=require`).

**Sources:**
- [asyncpg GitHub Releases](https://github.com/MagicStack/asyncpg/releases)

---

### 9. httpx 0.26 --> 0.28

**Confidence: HIGH** (verified via official changelog)

#### Breaking: `proxies` argument removed (v0.28)

Deprecated in 0.26, removed in 0.28. Must use `proxy=` or `mounts=`.

**Impact on this codebase:** No `proxies` usage detected. The codebase uses `httpx.AsyncClient()` with default settings. **No impact.**

#### Breaking: `app` argument removed (v0.28)

Deprecated in 0.27, removed in 0.28. Must use `transport=httpx.ASGITransport(app=...)`.

**Impact on this codebase:** No `app=` argument usage detected. The codebase uses httpx as a standard HTTP client for external API calls (Discord API, bot webhook). **No impact.**

#### Minor: SSL config deprecations (v0.28)

`verify=<string>` and `cert=` are deprecated (still work, will warn).

**Impact on this codebase:** No SSL string verify or cert usage detected. **No impact.**

#### Minor: JSON bodies use compact representation (v0.28)

JSON request bodies are now serialized without extra whitespace.

**Impact on this codebase:** No impact -- the codebase sends standard JSON payloads to Discord API and internal services.

**Action required:**
- Drop-in upgrade. No code changes needed.

**Sources:**
- [httpx Changelog](https://github.com/encode/httpx/blob/master/CHANGELOG.md)
- [httpx PyPI](https://pypi.org/project/httpx/)

---

### 10. python-jose 3.3.0 --> REPLACE WITH PyJWT

**Confidence: HIGH** (verified via FastAPI docs update and community consensus)

#### CRITICAL: python-jose is effectively abandoned.

python-jose has not been actively maintained. Its `ecdsa` dependency had an unpatched vulnerability. FastAPI has officially updated its documentation to recommend PyJWT instead.

**Impact on this codebase:** The codebase uses python-jose for JWT encode/decode in `backend/app/services/auth.py`:
```python
from jose import JWTError, jwt
jwt.encode(to_encode, settings.secret_key, algorithm=settings.algorithm)
jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
```

#### Migration to PyJWT:

The API is nearly identical:

```python
# Before (python-jose):
from jose import JWTError, jwt
token = jwt.encode(payload, secret, algorithm="HS256")
data = jwt.decode(token, secret, algorithms=["HS256"])

# After (PyJWT):
import jwt
from jwt.exceptions import InvalidTokenError
token = jwt.encode(payload, secret, algorithm="HS256")
data = jwt.decode(token, secret, algorithms=["HS256"])
```

**Key differences:**
1. Import changes: `from jose import JWTError, jwt` --> `import jwt` + `from jwt.exceptions import InvalidTokenError`
2. Exception class: `JWTError` --> `InvalidTokenError` (or catch `jwt.exceptions.PyJWTError` for broader catch)
3. `jwt.encode()` in PyJWT returns a `str` directly (python-jose also returns str for HS256, so no change)

**Action required:**
1. Replace `python-jose[cryptography]==3.3.0` with `PyJWT[crypto]==2.10.1` in requirements.txt.
2. Update `backend/app/services/auth.py`:
   - Change `from jose import JWTError, jwt` to `import jwt` and `from jwt.exceptions import InvalidTokenError`
   - Change `except JWTError:` to `except (jwt.InvalidTokenError, jwt.DecodeError):`
3. This is a 5-line change. Low effort, high security value.

**Sources:**
- [FastAPI Discussion #9587](https://github.com/fastapi/fastapi/discussions/9587)
- [PyJWT PyPI](https://pypi.org/project/PyJWT/)

---

### 11. React 18 --> 19

**Confidence: HIGH** (verified via official React upgrade guide)

#### Breaking: `ReactDOM.render` removed

**Impact on this codebase:** The codebase uses `ReactDOM.createRoot()` in `frontend/src/main.tsx`. **No impact.**

#### Breaking: `ReactDOM.hydrate` removed

**Impact on this codebase:** No SSR hydration used. **No impact.**

#### Breaking: String refs removed

**Impact on this codebase:** No string refs detected. The codebase uses modern functional components. **No impact.**

#### Breaking: `forwardRef` no longer needed

`ref` can now be passed as a regular prop to function components. `forwardRef` still works but is deprecated.

**Impact on this codebase:** No `forwardRef` usage detected in the source. **No impact.**

#### Breaking: UMD builds removed

**Impact on this codebase:** Uses ESM via Vite. **No impact.**

#### New: ref as prop, Actions API, React Compiler (experimental)

These are additive features, not breaking.

#### Types changes:

`@types/react` and `@types/react-dom` need to be updated to versions that support React 19. React 19 includes types natively in some setups.

**Action required:**
1. Install React 18.3 first (adds deprecation warnings), test, then upgrade to 19.
2. Update `react`, `react-dom`, `@types/react`, `@types/react-dom` together.
3. Run the official codemod: `npx codemod@latest react/19/migration-recipe`
4. Verify `react-helmet-async` and `@tanstack/react-query` are compatible with React 19.

**Sources:**
- [React 19 Upgrade Guide](https://react.dev/blog/2024/04/25/react-19-upgrade-guide)

---

### 12. react-router-dom 6.21 --> react-router 7.x

**Confidence: HIGH** (verified via official upgrade guide)

#### Breaking: Package rename

`react-router-dom` is deprecated. All imports come from `react-router` in v7.

#### Non-breaking if future flags enabled

The v7 upgrade is designed as non-breaking if you first enable all future flags in the latest v6.x.

**Impact on this codebase:** The codebase uses:
- `BrowserRouter` from `react-router-dom` in `main.tsx`
- `Routes`, `Route` from `react-router-dom` in `App.tsx`
- `Link`, `useNavigate`, `useParams`, `useSearchParams`, `Navigate` across pages

All of these exist in `react-router` v7 with the same API.

**Action required:**
1. Update to latest `react-router-dom@6.x` first.
2. Enable future flags one by one (`v7_startTransition`, `v7_relativeSplatPath`, `v7_fetcherPersist`).
3. Replace `react-router-dom` with `react-router` package.
4. Update all imports: `from 'react-router-dom'` --> `from 'react-router'`.
5. Optional: migrate from `<BrowserRouter>` to `createBrowserRouter`/`<RouterProvider>` for data router features.

**Sources:**
- [React Router v6 to v7 Upgrade Guide](https://reactrouter.com/upgrading/v6)

---

### 13. Vite 5 --> 7

**Confidence: HIGH** (verified via official migration guides)

#### Breaking: Node.js 20.19+ or 22.12+ required (v7)

Node.js 18 is dropped. The Dockerfile already uses `node:20-alpine` which should meet this requirement, but you may want to upgrade to `node:22-alpine` for long-term support.

#### Breaking: Default browser target changed

From `'modules'` to `'baseline-widely-available'`. Browser minimums: Chrome 107, Edge 107, Firefox 104, Safari 16.0.

**Impact on this codebase:** The codebase does not explicitly set `build.target` in vite.config.ts. The new default is more restrictive but still covers all modern browsers. **No action needed unless targeting very old browsers.**

#### Breaking: `splitVendorChunkPlugin` removed

**Impact on this codebase:** Not used. The codebase uses `manualChunks` in `build.rollupOptions.output`. **No impact.**

#### Breaking: Sass legacy API removed

**Impact on this codebase:** No Sass usage detected. **No impact.**

#### Breaking: CSS output filename in library mode (v6)

**Impact on this codebase:** Not using library mode. **No impact.**

#### Breaking: CommonJS strictRequires default changed to `true` (v6)

**Impact on this codebase:** The codebase uses ESM (`"type": "module"` in package.json). **Minimal impact.** May affect some CJS dependencies in node_modules.

#### Consideration: Rolldown-powered builds (preview in v7)

`rolldown-vite` is available as a drop-in replacement. Not required yet but will become default in Vite 8.

**Action required:**
1. Ensure Node.js >= 20.19 in Dockerfile (current `node:20-alpine` should work, verify exact version).
2. Update `@vitejs/plugin-react` to latest compatible version.
3. Test build output -- manualChunks configuration in vite.config.ts should still work.
4. Consider adding `@tailwindcss/vite` plugin if upgrading Tailwind to v4.

**Sources:**
- [Vite 7 Announcement](https://vite.dev/blog/announcing-vite7)
- [Vite Migration from v5](https://v6.vite.dev/guide/migration)
- [Vite Migration from v6](https://vite.dev/guide/migration)

---

### 14. Tailwind CSS 3.4 --> 4.x

**Confidence: HIGH** (verified via official upgrade guide)

This is the **highest-risk upgrade** in the entire stack. Tailwind 4 is a fundamental rewrite with CSS-first configuration.

#### Breaking: Configuration system overhaul

- `tailwind.config.js` replaced by CSS-first configuration.
- `@tailwind base/components/utilities` directives replaced by `@import "tailwindcss"`.
- PostCSS plugin replaced by dedicated `@tailwindcss/vite` plugin (for Vite projects).

**Impact on this codebase:**
- `tailwind.config.js` has custom theme colors (`wow`, `midnight` namespaces) and custom background images.
- `postcss.config.js` uses the old `tailwindcss` PostCSS plugin.
- `index.css` uses `@tailwind base/components/utilities` directives.
- `index.css` uses `@apply` for custom utility classes.

All of these need migration.

#### Breaking: `@tailwind` directives removed

```css
/* Before (v3) */
@tailwind base;
@tailwind components;
@tailwind utilities;

/* After (v4) */
@import "tailwindcss";
```

#### Breaking: `@apply` changes

`@apply` still works but custom utilities should use `@utility` directive. `@apply` in the main CSS file should continue to work, but in component CSS files you need to import the main stylesheet.

**Impact on this codebase:** The `index.css` uses `@apply` for `.btn-primary`, `.btn-secondary`, `.card`, `.input-field`. These will continue to work after the CSS import change.

#### Breaking: Ring width default change

`ring` now needs explicit width: use `ring-3` instead of `ring`.

**Impact on this codebase:** 13 occurrences of `ring` across 8 files. Most are `focus:ring-1` (explicit width, no change needed). Check for bare `ring` usage.

#### Breaking: Space/divide utility selector changes

`space-x-*` and `space-y-*` selectors changed for performance. Recommendation: use `gap` with flex/grid.

#### Breaking: Custom colors to CSS variables

Tailwind 4 uses CSS custom properties for colors. The custom `wow` and `midnight` color palettes will need to be migrated from JS config to CSS `@theme` syntax:

```css
@theme {
  --color-wow-gold: #FFD100;
  --color-wow-alliance: #0078FF;
  --color-wow-horde: #B30000;
  --color-wow-bg: #0a0a14;
  --color-wow-card: #12111f;
  --color-wow-accent: #1e1a3a;
  --color-midnight-void: #1a0a2e;
  --color-midnight-purple: #6b21a8;
  --color-midnight-ethereal: #a855f7;
  --color-midnight-deep: #0f0a1a;
  --color-midnight-blue: #1e1b4b;
  --color-midnight-silver: #a5b4fc;
  --color-midnight-crimson: #be123c;
}
```

#### Breaking: Browser requirements

Tailwind 4 requires Safari 16.4+, Chrome 111+, Firefox 128+. Uses `@property` and `color-mix()`.

#### Automated upgrade tool available

```bash
npx @tailwindcss/upgrade
```

This handles most of the migration: dependency updates, config migration to CSS, and template file updates.

**Action required:**
1. Run the official upgrade tool: `npx @tailwindcss/upgrade`.
2. Replace `tailwindcss` + `autoprefixer` PostCSS plugins with `@tailwindcss/vite` plugin.
3. Migrate `tailwind.config.js` colors to CSS `@theme` variables.
4. Update `index.css`: replace `@tailwind` directives with `@import "tailwindcss"`.
5. Remove `postcss.config.js` (not needed with the Vite plugin).
6. Find and replace bare `ring` with `ring-3` where applicable.
7. Estimate: 2-4 hours for this codebase size.

**Sources:**
- [Tailwind CSS Upgrade Guide](https://tailwindcss.com/docs/upgrade-guide)

---

### 15. Docker / Infrastructure

**Confidence: HIGH**

#### docker-compose.yml: Remove `version` key

The `version: '3.8'` key is deprecated in Docker Compose V2 and produces warnings. It is a no-op.

**Action:** Remove line 1 (`version: '3.8'`).

#### Python base image: 3.11-slim --> 3.12-slim

Both `backend/Dockerfile` and `bot/Dockerfile` use `FROM python:3.11-slim`.

**Python 3.12 changes relevant to this codebase:**
- `distutils` module removed (was deprecated in 3.10). Should not affect this codebase.
- Improved error messages (f-string improvements, better tracebacks).
- Performance improvements (~5% faster on average).
- No breaking changes for the patterns used in this codebase.

**Action:** Update both Dockerfiles: `FROM python:3.12-slim`.

#### Node.js base image: Consider 22-alpine

The frontend Dockerfile uses `node:20-alpine`. Node 20 is in maintenance LTS until April 2026. Node 22 is active LTS until October 2027.

**Action:** Update to `node:22-alpine` for longer support window. Vite 7 requires Node 20.19+ which both satisfy.

---

## Recommended Upgrade Order

The order matters because of dependency chains. Group upgrades into waves to minimize risk.

### Wave 1: Zero-Risk Infrastructure (1 hour)

These changes are purely cosmetic/infra and cannot break application code.

1. **docker-compose.yml**: Remove `version: '3.8'` line.
2. **Dockerfiles**: Update `FROM python:3.11-slim` to `FROM python:3.12-slim` (backend + bot).
3. **Frontend Dockerfile**: Update `FROM node:20-alpine` to `FROM node:22-alpine` (both stages).

**Validation:** `docker compose build` succeeds. All containers start.

### Wave 2: Backend Safe Upgrades (30 minutes)

These are drop-in upgrades with no code changes required.

1. **SQLAlchemy**: `sqlalchemy[asyncio]==2.0.25` --> `sqlalchemy[asyncio]==2.0.46`
2. **asyncpg**: `asyncpg==0.29.0` --> `asyncpg==0.31.0`
3. **alembic**: `alembic==1.13.1` --> `alembic==1.18.3`
4. **discord.py**: `discord.py==2.3.2` --> `discord.py==2.6.4`
5. **aiohttp**: `aiohttp==3.9.1` --> `aiohttp==3.11.x`
6. **websockets**: `websockets==12.0` --> `websockets==14.x`
7. **python-multipart**: `python-multipart==0.0.6` --> `python-multipart==0.0.20`
8. **aiofiles**: `aiofiles==23.2.1` --> latest

**Validation:** Backend starts. API endpoints respond. Bot connects to Discord. WebSocket connections work.

### Wave 3: Backend Breaking Upgrades (2-3 hours)

These require code changes. Do them sequentially.

**Step 3a: Replace python-jose with PyJWT**
1. Replace `python-jose[cryptography]==3.3.0` with `PyJWT[crypto]==2.10.1` in `backend/requirements.txt`.
2. Update `backend/app/services/auth.py`:
   ```python
   # Old:
   from jose import JWTError, jwt
   # ...
   except JWTError:

   # New:
   import jwt
   from jwt.exceptions import InvalidTokenError
   # ...
   except (InvalidTokenError, jwt.DecodeError):
   ```
3. Test: login flow, token creation, token validation, expired token handling.

**Step 3b: Upgrade httpx**
1. `httpx==0.26.0` --> `httpx==0.28.1`
2. No code changes needed for this codebase.
3. Test: Discord OAuth flow, bot webhook calls, all external API calls.

**Step 3c: Upgrade Pydantic + pydantic-settings**
1. `pydantic==2.5.3` --> `pydantic==2.12.x`
2. `pydantic-settings==2.1.0` --> `pydantic-settings==2.7.x`
3. No code changes required (existing `class Config` pattern still works).
4. Optional: migrate `class Config` to `model_config = ConfigDict(...)` for modern style.
5. Test: all schema validation, settings loading, API request/response serialization.

**Step 3d: Upgrade FastAPI + uvicorn**
1. `fastapi==0.109.0` --> `fastapi==0.128.x`
2. `uvicorn[standard]==0.27.0` --> `uvicorn[standard]==0.40.x`
3. Do NOT pin starlette separately -- let FastAPI manage it.
4. Verify authentication status codes (should be fine with `auto_error=False`).
5. Test: all API endpoints, WebSocket connections, CORS, file uploads, authentication flows.

### Wave 4: Frontend Safe Upgrades (30 minutes)

1. **@tanstack/react-query**: `^5.14.0` --> `^5.x` latest (minor bump, no breaking changes).
2. **TypeScript**: `^5.9.3` --> latest 5.x.
3. **@vitejs/plugin-react**: Update to latest v4.x.

**Validation:** `npm run build` succeeds. Dev server works.

### Wave 5: React + Router Upgrade (2-3 hours)

**Step 5a: React 18.3 (deprecation warnings)**
1. Update to `react@18.3.x` and `react-dom@18.3.x`.
2. Run app, check console for deprecation warnings.
3. Fix any warnings.

**Step 5b: React 19**
1. Run codemod: `npx codemod@latest react/19/migration-recipe`
2. Update `react`, `react-dom`, `@types/react`, `@types/react-dom`.
3. Test: all pages render, context providers work, lazy loading works.

**Step 5c: react-router 7**
1. Update to latest `react-router-dom@6.x`.
2. Enable future flags in `<BrowserRouter>`: `future={{ v7_startTransition: true, v7_relativeSplatPath: true, v7_fetcherPersist: true }}`.
3. Test with flags enabled.
4. `npm uninstall react-router-dom && npm install react-router@latest`
5. Find and replace all imports: `'react-router-dom'` --> `'react-router'`.
6. Test: all navigation, route params, redirects.

### Wave 6: Tailwind CSS 4 + Vite 7 (3-4 hours)

This is the riskiest wave. Do it last, on a separate branch.

**Step 6a: Vite 5 --> 6 --> 7**
1. Update `vite` to latest 7.x.
2. Update `@vitejs/plugin-react` to v7-compatible version.
3. Verify `manualChunks` in vite.config.ts still works.
4. Test: dev server, production build.

**Step 6b: Tailwind CSS 3 --> 4**
1. Run `npx @tailwindcss/upgrade` in the frontend directory.
2. Install `@tailwindcss/vite` plugin.
3. Update `vite.config.ts` to add the Tailwind plugin.
4. Migrate custom colors from `tailwind.config.js` to CSS `@theme` (if the upgrade tool doesn't handle it).
5. Update `index.css` directives.
6. Remove `postcss.config.js` and `tailwind.config.js` (if fully migrated).
7. Remove `autoprefixer` and `postcss` from devDependencies.
8. Find bare `ring` usage and replace with `ring-3`.
9. Test: every page visually -- colors, spacing, hover states, responsive breakpoints.

---

## Dependencies NOT to Upgrade (and Why)

| Package | Current | Recommendation | Reason |
|---------|---------|---------------|--------|
| `pywebpush` | 1.14.0 | Stay or minor bump | Stable, rarely changes |
| Node.js (Dockerfile) | 20-alpine | Upgrade to 22-alpine, not higher | 22 is LTS; odd versions are unstable |

---

## Upgrade Risk Matrix

| Wave | Risk | Rollback Ease | Time | Dependencies |
|------|------|---------------|------|-------------|
| Wave 1: Infra | NONE | Easy (revert Dockerfiles) | 1h | None |
| Wave 2: Safe Backend | LOW | Easy (revert requirements.txt) | 30min | Wave 1 |
| Wave 3: Breaking Backend | MEDIUM | Moderate (code changes) | 2-3h | Wave 2 |
| Wave 4: Safe Frontend | LOW | Easy (revert package.json) | 30min | None |
| Wave 5: React + Router | MEDIUM | Moderate (codemod reversible) | 2-3h | Wave 4 |
| Wave 6: Tailwind + Vite | HIGH | Hard (config rewrite) | 3-4h | Wave 5 |

**Total estimated time:** 10-12 hours of focused work, plus testing.

---

## Test Strategy Per Wave

| Wave | What to Test |
|------|-------------|
| Wave 1 | Containers build and start. Services communicate. |
| Wave 2 | DB queries work. Bot connects. WebSockets connect. |
| Wave 3 | Auth flow (login/logout/token refresh). All API endpoints. Discord OAuth. Bot webhook calls. |
| Wave 4 | Frontend builds. Dev server starts. |
| Wave 5 | All page routes load. Navigation works. Auth callback works. |
| Wave 6 | Visual regression on EVERY page. Colors, spacing, hover, responsive. Production build size. |

---

## Final Requirements Files (Target State)

### backend/requirements.txt
```
fastapi==0.128.0
uvicorn[standard]==0.40.0
sqlalchemy[asyncio]==2.0.46
asyncpg==0.31.0
pydantic==2.12.0
pydantic-settings==2.7.1
PyJWT[crypto]==2.10.1
httpx==0.28.1
python-multipart==0.0.20
alembic==1.18.3
websockets==14.2
aiofiles==24.1.0
pywebpush==1.14.0
aiohttp==3.11.11
```

### bot/requirements.txt
```
discord.py==2.6.4
python-dotenv==1.0.0
aiohttp==3.11.11
asyncpg==0.31.0
sqlalchemy[asyncio]==2.0.46
```

### frontend/package.json (dependencies)
```json
{
  "dependencies": {
    "@tanstack/react-query": "^5.66.0",
    "axios": "^1.7.9",
    "react": "^19.0.0",
    "react-dom": "^19.0.0",
    "react-helmet-async": "^2.0.5",
    "react-router": "^7.1.0"
  },
  "devDependencies": {
    "@types/react": "^19.0.0",
    "@types/react-dom": "^19.0.0",
    "@tailwindcss/vite": "^4.0.0",
    "@vitejs/plugin-react": "^4.3.0",
    "tailwindcss": "^4.0.0",
    "typescript": "^5.7.0",
    "vite": "^7.0.0"
  }
}
```

Note: `autoprefixer` and `postcss` are removed (handled by `@tailwindcss/vite`).

---

## Sources

### Official Documentation
- [FastAPI Release Notes](https://fastapi.tiangolo.com/release-notes/)
- [FastAPI 401 vs 403 Guide](https://fastapi.tiangolo.com/how-to/authentication-error-status-code/)
- [SQLAlchemy 2.0 Changelog](https://www.sqlalchemy.org/changelog/CHANGES_2_0_44)
- [Pydantic Changelog](https://docs.pydantic.dev/latest/changelog/)
- [Uvicorn Release Notes](https://uvicorn.dev/release-notes/)
- [discord.py Changelog](https://discordpy.readthedocs.io/en/latest/whats_new.html)
- [Alembic Changelog](https://alembic.sqlalchemy.org/en/latest/changelog.html)
- [httpx Changelog](https://github.com/encode/httpx/blob/master/CHANGELOG.md)
- [React 19 Upgrade Guide](https://react.dev/blog/2024/04/25/react-19-upgrade-guide)
- [React Router v6 to v7 Upgrade](https://reactrouter.com/upgrading/v6)
- [Vite 7 Announcement](https://vite.dev/blog/announcing-vite7)
- [Vite Migration from v5](https://v6.vite.dev/guide/migration)
- [Vite Migration from v6](https://vite.dev/guide/migration)
- [Tailwind CSS Upgrade Guide](https://tailwindcss.com/docs/upgrade-guide)

### Community / Discussion
- [FastAPI Discussion #9587 -- python-jose deprecation](https://github.com/fastapi/fastapi/discussions/9587)
- [pydantic-settings GitHub Releases](https://github.com/pydantic/pydantic-settings/releases)
- [asyncpg GitHub Releases](https://github.com/MagicStack/asyncpg/releases)
