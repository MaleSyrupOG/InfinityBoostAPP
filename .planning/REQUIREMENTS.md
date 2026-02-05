# Requirements: Infinity Boost

**Defined:** 2026-02-03
**Core Value:** Customers can place boosting orders and get matched with qualified boosters who complete the service and get paid -- reliably, with full visibility for admins.

## v1 Requirements

Requirements for this milestone. Each maps to roadmap phases.

### Infrastructure

- [x] **INFRA-01**: Backend production Docker command runs without `--reload` flag
- [x] **INFRA-02**: Docker Compose file removes deprecated `version` key
- [x] **INFRA-03**: Python base Docker image upgraded from 3.11 to 3.12+
- [x] **INFRA-04**: Health endpoint verifies database connectivity and returns service status
- [x] **INFRA-05**: Backend gracefully shuts down background tasks (SLA monitor) and drains active connections on SIGTERM
- [x] **INFRA-06**: File uploads validated with MIME type checking beyond filename extension

### Error Handling

- [x] **ERRH-01**: All bare `except Exception:` / `except:` handlers in backend replaced with specific exception types and structured logging
- [x] **ERRH-02**: All bare `except Exception:` / `except:` handlers in bot replaced with specific exception types and structured logging
- [x] **ERRH-03**: Empty `pass` exception handlers in database and audit modules replaced with proper error paths
- [x] **ERRH-04**: Enum value conversions fail explicitly with HTTPException listing valid values instead of silently returning None
- [x] **ERRH-05**: Bot aiohttp ClientSession reused via singleton instead of creating per-request
- [x] **ERRH-06**: Rate limiter uses bounded data structure with max size and automatic eviction of expired entries
- [x] **ERRH-07**: Login attempt tracker uses bounded data structure with automatic cleanup of expired lockouts

### Backend Dependencies

- [x] **BDEP-01**: SQLAlchemy upgraded from 2.0.25 to 2.0.46
- [x] **BDEP-02**: asyncpg upgraded from 0.29.0 to 0.31.0
- [x] **BDEP-03**: Alembic upgraded from 1.13.1 to 1.18.3
- [x] **BDEP-04**: discord.py upgraded from 2.3.2 to 2.6.4
- [x] **BDEP-05**: aiohttp upgraded to latest stable
- [x] **BDEP-06**: websockets upgraded to latest stable
- [x] **BDEP-07**: FastAPI upgraded from 0.109.0 to 0.128.0
- [x] **BDEP-08**: Pydantic upgraded from 2.5.3 to 2.12.5
- [x] **BDEP-09**: pydantic-settings upgraded to latest compatible version
- [x] **BDEP-10**: uvicorn upgraded from 0.27.0 to 0.40.0
- [x] **BDEP-11**: httpx upgraded from 0.26.0 to 0.28.1
- [x] **BDEP-12**: python-jose replaced with PyJWT 2.11.0
- [x] **BDEP-13**: aiofiles upgraded to latest stable
- [x] **BDEP-14**: pywebpush upgraded to latest stable
- [x] **BDEP-15**: python-multipart upgraded to latest stable

### Frontend Dependencies

- [x] **FDEP-01**: @tanstack/react-query upgraded to latest v5
- [x] **FDEP-02**: TypeScript upgraded to latest stable
- [x] **FDEP-03**: @vitejs/plugin-react upgraded to latest compatible with Vite 5
- [x] **FDEP-04**: axios upgraded to latest stable
- [x] **FDEP-05**: autoprefixer and postcss upgraded to latest stable
- [x] **FDEP-06**: React upgraded from 18.2.0 to 19.x (with react-dom)
- [x] **FDEP-07**: @types/react and @types/react-dom upgraded to match React 19
- [x] **FDEP-08**: react-router-dom upgraded to latest (v7 or react-router)
- [x] **FDEP-09**: react-helmet-async verified compatible with React 19 (or replaced)

### Code Quality

- [x] **QUAL-01**: AdminDashboard.tsx split into separate tab components with shared state management
- [x] **QUAL-02**: api.ts split into domain-specific API modules (orders, users, admin, services, payments, etc.)
- [x] **QUAL-03**: Test infrastructure set up with pytest-asyncio, test database, and fixtures
- [x] **QUAL-04**: Auth flow tests: Discord OAuth exchange, JWT creation/validation, role-based access control
- [x] **QUAL-05**: Payment flow tests: payment confirmation, payout calculation, double-payment prevention
- [x] **QUAL-06**: Order lifecycle tests: creation, status transitions, assignment, completion, cancellation
- [x] **QUAL-07**: SLA monitoring tests: breach detection, alert dispatch, threshold configuration

### Multi-Booster Orders

- [x] **MBOOST-01**: OrderBooster junction table with role (lead/member), status (invited/accepted/declined), and payout tracking
- [x] **MBOOST-02**: Service model includes `required_boosters` field derived from service type and options (dungeons=4, PvP 3v3=2, others=1)
- [x] **MBOOST-03**: Order tracks group assembly state: assembling (waiting for full group) -> ready (all slots filled) -> in_progress -> completed
- [x] **MBOOST-04**: Lead booster (roll winner) can view available boosters and send invitations from the order ticket
- [x] **MBOOST-05**: Invited boosters can accept or decline invitations
- [x] **MBOOST-06**: Lead booster can replace declined/non-responsive boosters with new invitations
- [x] **MBOOST-07**: Order cannot transition to in_progress until all required booster slots are filled
- [x] **MBOOST-08**: Discord ticket displays group composition with current members and open slots
- [x] **MBOOST-09**: Discord bot sends DM notifications to invited boosters with accept/decline buttons
- [x] **MBOOST-10**: Payout for group orders is calculated as equal split across all accepted boosters
- [x] **MBOOST-11**: Admin dashboard displays all group members and individual payout amounts per order
- [x] **MBOOST-12**: Existing single-booster orders (leveling, achievements, PvP 2v2) continue to work unchanged
- [x] **MBOOST-13**: Frontend order detail page shows group composition for multi-booster orders

