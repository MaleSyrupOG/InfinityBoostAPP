# Infinity Boost

A platform for communities that sell World of Warcraft services for in-game gold. A customer orders on the website or in Discord,
boosters roll for the job, and the app follows the order until everybody has been paid. No real money is involved: players trade the
gold inside the game, and the app keeps the accounts.

It is a FastAPI backend, a React website, a Discord bot and an addon for the game, with more than 4,000 tests. If you have one
minute, read the [decisions behind it](#decisions-worth-reading). To see it working, [start the local demo](#the-local-demo), which
needs no Discord account. It is not deployed at the moment.

![Six boosters roll to lead a team of four](docs/images/roll.png)

*A roll for a team of four. The highest one leads it, whether it was made here or in Discord. All the screenshots have invented data.*

## Status

**Works today**

- An order from beginning to end, on the web and in Discord: the price, the payment with a code, the roll, live progress, the
  review, and a refund or a dispute when something goes wrong.
- Orders for a team of up to 40 boosters, with invitations, replacements and equal shares.
- Payouts to boosters and advertisers, each with a code that the person who receives the gold confirms.
- Advertisers who collect the gold of their own customers, with permission: they keep their commission and hand over the rest, and the
  order starts when an admin has it.
- The panels for admins, boosters and advertisers, the API for partners, and the addon.
- Raid runs, from the calendar to the last payout, on the web and in Discord, where each run has a private channel. Customers buy a seat,
  boosters sign up, and the leader chooses who goes, starts the run and says how it went. An admin closes it: what was not delivered goes
  back to each customer, and everybody who finished it is paid in one go. [One test](frontend/local-tests/raid-run.spec.ts) plays a whole run
  with 8 customers and 20 boosters in a browser, and [another one](local/bot_check.py) plays it half on the web and half in Discord.

**On the way**

- The addon in the real game. It sends gold by mail, invites a whole raid and writes to its customers, and all of it is tested against a
  small copy of the game.
- A review of the panels, to take out what is there twice.

## What each person does

**A customer**

- Orders a service, or asks for a custom one. Sales, the loyalty discount and any balance are already in the price that they confirm.
- Reads which character to pay and which code to send with the gold, the same on the order page and in its Discord ticket.
- Follows every stage live, with the booster's screenshots, and leaves a review at the end.

**A booster**

- Rolls for an order with one click on the role they play. The highest roll wins.
- Leads the team when an order needs one: invites the others, sees which roles are missing, and starts.
- Moves the order through its stages, and confirms each payout when the gold arrives.

**An advertiser**

- Books orders for their own customers and earns a commission by tier.
- Collects the gold themselves if an admin lets them, and reads how much to hand over, to whom and until when.
- Takes today's prices into the game as macros for the addon.

**An admin**

- Confirms the gold that arrives, assigns and reassigns boosters, returns gold, resolves disputes, and sees which orders are late.
- Pays boosters and advertisers, one by one or in bulk, and decides which characters receive gold and what each tier earns.
- Manages the catalog, the raid calendar, applications and users, and reads the statistics and the audit log.

**A partner**, another community with an API key, reads the catalog at current prices, creates orders for its customers and checks
their status. Each key has its own permissions, requests per minute and limit of unpaid orders.

**In the game**, the addon imports what the bot exports: the group to invite for an order or a raid run, the messages for its customers and
the prices for the macros. It also takes a list of gold to send, mails it one order at a time, and gives back one code that says what was sent.

<p>
  <img src="docs/images/order.png" width="49%" alt="The page of an order in progress, with its booster, its stages and the gold paid">
  <img src="docs/images/admin.png" width="49%" alt="The orders of the last 30 days in the admin panel">
</p>
<p>
  <img src="docs/images/raids.png" width="49%" alt="The calendar of raid runs, with their dates and prices">
  <img src="docs/images/home.png" width="49%" alt="The home page">
</p>

## How it is built

```mermaid
flowchart LR
    people(["Customers, boosters,<br>advertisers and admins"])
    partners(["Partners"])

    people --> web["Web<br>React"]
    people --> discord["Discord"]
    people --> addon["Addon in the game<br>Lua"]
    discord <--> bot["Bot<br>discord.py"]

    web <-->|"HTTP and WebSocket"| api["API<br>FastAPI"]
    bot <-->|"HTTP, both ways"| api
    partners -->|"API key"| api
    bot -.->|"text to paste"| addon

    api --> db[("PostgreSQL")]
    api --> redis[("Redis")]
    prometheus["Prometheus"] -->|"reads the metrics"| api
    grafana["Grafana"] --> prometheus
```

| Part | Made with |
|------|-----------|
| API, [`backend/`](backend) | Python 3.12, FastAPI 0.135, SQLAlchemy 2.0 (async), Pydantic 2.12, Alembic 1.18 |
| Web, [`frontend/`](frontend) | React 19.2, TypeScript 5.9, Vite 7.3, Tailwind CSS 4.2, TanStack Query 5. It installs as an app (PWA) |
| Bot, [`bot/`](bot) | Python 3.12, discord.py 2.7 |
| Data | PostgreSQL 15, and Redis 7.4 for sessions and cache |
| Addon, [`addon/`](addon) | Lua, for version 12.1.7 of the game. [`scripts/addon_zip.py`](scripts/addon_zip.py) makes its zip. [`companion/`](companion) is a small Windows app, in Python 3.12 or newer, that copies the live orders, to paste them in it |
| Monitoring, [`monitoring/`](monitoring) | Prometheus 3.4, Grafana 11.7 |
| Tests | pytest 9.0, Playwright 1.59, GitHub Actions |

Everything runs with Docker Compose. [`whitelabel/`](whitelabel) adds a copy for another community next to the first one, with
its own brand, database and Discord server, from one configuration file.

### Decisions worth reading

1. **One rule for the web and Discord.** The bot never opens the database: it asks the API, and the routes for the web and for the bot
   call the same functions, such as the ones in [`roll_service.py`](backend/app/services/roll_service.py). Names, colours and icons match
   too, because [a test](bot/tests/test_looks.py) compares the bot's table with the one of the web.

2. **One roll, on both sides at once.** Some boosters roll on the web and others press a button in Discord, in the same round. The API
   keeps the countdown and closes the round even if the bot is off. After each roll the bot receives the whole round, and
   [one function](bot/roll_embed.py) draws the message from it. [A test](frontend/local-tests/roll-sync.spec.ts) follows two browsers
   through a round without reloading either.

3. **Two people at the same time.** Rolling, confirming a payment, assigning a booster or cancelling locks the row of the order in
   PostgreSQL first, and decides with what it reads under the lock. If the answer to a form is lost and the customer presses again, there
   is still one order, because [the page names it](frontend/src/hooks/useOrderId.ts) before sending it.
   [The tests](backend/tests/test_order_asked_twice.py) use real simultaneous connections.

4. **Gold is counted in whole numbers.** Amounts are integers, and the rates of boosters and advertisers are basis points: 65% is 6500.
   Divisions round down and the platform keeps the remainder, so the shares of a team never add up to more than its part. An order keeps
   [the advertiser's rate](backend/app/services/commission_service.py) from the day it was made.

5. **One owner, eight permissions.** An admin can only open the panel until [the owner](backend/app/owner.py) says what else they can do. A
   Discord command asks for the same permission as its page on the web. [A test](backend/tests/test_who_may_act.py) goes through every
   route that needs a session, so a new one cannot be forgotten.

6. **Designed before it is built.** Raid runs have [a design document](docs/superpowers/specs/2026-12-27-runs-de-raid-design.md) (in
   Spanish) with one run told from start to end, its numbers, and what happens when two people act at once. Its main idea is that a seat is
   an ordinary order that belongs to a run, so payments, refunds and reviews are not written twice.

### Tests

Over 2,700 for the API, over 1,000 for the bot and over 800 for the web. The [pipeline](.github/workflows/ci.yml) runs them on every push
and pull request to `main`. To run them yourself on Linux:

```bash
python3 local/manage.py test       # API, with its own temporary PostgreSQL and Redis
python3 local/manage.py test-bot   # bot, without Discord

cd frontend                        # web, in Chromium with a simulated API; needs Node 22
npm ci
npx playwright install chromium
npx playwright test --config playwright.mock.config.ts
```

On Windows, with the demo prepared, the first two are `.\local\windows.ps1 -Action test` and `-Action test-bot` in PowerShell 7.

## Run it

### The local demo

The whole app in its own containers, with invented people and gold. It loads the real bot without signing in to Discord, and only counts
the messages that it would send. The first start needs the Internet to download and build the images.

On **Linux**, with Docker Engine, Compose v2 and Python 3:

```bash
git clone -b codex/entorno-local-aislado https://github.com/MaleSyrupOG/InfinityBoostAPP.git
cd InfinityBoostAPP
python3 local/manage.py up
```

On **Windows**, open `Iniciar-local.cmd`. It uses a WSL 2 distribution called `InfinityBoost-Local`, and
[local/README.md](local/README.md) explains how to prepare it.

Then open <http://127.0.0.1:13000/api/local/profiles> and choose who you are. That page is in Spanish; the app is in English. To see a
roll:

1. As **Cliente**, order *Mythic+ 10 · Local* for 50,000 invented gold.
2. As **Administrador**, open the order and record its payment, with the code that the form shows. The roll opens in a few seconds.
3. As **Booster**, open the order in **Available Orders** and roll. The first roll gives everybody else one minute: use a private window to join as **Booster 2**.
4. The winner accepts the order in **My Orders**.

The demo starts with a raid run that is half full, so everybody has something to do in it. As **Booster**, who leads it, open **Raid Runs** and
answer the three who wait. As **Administrador**, find in its page the payment that somebody says they sent. As **Cliente**, open **Raids** and
buy a seat.

Grafana is at <http://127.0.0.1:13001> and Prometheus at <http://127.0.0.1:19090>. `python3 local/manage.py down` stops everything and keeps
the data. [local/README.md](local/README.md) (in Spanish) continues with a team of four, a whole raid run, a payout and a refund.

### A real installation

You need a Linux server with Docker and Compose v2 (the containers are limited to about 3 GB of memory in total), a domain with HTTPS,
and a Discord server. The API refuses a website on `localhost`: to try the app at home, use the demo.

**1. Discord.** In the [Developer Portal](https://discord.com/developers/applications), create an application with a bot.

- Under **Bot**, turn on the three privileged intents: Presence, Server Members and Message Content.
- Under **OAuth2**, add the redirect `https://yourdomain.com/auth/callback`.
- Invite the bot with the scopes `bot` and `applications.commands`. It creates channels and gives roles, so **Administrator** is the
  simplest permission. Its own role has to be above the booster and advertiser roles.

**2. Settings.** Copy `.env.example` to `.env` in the root of the repository and fill in these. To copy the ID of a server, a channel or a
role, turn on **Developer Mode** in Discord (User Settings > Advanced) and right-click it.

| Variable | Value |
|----------|-------|
| `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`, `DISCORD_BOT_TOKEN` | From the application |
| `DISCORD_GUILD_ID` | Your server |
| `ORDER_CHANNEL_ID`, `TICKET_CATEGORY_ID` | The channel for rolls and the category for tickets |
| `ADMIN_ROLE_ID`, `BOOSTER_ROLE_ID`, `ADVERTISER_ROLE_ID` | The roles in your server |
| `OWNER_DISCORD_ID` | [Your own ID](#the-owner-and-the-first-admins) |
| `SECRET_KEY`, `BOT_API_KEY`, `DB_PASSWORD`, `APP_DB_PASSWORD`, `REDIS_PASSWORD` | A different `openssl rand -hex 32` for each |
| `GRAFANA_ADMIN_PASSWORD` | Another one |
| `FRONTEND_URL`, `DISCORD_REDIRECT_URI` | `https://yourdomain.com` and the redirect from step 1 |
| `VITE_API_URL`, `VITE_WS_URL` | `https://api.yourdomain.com` and `wss://api.yourdomain.com`, in this same file |
| `DISCORD_INVITE_URL` | An invitation to your server that never expires |

The other channels, e-mail and push notifications are optional, and [`.env.example`](.env.example) explains each one. Leave empty the
ones you do not use: the bot does not start with the example text in place of a channel ID.

**3. Start.** PostgreSQL needs a certificate, and the tables are created before the first start:

```bash
mkdir -p postgres/ssl
openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -subj "/CN=db" \
  -keyout postgres/ssl/server.key -out postgres/ssl/server.crt

docker compose build
docker compose up -d --wait db redis
docker compose run --rm --no-deps -v "$PWD/backend/alembic:/app/alembic:ro" \
  -e DATABASE_URL="postgresql+asyncpg://postgres:$(grep '^DB_PASSWORD=' .env | cut -d= -f2-)@db:5432/wow_pos" \
  backend alembic upgrade head
docker compose up -d
```

To update later, pull the new code and repeat the four `docker compose` commands. If the API has more than one proxy
in front, without counting Cloudflare, or a Cloudflare Tunnel that goes to a proxy of this server, write `TRUSTED_PROXY_COUNT` or
`BEHIND_CLOUDFLARE` before that: the next step says how.

**4. Domain.** Every port listens only on the server itself. Point a reverse proxy or a tunnel from `yourdomain.com` to `localhost:3000`
and from `api.yourdomain.com` to `localhost:8000`, with WebSocket. Grafana is at `localhost:3001/grafana/`.

The API limits the requests and the live pages of each address, and reads it in what the proxy adds to `X-Forwarded-For`. A Cloudflare
Tunnel and Caddy add it by themselves; nginx needs `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;`. If there is another proxy
in front of yours that is not Cloudflare, write in `TRUSTED_PROXY_COUNT` how many there are in all, with yours: 2 with a load balancer in
front of nginx. Caddy also needs that one in its `trusted_proxies`, or it drops the address that it wrote. With a Cloudflare Tunnel that goes to
your proxy, and not straight to the API, write `BEHIND_CLOUDFLARE=true`.

The API takes files of up to 10 MB, and refuses anything larger than 11 MB before it reads it. Give the proxy the same limit: nginx takes 1 MB if
nobody says it (`client_max_body_size 11m;`), and Caddy anything (`request_body` with `max_size 11MB`).

Before the first order, create a service in **Catalog > Services**, and write in **Payments > Gold Receivers** which character receives the
gold. An order waits while its region and faction have none.

### The owner and the first admins

A new installation has no admin with permissions. The account of `OWNER_DISCORD_ID` is the owner: it has every permission, and only it can
give them to other admins. Nobody else can change its roles, tier or character, ban it or delete it.

1. In Discord, right-click your name, choose **Copy User ID**, write it in `OWNER_DISCORD_ID` and run `docker compose up -d` again.
2. Sign in on the website with that account. You are an admin, whatever roles you have in the server.
3. To add an admin, give them the role of `ADMIN_ROLE_ID` in your Discord server and ask them to sign in on the website.
4. In **People > Users**, choose them and mark what they can do. Until then they can only open the panel.

Discord only shows `/admin`, `/applications` and `/report` to administrators of the server. For anybody else, allow them in Server
Settings > Integrations. The ticket channels are open to the role of `ADMIN_ROLE_ID` and to administrators of the server: without one of
the two, not even the owner sees them.

Without a valid `OWNER_DISCORD_ID` nobody can give permissions, and the log of the backend says so. To change the owner, write another ID
and run `docker compose up -d` again.

## Discord commands

The main ones. `/help` lists what each person can use, and [docs/discord-bot-commands.md](docs/discord-bot-commands.md) explains them all.

| Who | Commands | What they do |
|-----|----------|--------------|
| Everybody | `/services`, `/raids`, `/order`, `/schedule` | See the prices and the next raid runs, and order now or for a date |
| | `/my-status`, `/my-orders`, `/profile`, `/ticket` | Follow your orders, see your loyalty tier, ask the staff for help |
| | `/apply-booster`, `/apply-advertiser` | Apply to join |
| Boosters | `/booster track`, `/booster progress`, `/booster complete` | Change the stage, post an update with a picture, finish |
| | `/invite`, `/start` | Build the team and start, in the ticket of the order |
| | `/order-export` | Get the group of an order or of a raid run for the addon |
| | `/booster earnings`, `/confirm-payout` | See what you have earned, and say that a payout arrived |
| Advertisers | `/book-order`, `/ad-earnings`, `/macro-export` | Book for a customer, see your commission, get the prices for the addon |
| | `/hand-over`, `/gold-sent` | See what gold you have to hand over, and say what the addon has sent |
| Admins | `/admin orders`, `/admin assign`, `/admin complete`, `/admin cancel` | Manage the orders |
| | `/admin setprice`, `/admin confirm`, `/admin refund`, `/admin arrived` | Set a price, record gold, give it back, write down what arrived by mail |
| | `/payout-export` | Open the payouts of some orders or raid runs and get their list for the addon |

## License

**All rights reserved.** This code can be read, and its local demo run, to evaluate the work of its author. No part of it, the addon and the
white-label parts included, can be used, copied or distributed for anything else without written permission: see [LICENSE](LICENSE).

Infinity Boost is not affiliated with or endorsed by Blizzard Entertainment.
