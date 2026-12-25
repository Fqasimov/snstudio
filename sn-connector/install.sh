#!/usr/bin/env bash
# SN Studio connectors: one-time server setup (Ubuntu 22.04/24.04, run as root).
set -euo pipefail
cd "$(dirname "$0")"

if ! command -v docker >/dev/null; then
  echo "Installing Docker..."
  apt-get update -y && apt-get install -y ca-certificates curl
  curl -fsSL https://get.docker.com | sh
fi

if command -v ufw >/dev/null; then
  ufw allow 22/tcp && ufw allow 80/tcp && ufw allow 443/tcp
  ufw --force enable
fi

if [ ! -f .env ]; then
  cp .env.example .env
  sed -i "s/^MCP_SECRET=.*/MCP_SECRET=$(openssl rand -hex 32)/" .env
  chmod 600 .env
  echo
  echo "Created .env with a random MCP_SECRET. Now fill in DOMAIN, WB_TOKEN and OPENAI_API_KEY:"
  echo "  nano $(pwd)/.env"
  echo "Then run this script again."
  exit 0
fi
chmod 600 .env
set -a; . ./.env; set +a
for v in DOMAIN MCP_SECRET WB_TOKEN OPENAI_API_KEY; do
  if [ -z "${!v:-}" ]; then echo "Fill in $v in .env first."; exit 1; fi
done

docker compose up -d --build
echo
echo "Started. In 1-2 minutes HTTPS will be ready. Connector URLs for ChatGPT:"
echo "  SN Данные: https://${DOMAIN}/data-${MCP_SECRET}/mcp"
echo "  SN Память: https://${DOMAIN}/memory-${MCP_SECRET}/mcp/sn-studio/"
echo "Keep these URLs private: anyone with them can read the data."
echo "Check:  docker compose ps    Logs:  docker compose logs -f refresher"
