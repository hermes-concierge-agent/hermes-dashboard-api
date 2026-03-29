#!/bin/bash
# Hermes Dashboard - Start API + Cloudflare Tunnel
# Usage: ~/hermes-dashboard-api/hermes-tunnel.sh

set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Kill existing instances
pkill -f "python main.py" 2>/dev/null || true
pkill -f "cloudflared tunnel" 2>/dev/null || true
sleep 1

# Start API
source venv/bin/activate
nohup python main.py > /tmp/hermes-api.log 2>&1 &
API_PID=$!
echo "✓ API started (PID $API_PID)"
sleep 2

# Start Cloudflare tunnel
nohup cloudflared tunnel --url http://localhost:7821 > /tmp/hermes-tunnel.log 2>&1 &
TUNNEL_PID=$!
echo "✓ Tunnel starting... (PID $TUNNEL_PID)"
sleep 8

# Extract URL
TUNNEL_URL=$(grep -o 'https://[a-zA-Z0-9-]*\.trycloudflare\.com' /tmp/hermes-tunnel.log | head -1)

if [ -z "$TUNNEL_URL" ]; then
  echo "⚠ Could not detect tunnel URL. Check /tmp/hermes-tunnel.log"
else
  echo ""
  echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
  echo "  Hermes Dashboard API is live!"
  echo ""
  echo "  Tunnel URL: $TUNNEL_URL"
  echo ""
  echo "  → Open: https://hermes-dashboard-seven.vercel.app/login"
  echo "  → Click 'Advanced' and paste the URL above"
  echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
  echo ""
  # Send to Telegram via hermes if available
  echo "$TUNNEL_URL" > /tmp/hermes-tunnel-url.txt
fi
