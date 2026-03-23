#!/bin/bash

# Infinity Boost - Hetzner VPS Deployment Script
# Run this on a fresh Ubuntu 22.04/24.04 VPS
# Usage: curl -sSL https://raw.githubusercontent.com/YOUR_REPO/main/deploy.sh | bash
# Or: wget -qO- https://raw.githubusercontent.com/YOUR_REPO/main/deploy.sh | bash

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo -e "${BLUE}"
echo "╔═══════════════════════════════════════════════════════════╗"
echo "║           Infinity Boost - VPS Deployment Script          ║"
echo "╚═══════════════════════════════════════════════════════════╝"
echo -e "${NC}"

# Check if running as root
if [ "$EUID" -ne 0 ]; then
    echo -e "${RED}Please run as root (use sudo)${NC}"
    exit 1
fi

# Detect OS
if [ -f /etc/os-release ]; then
    . /etc/os-release
    OS=$NAME
    VER=$VERSION_ID
else
    echo -e "${RED}Cannot detect OS${NC}"
    exit 1
fi

echo -e "${GREEN}Detected OS: $OS $VER${NC}"

# ============================================
# STEP 1: System Updates
# ============================================
echo -e "\n${YELLOW}[1/7] Updating system packages...${NC}"
apt update && apt upgrade -y

# ============================================
# STEP 2: Install Dependencies
# ============================================
echo -e "\n${YELLOW}[2/7] Installing dependencies...${NC}"
apt install -y \
    apt-transport-https \
    ca-certificates \
    curl \
    gnupg \
    lsb-release \
    git \
    ufw

# ============================================
# STEP 3: Install Docker
# ============================================
echo -e "\n${YELLOW}[3/7] Installing Docker...${NC}"

# Remove old versions if any
apt remove -y docker docker-engine docker.io containerd runc 2>/dev/null || true

# Add Docker's official GPG key
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg
chmod a+r /etc/apt/keyrings/docker.gpg

# Add the repository to Apt sources
echo \
  "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu \
  $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | \
  tee /etc/apt/sources.list.d/docker.list > /dev/null

apt update
apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

# Start and enable Docker
systemctl start docker
systemctl enable docker

echo -e "${GREEN}Docker installed: $(docker --version)${NC}"

# ============================================
# STEP 4: Clone Repository
# ============================================
echo -e "\n${YELLOW}[4/7] Setting up application...${NC}"

APP_DIR="/opt/infinityboost"

if [ -d "$APP_DIR" ]; then
    echo -e "${YELLOW}Directory $APP_DIR already exists. Updating...${NC}"
    cd "$APP_DIR"
    git pull
else
    echo -e "${BLUE}Enter your Git repository URL:${NC}"
    read -p "Repository URL: " REPO_URL

    if [ -z "$REPO_URL" ]; then
        echo -e "${RED}Repository URL is required${NC}"
        exit 1
    fi

    git clone "$REPO_URL" "$APP_DIR"
    cd "$APP_DIR"
fi

# ============================================
# STEP 5: Configure Environment
# ============================================
echo -e "\n${YELLOW}[5/7] Configuring environment...${NC}"

if [ -f ".env" ]; then
    echo -e "${YELLOW}.env file already exists. Do you want to reconfigure? (y/n)${NC}"
    read -p "Reconfigure: " RECONFIG
    if [ "$RECONFIG" != "y" ]; then
        echo -e "${GREEN}Keeping existing configuration${NC}"
    else
        rm .env
    fi
fi

if [ ! -f ".env" ]; then
    echo -e "${BLUE}Creating .env file...${NC}"
    echo -e "${YELLOW}Please provide the following values:${NC}"

    # Generate secure keys
    SECRET_KEY=$(openssl rand -hex 32)
    BOT_API_KEY=$(openssl rand -hex 32)
    DB_PASSWORD=$(openssl rand -hex 16)

    echo ""
    echo -e "${BLUE}Discord Configuration:${NC}"
    read -p "Discord Client ID: " DISCORD_CLIENT_ID
    read -p "Discord Client Secret: " DISCORD_CLIENT_SECRET
    read -p "Discord Bot Token: " DISCORD_BOT_TOKEN
    read -p "Discord Guild ID: " DISCORD_GUILD_ID

    echo ""
    echo -e "${BLUE}Domain Configuration:${NC}"
    read -p "Your domain (e.g., infinityboost.me): " DOMAIN

    echo ""
    echo -e "${BLUE}Email Configuration (optional, press Enter to skip):${NC}"
    read -p "SMTP Host (e.g., smtp.gmail.com): " SMTP_HOST
    read -p "SMTP Port (e.g., 587): " SMTP_PORT
    read -p "SMTP User: " SMTP_USER
    read -p "SMTP Password: " SMTP_PASSWORD
    read -p "From Email: " FROM_EMAIL

    # Generate VAPID keys for push notifications
    echo -e "${YELLOW}Generating VAPID keys for push notifications...${NC}"

    APP_DB_PASSWORD=$(openssl rand -hex 16)
    REDIS_PASSWORD=$(openssl rand -hex 16)

    cat > .env << EOF
# Database (postgres superuser — used only for migrations)
DB_PASSWORD=${DB_PASSWORD}
# App user (least-privilege — used by backend/bot at runtime)
APP_DB_PASSWORD=${APP_DB_PASSWORD}

# Redis
REDIS_PASSWORD=${REDIS_PASSWORD}

# Security
SECRET_KEY=${SECRET_KEY}
BOT_API_KEY=${BOT_API_KEY}

