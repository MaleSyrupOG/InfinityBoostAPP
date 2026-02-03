# Technology Stack

**Analysis Date:** 2026-02-03

## Languages

**Primary:**
- Python 3.x - Backend API and Discord bot
- TypeScript 5.9.3 - Frontend React application
- JavaScript - Build tooling and dependencies

**Secondary:**
- SQL - PostgreSQL database queries and Alembic migrations

## Runtime

**Environment:**
- Python 3.x (backend and bot via Docker)
- Node.js (frontend via npm)

**Package Manager:**
- pip - Python dependencies
- npm - JavaScript/TypeScript dependencies
- Lockfile: `package-lock.json` present

## Frameworks

**Core:**
- FastAPI 0.109.0 - REST API backend
- React 18.2.0 - Frontend UI framework
- discord.py 2.3.2 - Discord bot framework

**UI & Styling:**
- Tailwind CSS 3.4.0 - Utility-first CSS framework
- React Router DOM 6.21.0 - Client-side routing
- React Helmet Async 2.0.5 - Document head management

**State Management & Data Fetching:**
- TanStack React Query 5.14.0 - Server state management and caching
- Axios 1.6.2 - HTTP client for API requests
- Context API (React) - Component-level state via `react/context`

**Testing:**
- Not detected in package.json

**Build/Dev:**
- Vite 5.0.8 - Frontend build tool and dev server
- TypeScript 5.9.3 - Type checking and compilation
- Autoprefixer 10.4.16 - CSS vendor prefixing
- PostCSS 8.4.32 - CSS transformation
- @vitejs/plugin-react 4.2.1 - React JSX support for Vite

**Database & ORM:**
- SQLAlchemy 2.0.25 (async) - Python ORM
- Alembic 1.13.1 - Database schema migrations
- asyncpg 0.29.0 - PostgreSQL async driver

## Key Dependencies

**Critical:**
- fastapi 0.109.0 - Core API framework
- uvicorn[standard] 0.27.0 - ASGI server for FastAPI
- sqlalchemy[asyncio] 2.0.25 - Async database ORM
- discord.py 2.3.2 - Discord bot framework with slash command support
- pydantic 2.5.3 - Data validation using Python type hints
- pydantic-settings 2.1.0 - Environment configuration management

**Infrastructure & Communication:**
- asyncpg 0.29.0 - High-performance async PostgreSQL driver
- httpx 0.26.0 - Async HTTP client for Discord OAuth and webhooks
- aiohttp 3.9.1 - Async HTTP client/server for bot webhook server
- websockets 12.0 - WebSocket support for real-time updates
- aiofiles 23.2.1 - Async file operations for uploads
- python-multipart 0.0.6 - Multipart form data parsing

**Security & Authentication:**
- python-jose[cryptography] 3.3.0 - JWT token creation and validation
- python-dotenv 1.0.0 - Environment variable loading

**Notifications:**
- pywebpush 1.14.0 - Web Push Protocol for browser push notifications (VAPID)

## Configuration

**Environment:**
- Loaded from `.env` files (root, `backend/.env`, `bot/.env`, `frontend/.env`)
- Python uses pydantic-settings for config validation at startup
- Frontend uses Vite environment variables (VITE_* prefix)

**Key Configs:**
- Database connection string with SSL support: `DATABASE_URL`
- Discord OAuth credentials: `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`, `DISCORD_BOT_TOKEN`
- JWT secrets: `SECRET_KEY` (required for API auth)
- Bot authentication: `BOT_API_KEY` (required for internal bot-to-backend communication)
- Web Push (optional): `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_CLAIMS_EMAIL`
- SMTP (optional): `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `EMAIL_FROM_*`

**Build:**
- Backend: `backend/Dockerfile` with Python 3.x base image, uvicorn entrypoint
- Bot: `bot/Dockerfile` with Python 3.x base image, runs `main.py`
- Frontend: `frontend/Dockerfile` with Node.js base for npm build, Vite production build
- PostgreSQL: `postgres/Dockerfile` with SSL certificate generation

## Database

**Primary:**
- PostgreSQL (latest) with:
  - SSL enabled for secure connections
  - Connection pooling: 50 connections in pool + 20 overflow
  - Connection recycling every 30 minutes
  - Pre-ping verification before reuse
  - Timezone-aware datetime handling via timezone.utc

**Location:** `localhost:5432` (Docker: `db:5432`)

**Schema Management:**
- Alembic migrations in `backend/migrations/` directory
- Models defined with SQLAlchemy ORM in `backend/app/models/`

## Platform Requirements

**Development:**
- Python 3.8+ (for backend and bot)
- Node.js with npm (for frontend)
- Docker and Docker Compose (for containerized development)
- PostgreSQL client tools optional (for CLI management)

**Production:**
- Docker Compose orchestration (all services containerized)
- Deployment targets:
  - Docker containers across all services (db, backend, bot, frontend)
  - Cloudflare Tunnel or reverse proxy for domain routing
  - Static frontend build served via Node.js or reverse proxy

## API Server

**Backend:**
- Host: `0.0.0.0`
- Port: `8000` (exposed)
- ASGI Server: uvicorn with auto-reload in development
- API Docs: Automatic Swagger UI at `/docs` and ReDoc at `/redoc`
- CORS: Configured via CORSMiddleware
- Rate Limiting: 60 requests per minute per IP (via RateLimitMiddleware)
- Security Headers: X-Frame-Options, X-Content-Type-Options, XSS-Protection, HSTS

**Frontend:**
- Host: `0.0.0.0` (in container)
- Port: `3000` (exposed)
- Dev Server: Vite dev server with HMR (hot module replacement)
- Production: Static site (dist folder from Vite build)

## WebSocket

- Port: `8000` (shared with FastAPI backend)
- Protocol: WebSocket via Starlette
- Manager class: `app.websocket.manager` for connection handling
- Real-time updates: Order status changes, notifications, live tracking

## Discord Bot Server

- Internal webhook server for receiving order completion notifications from backend
- Port: `8080` (internal, not exposed)
- HTTP endpoint: `http://bot:8080` (called by backend)
- Authentication: X-Bot-Key header with `BOT_API_KEY` value

---

*Stack analysis: 2026-02-03*
