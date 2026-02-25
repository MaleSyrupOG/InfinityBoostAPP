# Technology Stack

**Analysis Date:** 2024-05-24

## Languages

**Primary:**
- TypeScript 5.9 - Frontend UI, components, and API client
- Python 3 - Backend API and Discord Bot

**Secondary:**
- HTML/CSS (Tailwind) - Frontend styling
- SQL - Database migrations (via Alembic)

## Runtime

**Environment:**
- Node.js (Frontend build/dev)
- Python (Backend/Bot runtime)
- Docker (Containerization)

**Package Manager:**
- npm (Frontend) - Lockfile: present (`package-lock.json`)
- pip (Backend/Bot) - Lockfile: none (uses `requirements.txt`)

## Frameworks

**Core:**
- React 19.2.4 - Frontend UI library
- FastAPI 0.128.0 - Backend API framework
- discord.py 2.6.4 - Discord bot framework

**Testing:**
- Playwright 1.58.1 - Frontend E2E testing
- pytest 8.0+ / pytest-asyncio - Backend unit/integration testing

**Build/Dev:**
- Vite 5.0.8 - Frontend build tool and dev server
- Tailwind CSS 3.4.0 - Utility-first CSS framework
- Alembic 1.18.3 - Database migration tool

## Key Dependencies

**Critical:**
- `@tanstack/react-query` 5.90.20 - Frontend data fetching and state management
- `react-router` 7.13.0 - Frontend routing
- `sqlalchemy[asyncio]` 2.0.46 - Backend ORM
- `asyncpg` 0.31.0 - Backend PostgreSQL driver
- `pydantic` 2.12.5 - Backend data validation and settings management

**Infrastructure:**
- `redis` 5.2.1 - Backend caching and temporary data storage
- `pywebpush` 2.2.0 - Backend WebPush notifications

## Configuration

**Environment:**
- Environment variables via `.env` files (e.g., `.env.example` provided for frontend and backend)
- Pydantic Settings (`app/config.py` in backend) used for type-safe environment configuration

**Build:**
- `vite.config.ts`, `tsconfig.json`, `tailwind.config.js`, `postcss.config.js` (Frontend)
- `pyproject.toml` (Backend - primarily for pytest configuration)

## Platform Requirements

**Development:**
- Docker and Docker Compose (recommended for running PostgreSQL and Redis)
- Node.js for frontend development
- Python 3.10+ for backend/bot development

**Production:**
- Dockerized deployment (Dockerfile provided for frontend, backend, bot, and postgres)

---

*Stack analysis: 2024-05-24*
