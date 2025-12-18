# WoW Boosting POS System

A Point of Sale system for World of Warcraft boosting services with Discord bot integration and web application. Payments are tracked in WoW gold only.

## Features

- **Discord Bot**: Slash commands for browsing services, creating orders, and managing boosts
- **Web Application**: Full-featured React app for ordering and administration
- **Real-time Sync**: WebSocket-based synchronization between bot and webapp
- **Gold Payment Tracking**: Track gold payments across all WoW regions (EU, US, KR, TW)
- **Ticket System**: Automatic ticket creation for orders
- **Admin Dashboard**: Manage orders, users, and view statistics

## Tech Stack

- **Backend**: Python FastAPI with async SQLAlchemy
- **Frontend**: React + TypeScript + Tailwind CSS
- **Database**: PostgreSQL
- **Discord Bot**: discord.py
- **Real-time**: WebSockets

## Quick Start with Docker

1. **Clone and configure**:
   ```bash
   cd WoW_POS
   cp .env.example .env
   ```

2. **Edit `.env`** with your Discord credentials:
   - Create a Discord application at https://discord.com/developers
   - Enable "Bot" and add the bot to your server
   - Copy Client ID, Client Secret, and Bot Token

3. **Start services**:
   ```bash
   docker-compose up -d
   ```

4. **Access**:
   - Frontend: http://localhost:3000
   - API: http://localhost:8000
   - API Docs: http://localhost:8000/docs

## Manual Setup

### Prerequisites
- Python 3.11+
- Node.js 18+
- PostgreSQL 15+

### Backend Setup
```bash
cd backend
python -m venv venv
source venv/bin/activate  # or venv\Scripts\activate on Windows
pip install -r requirements.txt
cp .env.example .env
# Edit .env with your settings
uvicorn app.main:app --reload
```

### Bot Setup
```bash
cd bot
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
# Uses same .env from backend or create separate
python main.py
```

### Frontend Setup
```bash
cd frontend
npm install
cp .env.example .env
# Edit .env with your settings
npm run dev
```

## Discord Bot Commands

### Customer Commands
- `/services` - Browse available services
- `/order` - Create a new order
- `/mystatus [order_number]` - Check order status
- `/myorders` - View order history
- `/goldrates` - View gold exchange rates
- `/ticket` - Create support ticket

### Booster Commands
- `/booster available` - Toggle availability
- `/booster claim <order>` - Claim an order
- `/booster complete <order>` - Mark complete
- `/booster myorders` - View assigned orders

### Admin Commands
- `/admin orders` - View all orders
- `/admin assign <order> <booster>` - Assign booster
- `/admin confirm <order>` - Confirm payment
- `/admin stats` - View statistics
- `/admin cancel <order>` - Cancel order

## Configuration

### Discord Application Setup

1. Go to https://discord.com/developers/applications
2. Create New Application
3. Go to Bot section, create bot, copy token
4. Go to OAuth2 > URL Generator:
   - Scopes: `bot`, `applications.commands`
   - Bot Permissions: `Send Messages`, `Embed Links`, `Manage Channels`, `Create Public Threads`
5. Use generated URL to add bot to your server

### Environment Variables

| Variable | Description |
|----------|-------------|
| `DISCORD_CLIENT_ID` | Discord app client ID |
| `DISCORD_CLIENT_SECRET` | Discord app client secret |
| `DISCORD_BOT_TOKEN` | Bot token |
| `DISCORD_GUILD_ID` | Your Discord server ID |
| `ORDER_CHANNEL_ID` | Channel for new order notifications |
| `TICKET_CATEGORY_ID` | Category for ticket channels |
| `ADMIN_ROLE_ID` | Admin role ID |
| `BOOSTER_ROLE_ID` | Booster role ID |
| `SECRET_KEY` | JWT secret key |
| `DATABASE_URL` | PostgreSQL connection string |

## Project Structure

```
WoW_POS/
├── backend/              # FastAPI backend
│   ├── app/
│   │   ├── models/       # SQLAlchemy models
│   │   ├── schemas/      # Pydantic schemas
│   │   ├── routers/      # API routes
│   │   ├── services/     # Business logic
│   │   └── main.py       # Entry point
│   └── requirements.txt
├── bot/                  # Discord bot
│   ├── cogs/             # Bot command modules
│   └── main.py           # Entry point
├── frontend/             # React app
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── hooks/
│   │   ├── services/     # API client
│   │   └── context/
│   └── package.json
└── docker-compose.yml
```

## API Endpoints

### Authentication
- `POST /auth/discord` - Discord OAuth callback
- `GET /auth/me` - Get current user

### Services
- `GET /services` - List services
- `GET /services/{id}` - Get service details
- `POST /services` - Create service (admin)

### Orders
- `GET /orders` - List orders
- `POST /orders` - Create order
- `GET /orders/lookup/{number}` - Lookup by order number
- `PATCH /orders/{id}` - Update order

### Admin
- `GET /admin/stats` - Dashboard statistics
- `GET /admin/users` - List users
- `POST /admin/transactions` - Record payment

## License

MIT