# Discord
DISCORD_CLIENT_ID=${DISCORD_CLIENT_ID}
DISCORD_CLIENT_SECRET=${DISCORD_CLIENT_SECRET}
DISCORD_BOT_TOKEN=${DISCORD_BOT_TOKEN}
DISCORD_GUILD_ID=${DISCORD_GUILD_ID}
DISCORD_REDIRECT_URI=https://${DOMAIN}/auth/callback

# URLs
FRONTEND_URL=https://${DOMAIN}
VITE_API_URL=https://api.${DOMAIN}
VITE_WS_URL=wss://api.${DOMAIN}
VITE_DISCORD_CLIENT_ID=${DISCORD_CLIENT_ID}
VITE_DISCORD_REDIRECT_URI=https://${DOMAIN}/auth/callback

# Email (optional)
SMTP_HOST=${SMTP_HOST:-}
SMTP_PORT=${SMTP_PORT:-587}
SMTP_USER=${SMTP_USER:-}
SMTP_PASSWORD=${SMTP_PASSWORD:-}
EMAIL_FROM_ADDRESS=${FROM_EMAIL:-noreply@${DOMAIN}}
EMAIL_FROM_NAME=Infinity Boost

# Push Notifications - Generate with: npx web-push generate-vapid-keys
VAPID_PUBLIC_KEY=
VAPID_PRIVATE_KEY=
VAPID_CLAIMS_EMAIL=mailto:${FROM_EMAIL:-admin@${DOMAIN}}

# Environment
NODE_ENV=production
EOF

    echo -e "${GREEN}.env file created${NC}"
    echo -e "${YELLOW}NOTE: You need to generate VAPID keys and add them to .env${NC}"
    echo -e "${YELLOW}Run: npx web-push generate-vapid-keys${NC}"
fi

# ============================================
# STEP 6: Configure Firewall
# ============================================
echo -e "\n${YELLOW}[6/7] Configuring firewall...${NC}"

ufw --force reset
ufw default deny incoming
ufw default allow outgoing
ufw allow ssh
ufw allow http
ufw allow https
ufw --force enable

echo -e "${GREEN}Firewall configured${NC}"

# ============================================
# STEP 7: Start Application
# ============================================
echo -e "\n${YELLOW}[7/7] Starting application...${NC}"

cd "$APP_DIR"

# Build and start containers
docker compose down 2>/dev/null || true
docker compose build --no-cache
docker compose up -d

# Wait for services to start
echo -e "${YELLOW}Waiting for services to start...${NC}"
sleep 10

# Check status
docker compose ps

# ============================================
# CLOUDFLARE TUNNEL SETUP
# ============================================
echo -e "\n${BLUE}"
echo "╔═══════════════════════════════════════════════════════════╗"
echo "║              Cloudflare Tunnel Setup                      ║"
echo "╚═══════════════════════════════════════════════════════════╝"
echo -e "${NC}"

echo -e "${YELLOW}To expose your application via Cloudflare Tunnel:${NC}"
echo ""
echo "1. Install cloudflared:"
echo -e "   ${GREEN}curl -L --output cloudflared.deb https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb${NC}"
echo -e "   ${GREEN}dpkg -i cloudflared.deb${NC}"
echo ""
echo "2. Authenticate with Cloudflare:"
echo -e "   ${GREEN}cloudflared tunnel login${NC}"
echo ""
echo "3. Create a tunnel:"
echo -e "   ${GREEN}cloudflared tunnel create infinityboost${NC}"
echo ""
echo "4. Create config file /root/.cloudflared/config.yml:"
echo -e "${GREEN}"
cat << 'CFCONFIG'
tunnel: YOUR_TUNNEL_ID
credentials-file: /root/.cloudflared/YOUR_TUNNEL_ID.json

ingress:
  - hostname: YOUR_DOMAIN
    service: http://localhost:3000
  - hostname: YOUR_DOMAIN
    path: /api
    service: http://localhost:8000
  - service: http_status:404
CFCONFIG
echo -e "${NC}"
echo ""
echo "5. Route DNS:"
echo -e "   ${GREEN}cloudflared tunnel route dns infinityboost YOUR_DOMAIN${NC}"
echo ""
echo "6. Install as service:"
echo -e "   ${GREEN}cloudflared service install${NC}"
echo -e "   ${GREEN}systemctl start cloudflared${NC}"
echo -e "   ${GREEN}systemctl enable cloudflared${NC}"

# ============================================
# COMPLETION
# ============================================
echo -e "\n${GREEN}"
echo "╔═══════════════════════════════════════════════════════════╗"
echo "║              Deployment Complete!                         ║"
echo "╚═══════════════════════════════════════════════════════════╝"
echo -e "${NC}"

echo -e "${YELLOW}Application Status:${NC}"
docker compose ps

echo ""
echo -e "${YELLOW}Useful Commands:${NC}"
echo "  View logs:        docker compose logs -f"
echo "  Restart:          docker compose restart"
echo "  Stop:             docker compose down"
echo "  Update:           git pull && docker compose up -d --build"
echo ""
echo -e "${YELLOW}Application Directory:${NC} $APP_DIR"
echo ""
echo -e "${RED}IMPORTANT:${NC}"
echo "1. Configure Cloudflare Tunnel (see instructions above)"
echo "2. Generate VAPID keys: npx web-push generate-vapid-keys"
echo "3. Add VAPID keys to .env file"
echo "4. Restart: docker compose restart"
echo ""
echo -e "${GREEN}Thank you for using Infinity Boost!${NC}"
