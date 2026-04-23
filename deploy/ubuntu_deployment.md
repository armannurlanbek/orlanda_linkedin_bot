# Ubuntu Deployment Runbook

## 1. Prepare Ubuntu host
- `sudo apt update && sudo apt upgrade -y`
- `sudo apt install -y docker.io docker-compose-plugin`
- `sudo systemctl enable --now docker`
- Optional non-root Docker:
  - `sudo usermod -aG docker $USER`
  - relogin

## 2. Prepare application files
- Create app directory:
  - `sudo mkdir -p /opt/roman-rag && sudo chown -R $USER:$USER /opt/roman-rag`
- Copy/clone repository into `/opt/roman-rag`
- Create `/opt/roman-rag/.env.prod` with:
  - `POSTGRES_DB`
  - `POSTGRES_USER`
  - `POSTGRES_PASSWORD`
  - `OPENAI_API_KEY`
  - `OPENAI_MODEL=gpt-5`
  - `EMBEDDING_MODEL=text-embedding-3-small`
  - `API_BEARER_TOKENS`
  - `RATE_LIMIT_PER_MINUTE=20`
  - `DEFAULT_RETRIEVAL_K=5`
  - `MAX_RETRIEVAL_K=7`
  - `SCRAPE_CACHE_TTL_HOURS=24`
  - `INPUT_TOKEN_PRICE_PER_1M`
  - `OUTPUT_TOKEN_PRICE_PER_1M`

## 3. Start services
- `cd /opt/roman-rag`
- `docker compose -f deploy/docker-compose.prod.yml --env-file .env.prod up -d --build`

## 4. Run migrations
- `docker compose -f deploy/docker-compose.prod.yml --env-file .env.prod run --rm api alembic upgrade head`

## 5. Verify
- `docker compose -f deploy/docker-compose.prod.yml ps`
- `docker compose -f deploy/docker-compose.prod.yml logs -f api`
- `curl http://localhost:8000/health`

## 6. Security basics
- Keep Postgres private (no host port mapping in production compose).
- Use reverse proxy + TLS (Caddy or Nginx) in front of API.
- Rotate bearer tokens if leaked.
- Restrict firewall to `22`, `80`, `443`.

## 7. Backups
- Daily backup command example:
  - `docker exec roman_rag_postgres pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" > /opt/backups/rag_db_$(date +%F).sql`
- Store backups off-host.