## v2 Requirements

Deferred to future release. Tracked but not in current roadmap.

### Dependency Upgrades

- **FDEP-V2-01**: Vite upgraded from 5.x to 7.x (highest risk, requires build config migration)
- **FDEP-V2-02**: Tailwind CSS upgraded from 3.x to 4.x (custom theme migration required)

### Multi-Booster Extensions

- **MBOOST-V2-01**: Raid multi-booster automation (10/20/25 player groups, admin-coordinated currently)
- **MBOOST-V2-02**: Booster performance ratings influencing invitation priority
- **MBOOST-V2-03**: Auto-suggestion of available boosters based on online status and skill level

### Platform Improvements

- **PLAT-V2-01**: Redis-backed rate limiting and session storage for horizontal scaling
- **PLAT-V2-02**: CI/CD pipeline for automated testing and deployment
- **PLAT-V2-03**: Centralized error tracking (Sentry or equivalent)
- **PLAT-V2-04**: JWT migration from localStorage to httpOnly cookies
- **PLAT-V2-05**: Frontend linting/formatting (ESLint, Prettier)
- **PLAT-V2-06**: nginx replacing `serve` for static file serving in frontend container

## Out of Scope

| Feature | Reason |
|---------|--------|
| Mobile app | Web-first, Discord covers mobile use case |
| OAuth beyond Discord | All users are Discord users by nature of the service |
| Real-money payments | Platform uses in-game gold; real money would require legal compliance |
| Kubernetes / cloud migration | VPS with Docker Compose is sufficient at current scale |
| Frontend SSR / Next.js | SPA architecture is working; no SEO requirements for a boosting platform |
| Automated booster matching / AI | Manual roll + recruitment is the desired flow |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| INFRA-01 | Phase 1 | Complete |
| INFRA-02 | Phase 1 | Complete |
| INFRA-03 | Phase 1 | Complete |
| INFRA-04 | Phase 1 | Complete |
| INFRA-05 | Phase 1 | Complete |
| INFRA-06 | Phase 1 | Complete |
| ERRH-01 | Phase 2 | Complete |
| ERRH-02 | Phase 2 | Complete |
| ERRH-03 | Phase 2 | Complete |
| ERRH-04 | Phase 2 | Complete |
| ERRH-05 | Phase 2 | Complete |
| ERRH-06 | Phase 2 | Complete |
| ERRH-07 | Phase 2 | Complete |
| BDEP-01 | Phase 3 | Complete |
| BDEP-02 | Phase 3 | Complete |
| BDEP-03 | Phase 3 | Complete |
| BDEP-04 | Phase 3 | Complete |
| BDEP-05 | Phase 3 | Complete |
| BDEP-06 | Phase 3 | Complete |
| BDEP-07 | Phase 4 | Complete |
| BDEP-08 | Phase 4 | Complete |
| BDEP-09 | Phase 4 | Complete |
| BDEP-10 | Phase 4 | Complete |
| BDEP-11 | Phase 4 | Complete |
| BDEP-12 | Phase 4 | Complete |
| BDEP-13 | Phase 4 | Complete |
| BDEP-14 | Phase 4 | Complete |
| BDEP-15 | Phase 4 | Complete |
| FDEP-01 | Phase 5 | Complete |
| FDEP-02 | Phase 5 | Complete |
| FDEP-03 | Phase 5 | Complete |
| FDEP-04 | Phase 5 | Complete |
| FDEP-05 | Phase 5 | Complete |
| FDEP-06 | Phase 6 | Complete |
| FDEP-07 | Phase 6 | Complete |
| FDEP-08 | Phase 6 | Complete |
| FDEP-09 | Phase 6 | Complete |
| QUAL-01 | Phase 7 | Complete |
| QUAL-02 | Phase 7 | Complete |
| QUAL-03 | Phase 7 | Complete |
| QUAL-04 | Phase 7 | Complete |
| QUAL-05 | Phase 7 | Complete |
| QUAL-06 | Phase 7 | Complete |
| QUAL-07 | Phase 7 | Complete |
| MBOOST-01 | Phase 8 | Complete |
| MBOOST-02 | Phase 8 | Complete |
| MBOOST-03 | Phase 8 | Complete |
| MBOOST-04 | Phase 9 | Complete |
| MBOOST-05 | Phase 9 | Complete |
| MBOOST-06 | Phase 9 | Complete |
| MBOOST-07 | Phase 9 | Complete |
| MBOOST-08 | Phase 9 | Complete |
| MBOOST-09 | Phase 9 | Complete |
| MBOOST-10 | Phase 10 | Complete |
| MBOOST-11 | Phase 10 | Complete |
| MBOOST-12 | Phase 10 | Complete |
| MBOOST-13 | Phase 10 | Complete |

**Coverage:**
- v1 requirements: 57 total
- Mapped to phases: 57
- Unmapped: 0

---
*Requirements defined: 2026-02-03*
*Last updated: 2026-02-05 after Phase 10 completion — all v1 requirements complete*
