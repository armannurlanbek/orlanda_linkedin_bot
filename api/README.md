# Roman Style RAG API

## Local run with Docker
1. Copy `.env.example` to `.env` and set `OPENAI_API_KEY`.
2. Start containers:
   - `docker compose up -d --build`
3. Run migrations:
   - `docker compose run --rm api alembic upgrade head`
4. Check health:
   - `curl http://localhost:8000/health`

## Endpoints
- `POST /style/ingest` (bearer token required)
- `POST /chat/generate` (bearer token required)
- `POST /chat/generate/stream` (SSE, bearer token required)
- `GET /health`

## Auth and rate limit
- Configure bearer tokens with `API_BEARER_TOKENS=token1,token2`.
- Per-token rate limit is configured by `RATE_LIMIT_PER_MINUTE`.

## Agent behavior
- Backend runs a LangGraph tool-calling agent with exactly two tools:
  - `style_rag`
  - `web_scraper`
- Chat history is loaded from Postgres by `chatId` and treated as source of truth.
- `/chat/generate` response includes:
  - `mode` (`chat`, `draft`, `edit`)
  - `content`
  - optional `posts`
  - `traceSteps`

## Evaluation harness
- Dataset template: `api/eval/sample_eval_dataset.json`
- Run:
  - `python -m app.eval_runner --dataset eval/sample_eval_dataset.json --output eval_results.json`
