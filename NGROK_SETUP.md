# ngrok Setup Guide

## Static Domain (Permanent)

```
https://worthy-civet-scarcely.ngrok-free.app
```

## Quick Start (After PC Restart)

### Step 1: Start Docker containers
```bash
docker compose up -d
```

### Step 2: Start ngrok with static domain
```bash
ngrok http --domain=worthy-civet-scarcely.ngrok-free.app 3000
```

That's it! The app is now accessible at your permanent URL.

---

## Discord Redirect URI (ONE TIME SETUP)

Add this to [Discord Developer Portal](https://discord.com/developers/applications) > OAuth2 > Redirects:

```
https://worthy-civet-scarcely.ngrok-free.app/auth/callback
```

---

## What's Configured

- **NGROK_DOMAIN** in `.env`: `worthy-civet-scarcely.ngrok-free.app`
- **Backend CORS**: Allows any `*.ngrok-free.app` subdomain
- **Frontend**: Uses dynamic `window.location.origin` for redirects
- **Vite proxy**: Routes `/api` to backend automatically
