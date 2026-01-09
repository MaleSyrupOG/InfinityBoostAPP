#!/bin/bash

# Infinity Boost - Cloudflare Tunnel Setup Script
# Run after deploy.sh completes

set -e

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

echo -e "${BLUE}"
echo "╔═══════════════════════════════════════════════════════════╗"
echo "║         Cloudflare Tunnel Setup Script                    ║"
echo "╚═══════════════════════════════════════════════════════════╝"
echo -e "${NC}"

# Check if running as root
if [ "$EUID" -ne 0 ]; then
    echo -e "${RED}Please run as root (use sudo)${NC}"
    exit 1
fi

# ============================================
# STEP 1: Install cloudflared
# ============================================
echo -e "\n${YELLOW}[1/5] Installing cloudflared...${NC}"

if command -v cloudflared &> /dev/null; then
    echo -e "${GREEN}cloudflared already installed: $(cloudflared --version)${NC}"
else
    curl -L --output /tmp/cloudflared.deb https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb
    dpkg -i /tmp/cloudflared.deb
    rm /tmp/cloudflared.deb
    echo -e "${GREEN}cloudflared installed: $(cloudflared --version)${NC}"
fi

# ============================================
# STEP 2: Authenticate
# ============================================
echo -e "\n${YELLOW}[2/5] Authenticating with Cloudflare...${NC}"
echo -e "${BLUE}A browser window will open. Log in to your Cloudflare account and authorize.${NC}"
echo -e "${YELLOW}Press Enter to continue...${NC}"
read

cloudflared tunnel login

# ============================================
# STEP 3: Create Tunnel
# ============================================
echo -e "\n${YELLOW}[3/5] Creating tunnel...${NC}"

read -p "Enter tunnel name (e.g., infinityboost): " TUNNEL_NAME
TUNNEL_NAME=${TUNNEL_NAME:-infinityboost}

# Check if tunnel already exists
if cloudflared tunnel list | grep -q "$TUNNEL_NAME"; then
    echo -e "${YELLOW}Tunnel '$TUNNEL_NAME' already exists${NC}"
    TUNNEL_ID=$(cloudflared tunnel list | grep "$TUNNEL_NAME" | awk '{print $1}')
else
    cloudflared tunnel create "$TUNNEL_NAME"
    TUNNEL_ID=$(cloudflared tunnel list | grep "$TUNNEL_NAME" | awk '{print $1}')
fi

echo -e "${GREEN}Tunnel ID: $TUNNEL_ID${NC}"

# ============================================
# STEP 4: Create Config
# ============================================
echo -e "\n${YELLOW}[4/5] Creating tunnel configuration...${NC}"

read -p "Enter your domain (e.g., infinityboost.me): " DOMAIN

CREDENTIALS_FILE=$(find /root/.cloudflared -name "*.json" | head -1)

mkdir -p /root/.cloudflared

cat > /root/.cloudflared/config.yml << EOF
tunnel: ${TUNNEL_ID}
credentials-file: ${CREDENTIALS_FILE}

ingress:
  # API routes - must come before frontend
  - hostname: ${DOMAIN}
    path: /api/*
    service: http://localhost:8000

  # WebSocket for real-time updates
  - hostname: ${DOMAIN}
    path: /ws/*
    service: http://localhost:8000

  # Frontend (React app)
  - hostname: ${DOMAIN}
    service: http://localhost:3000

  # Catch-all
  - service: http_status:404
EOF

echo -e "${GREEN}Config created at /root/.cloudflared/config.yml${NC}"
cat /root/.cloudflared/config.yml

# ============================================
# STEP 5: Route DNS & Install Service
# ============================================
echo -e "\n${YELLOW}[5/5] Setting up DNS and service...${NC}"

echo -e "${BLUE}Routing DNS for ${DOMAIN}...${NC}"
cloudflared tunnel route dns "$TUNNEL_NAME" "$DOMAIN" || echo -e "${YELLOW}DNS route may already exist${NC}"

echo -e "${BLUE}Installing cloudflared as system service...${NC}"
cloudflared service install 2>/dev/null || echo -e "${YELLOW}Service may already be installed${NC}"

systemctl start cloudflared
systemctl enable cloudflared

# ============================================
# COMPLETION
# ============================================
echo -e "\n${GREEN}"
echo "╔═══════════════════════════════════════════════════════════╗"
echo "║         Cloudflare Tunnel Setup Complete!                 ║"
echo "╚═══════════════════════════════════════════════════════════╝"
echo -e "${NC}"

echo -e "${YELLOW}Tunnel Status:${NC}"
systemctl status cloudflared --no-pager

echo ""
echo -e "${YELLOW}Useful Commands:${NC}"
echo "  Check status:     systemctl status cloudflared"
echo "  View logs:        journalctl -u cloudflared -f"
echo "  Restart:          systemctl restart cloudflared"
echo "  List tunnels:     cloudflared tunnel list"
echo ""
echo -e "${GREEN}Your site should now be accessible at: https://${DOMAIN}${NC}"
