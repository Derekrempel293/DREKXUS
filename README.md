# DREKXUS

Live: https://drekxus.vercel.app

## Secure access

The dashboard and APIs require the single-owner password login. Configure `APP_SECRET` and `DREKXUS_PASSWORD_HASH` in Vercel before deployment; without them, the app fails closed with HTTP 503. See [SECURITY.md](SECURITY.md) for safe local generation instructions. Never commit passwords or API keys.

## How it is wired

- Memory: Neon Postgres (free plan) connected in Vercel Storage. Vercel sets DATABASE_URL automatically. Do not use local SQLite on Vercel; it is not persistent.
- AI: ChatGPT (OpenAI) and Google Gemini, called server-side only from app.py. Users can choose a provider in the chat UI.

## Connect a provider

For ChatGPT, add `OPENAI_API_KEY` in Vercel Settings, Environment Variables. Optional: set `OPENAI_MODEL` (default: `gpt-4.1-mini`). The key remains server-side and must never be added to GitHub or browser code.

For Gemini, add `GEMINI_API_KEY`. Optional: set `GEMINI_MODEL` (default: `gemini-3.5-flash-lite`).

After changing environment variables, redeploy the latest deployment.

## Verify

- GET /api/status should show cloud_ai_connected true, ai_provider Google Gemini, database_connected true, memory_persistent true.
- Sign in, then verify chat and the authenticated status endpoint. Unauthenticated API requests should return HTTP 401.
