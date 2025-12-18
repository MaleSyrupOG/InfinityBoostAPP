# Infinity Boost

A complete Point of Sale system for World of Warcraft boosting services with Discord bot integration and a modern web application. All payments are tracked in WoW gold only (in-game currency).

## Features

### Core System
- **Discord Bot**: Full-featured bot with slash commands for ordering, tracking, and management
- **Web Application**: Modern React app with Midnight expansion theme
- **Real-time Sync**: WebSocket notifications between Discord and webapp
- **Discord OAuth**: Login with Discord, role-based access control

### Customer Features
- Browse and order services via Discord or webapp
- Real-time order tracking with live booster updates
- Customer loyalty tiers (Bronze → Diamond) with discounts
- Disputes system with Discord ticket integration
- Order favorites and one-click reorder
- Review and feedback system

### Booster Features
- Dedicated booster dashboard
- Order claiming and tracking updates
- Screenshot uploads for progress proof
- Earnings tracking and payout management
- Rank system (Apprentice → Legend)

### Admin Features
- Full admin dashboard with analytics
- Order management and booster assignment
- Booster recommendation algorithm
- Dispute resolution system
- Gift card management
- Revenue and retention analytics

### Gamification
- Achievement badges for customers
- Daily login rewards with streak bonuses
- Spin the wheel prizes
- Booster leaderboards

### Marketing
- Bundle deals
- Flash sales with countdown
- Affiliate program with tiered commissions
- Gift cards / Store credit
- Seasonal events

## Tech Stack

| Layer | Technology |
|-------|------------|
| Backend | Python FastAPI, SQLAlchemy (async) |
| Frontend | React, TypeScript, Tailwind CSS, React Query |
| Database | PostgreSQL |
| Discord Bot | discord.py |
| Real-time | WebSockets |
| Deployment | Docker Compose |

## Quick Start

### 1. Clone and Configure

```bash
git clone https://github.com/MaleSyrupped/InfinityBoostAPP.git
cd InfinityBoostAPP
cp .env.example .env
```

### 2. Set Up Discord Application

1. Go to [Discord Developer Portal](https://discord.com/developers/applications)
2. Create New Application
3. Go to **Bot** section → Create bot → Copy token
4. Go to **OAuth2** → Add redirect: `http://localhost:3000/auth/callback`
5. Go to **OAuth2 > URL Generator**:
   - Scopes: `bot`, `applications.commands`, `identify`, `guilds`
   - Bot Permissions: `Administrator` (or specific permissions)
6. Use generated URL to add bot to your server

### 3. Configure Environment

Edit `.env` with your Discord credentials and channel IDs:

```env
DISCORD_CLIENT_ID=your_client_id
DISCORD_CLIENT_SECRET=your_client_secret
DISCORD_BOT_TOKEN=your_bot_token
DISCORD_GUILD_ID=your_server_id
ORDER_CHANNEL_ID=your_order_channel
TICKET_CATEGORY_ID=your_ticket_category
ADMIN_ROLE_ID=your_admin_role
BOOSTER_ROLE_ID=your_booster_role
SECRET_KEY=generate_a_secure_key
BOT_API_KEY=generate_another_secure_key
DB_PASSWORD=your_database_password
```

### 4. Start Services

```bash
docker-compose up -d
```

### 5. Access

| Service | URL |
|---------|-----|
| Frontend | http://localhost:3000 |
| API | http://localhost:8000 |
| API Docs | http://localhost:8000/docs |

## Production Deployment

For production with a custom domain (e.g., using Cloudflare Tunnel):

1. Set production URLs in `.env`:
```env
FRONTEND_URL=https://yourdomain.com
DISCORD_REDIRECT_URI=https://yourdomain.com/auth/callback
VITE_API_URL=https://api.yourdomain.com
```

2. Update Discord Developer Portal with production redirect URI

3. Configure your tunnel/reverse proxy to route:
   - `yourdomain.com` → `localhost:3000`
   - `api.yourdomain.com` → `localhost:8000`

## Project Structure

```
InfinityBoostAPP/
├── backend/                 # FastAPI backend
│   ├── app/
│   │   ├── models/          # SQLAlchemy models
│   │   ├── schemas/         # Pydantic schemas
│   │   ├── routers/         # API routes
│   │   ├── services/        # Business logic
│   │   └── main.py
│   ├── uploads/             # User uploaded files
│   └── requirements.txt
├── bot/                     # Discord bot
│   ├── cogs/                # Command modules
│   │   ├── orders.py        # Order commands
│   │   ├── admin.py         # Admin commands
│   │   ├── tickets.py       # Ticket/booster commands
│   │   ├── services.py      # Service browsing
│   │   └── applications.py  # Booster applications
│   └── main.py
├── frontend/                # React application
│   ├── src/
│   │   ├── components/      # Reusable components
│   │   ├── pages/           # Page components
│   │   ├── services/        # API client
│   │   └── context/         # React context
│   └── package.json
├── docker-compose.yml
├── .env.example
└── README.md
```

## Discord Commands

### Customer
| Command | Description |
|---------|-------------|
| `/services [category]` | Browse available services |
| `/order` | Create a new order |
| `/quickorder` | Quick order with presets |
| `/mystatus [order]` | Check order status |
| `/myorders` | View order history |
| `/profile` | View loyalty status |
| `/ticket [reason]` | Create support ticket |

### Booster
| Command | Description |
|---------|-------------|
| `/booster available` | Toggle availability |
| `/booster myorders` | View assigned orders |
| `/booster progress` | Update order progress |
| `/booster track` | Update tracking step |
| `/booster earnings` | View earnings stats |
| `/apply-booster` | Apply to become a booster |

### Admin
| Command | Description |
|---------|-------------|
| `/admin orders [status]` | View all orders |
| `/admin assign` | Assign booster to order |
| `/admin confirm` | Confirm payment |
| `/admin complete` | Mark order complete |
| `/admin cancel` | Cancel order |
| `/admin setprice` | Set price for custom order |
| `/admin payout` | Record booster payout |
| `/admin summary` | View statistics summary |
| `/applications` | View booster applications |

## Environment Variables

See `.env.example` for all available configuration options.

### Required
- `DISCORD_CLIENT_ID` - Discord application client ID
- `DISCORD_CLIENT_SECRET` - Discord application client secret
- `DISCORD_BOT_TOKEN` - Discord bot token
- `DISCORD_GUILD_ID` - Your Discord server ID
- `ORDER_CHANNEL_ID` - Channel for order roll embeds
- `TICKET_CATEGORY_ID` - Category for ticket channels
- `ADMIN_ROLE_ID` - Admin role ID
- `BOOSTER_ROLE_ID` - Booster role ID
- `SECRET_KEY` - JWT secret key
- `BOT_API_KEY` - Bot-to-backend API key
- `DB_PASSWORD` - Database password

### Optional
- `AUDIT_LOG_CHANNEL_ID` - Admin audit logs
- `ORDER_STATUS_CHANNEL_ID` - Live order dashboard
- `TRANSCRIPT_CHANNEL_ID` - Ticket transcripts
- `WFPAYMENT_CATEGORY_ID` - Payment tickets
- `BOOSTER_APPLICATIONS_CHANNEL_ID` - Application embeds
- `DISPUTE_CATEGORY_ID` - Dispute tickets

## License

MIT

## Support

Join our Discord: [discord.gg/XEcZ4vSDnq](https://discord.gg/XEcZ4vSDnq)
