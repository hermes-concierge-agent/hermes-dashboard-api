#!/bin/bash
# Start a Cloudflare quick tunnel for Hermes Dashboard API
# This gives you a public HTTPS URL that forwards to localhost:7821

PORT=${PORT:-7821}
echo "Starting Cloudflare tunnel for localhost:$PORT..."
echo "Copy the URL below and set it as NEXT_PUBLIC_API_URL in Vercel"
echo ""
cloudflared tunnel --url "http://localhost:$PORT" 2>&1
