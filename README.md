# Infinity Boost

**Entorno local aislado** · [Guía de arranque y pruebas](local/README.md).
En el equipo Windows ya preparado, abre `Iniciar-local.cmd` para iniciar la copia de desarrollo.

A complete Point of Sale system for World of Warcraft boosting services with Discord bot integration and a modern web application. All payments are tracked in WoW gold only (in-game currency).

**Live:** [infinityboost.me](https://infinityboost.me)

## Features

### Core System
- **Discord Bot**: Full-featured bot with 20+ slash commands for ordering, tracking, and management
- **Web Application**: Modern React PWA with Midnight expansion theme
- **Real-time Sync**: WebSocket notifications between Discord and webapp
- **Discord OAuth**: Login with Discord, role-based access control
- **Push Notifications**: Browser push notifications for order updates
- **Mobile PWA**: Install as app on iOS/Android with offline support

### Customer Features
- Browse and order services via Discord or webapp
- Real-time order tracking with live booster updates
- Customer loyalty tiers (Bronze → Diamond) with discounts
- Disputes system with Discord ticket integration
- Order lookup and history
- Review and feedback system with star ratings
- Affiliate balance can be used as order discount

### Booster Features
- Dedicated booster dashboard
- Discord-based rolling system for fair order assignment
- Screenshot uploads for progress proof
- Earnings tracking with secure payment verification
- Rank system (Apprentice → Legend)
- Availability toggle for order notifications

### Advertiser Features
- Advertiser dashboard for booking orders
- Commission on the gold paid in the orders they bring in, from 15% to 32% by tier
- Payment confirmation with secure codes
- Earnings tracking and history

### Admin Features
- Full admin dashboard with 15+ tabs
- Order management and booster assignment
- Rates & Rewards: advertiser rates, loyalty tiers and milestones in one page
- Booster recommendation algorithm with weighted scoring
- Dispute resolution with Discord integration
- Gold receivers: which characters get the gold of the customers, by region and faction
- Revenue and retention analytics
- User management (ban, kick, role changes)
- Audit trail for all admin actions
- Custom webhooks for integrations
- Bulk order import (CSV)
- Service import/export (JSON)

### Operations
- **SLA Monitoring**: Automatic background monitoring every 5 minutes
- **SLA Alerts**: DMs boosters + posts to Discord when orders at risk
- **Dispute Tickets**: Auto-created Discord channels for disputes
- **Booster Scheduling**: Shift management and capacity limits

### Gamification
- Achievement badges for customers
- Daily login rewards with streak bonuses
- Spin the wheel prizes
- Booster leaderboards

### Marketing
- Bundle deals with discount pricing
- Flash sales with countdown timers
- Affiliate program with tiered commissions (5-15%) on the orders that the customers make themselves
- Referral tracking with URL parameters

### Security
- SSL/TLS encryption for all connections
- Secure payment code verification
- Rate limiting and login attempt tracking
- Audit logging for sensitive operations
- GDPR-compliant privacy controls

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
OWNER_DISCORD_ID=your_own_discord_id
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

### 6. The Owner and the First Admins

A new installation has no admin with permissions. The account of `OWNER_DISCORD_ID` is the owner: it has every permission, and it is
the only one that gives them to the other admins. Nobody else can change its roles, its tier or its character, ban it
or delete it.

1. In Discord, turn on **Developer Mode** (User Settings > Advanced), right-click your name and choose **Copy User ID**.
2. Write it in `.env`, as `OWNER_DISCORD_ID=123456789012345678`, and run `docker-compose up -d` again.
3. Sign in on the website with that Discord account. You are an admin, whatever roles you have in the server.
4. To have another admin, give them the role of `ADMIN_ROLE_ID` in your Discord server and ask them to sign in on the website.
5. Open **Admin > Users**, choose them, and mark what they can do in **Admin Permissions**. Until then they can only open the
   panel. Whoever is not the owner reads there and in Discord which permission is missing.

Discord only shows the commands of the admins to the administrators of the server. If you or another admin are not one, allow them in
Server Settings > Integrations. The channels of the tickets are for the role of `ADMIN_ROLE_ID`, which is also the one that they mention,
and for the administrators of the server: without one of the two, the owner does not see them either.

Without `OWNER_DISCORD_ID`, or with something that is not a Discord ID, there is no owner: the website works, the admins keep the
permissions that they have, and the log of the backend says what to write. To change the owner, write another ID and start it again.

## Production Deployment

For production with a custom domain (e.g., using Cloudflare Tunnel):

1. Set production URLs in `.env`:
```env
FRONTEND_URL=https://yourdomain.com
DISCORD_INVITE_URL=https://discord.gg/your-invitation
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
| `/raids` | See the raid runs that come |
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
| `/confirm-payment [code]` | Confirm payment with code |
| `/apply-booster` | Apply to become a booster |

### Advertiser
| Command | Description |
|---------|-------------|
| `/book-order` | Book order for a customer |
| `/my-ad-orders` | View advertiser orders |
| `/ad-earnings` | View advertiser earnings |
| `/hand-over [order]` | The gold that you collect for an order: how much, to whom and until when |
| `/confirm-ad-payment [code]` | Confirm advertiser payment |

### Admin
| Command | Description |
|---------|-------------|
| `/admin orders [status]` | View all orders |
| `/admin assign` | Assign booster to order |
| `/admin confirm` | Confirm payment, with the code that came with the gold |
| `/admin refund` | Give back the gold of a cancelled order |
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
- `OWNER_DISCORD_ID` - Your Discord ID: the only account that gives permissions to the admins (see [The Owner and the First Admins](#6-the-owner-and-the-first-admins))
- `ADMIN_ROLE_ID` - Admin role ID
- `BOOSTER_ROLE_ID` - Booster role ID
- `SECRET_KEY` - JWT secret key
- `BOT_API_KEY` - Bot-to-backend API key
- `DB_PASSWORD` - Database password

### Optional
- `AUDIT_LOG_CHANNEL_ID` - Admin audit logs
- `ORDER_STATUS_CHANNEL_ID` - Live order dashboard
- `RAIDS_CHANNEL_ID` - Channel where each raid run has its message. Without it the runs are only on the website and in `/raids`
- `DISCORD_INVITE_URL` - Invitation to your Discord server, for the website and the bot. Use one that never expires
- `TRANSCRIPT_CHANNEL_ID` - Ticket transcripts
- `WFPAYMENT_CATEGORY_ID` - Payment tickets
- `BOOSTER_APPLICATIONS_CHANNEL_ID` - Application embeds
- `DISPUTE_CATEGORY_ID` - Dispute tickets

## Legal

- [Terms of Service](https://infinityboost.me/terms)
- [Privacy Policy](https://infinityboost.me/privacy)
- [Legal Notice](https://infinityboost.me/legal)

All services are paid with in-game gold only. Infinity Boost is not affiliated with or endorsed by Blizzard Entertainment.

## License

MIT

## Support

Join our Discord: [discord.gg/sNNhdhGRXB](https://discord.gg/sNNhdhGRXB)
