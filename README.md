# DREKXUS

Live: https://drekxus.vercel.app

## Secure access

The dashboard and APIs require the single-owner password login. Configure `APP_SECRET` and `DREKXUS_PASSWORD_HASH` in Vercel before deployment; without them, the app fails closed with HTTP 503. See [SECURITY.md](SECURITY.md) for safe local generation instructions. Never commit passwords or API keys.

## How it is wired

- Memory: Neon Postgres (free plan) connected in Vercel Storage. Vercel sets DATABASE_URL automatically. Do not use local SQLite on Vercel; it is not persistent.
- AI: Google Gemini only, called server-side from app.py. ChatGPT/OpenAI is not used.

## Connect Gemini

Add `GEMINI_API_KEY` in Vercel Settings → Environment Variables. Optional: set `GEMINI_MODEL` (default: `gemini-3.5-flash-lite`). The key must remain server-side and must never be added to GitHub or browser code.

After changing environment variables, redeploy the latest deployment. You do not need `OPENAI_API_KEY` or `OPENAI_MODEL`.

## Verify

- GET /api/status should show cloud_ai_connected true, ai_provider Google Gemini, and the Gemini provider connected.
- Sign in, then verify chat and the authenticated status endpoint. Unauthenticated API requests should return HTTP 401.
