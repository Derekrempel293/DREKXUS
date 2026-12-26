# DREKXUS

Live: https://drekxus.vercel.app

## How it is wired (free, no card)

- Memory: Neon Postgres (free plan) connected in Vercel Storage. Vercel sets DATABASE_URL automatically. Do not use local SQLite on Vercel; it is not persistent.
- AI: Google Gemini through its OpenAI-compatible endpoint, called server-side only from app.py. Default model: gemini-3.5-flash-lite (2.5 is deprecated for new projects; fallbacks are built in) (override with GEMINI_MODEL).

## The one step Drek does himself

1. Get a free key from Google AI Studio (aistudio.google.com/apikey). No card for the free tier.
2. In Vercel: drekxus project, Settings, Environment Variables.
3. Add GEMINI_API_KEY, paste the key yourself, choose Production (and Preview if you want), mark it Sensitive, and save.
4. Redeploy the latest deployment (Deployments, three dots, Redeploy), because env vars only apply to new deployments.
5. Never paste the key into GitHub, the chat page, or any client-side code.

## Verify

- GET /api/status should show cloud_ai_connected true, ai_provider Google Gemini, database_connected true, memory_persistent true.
- Chat once, note memory_count in /api/status, chat again and ask DREKXUS what you just told it. Memory contents are not exposed at /api/memory on purpose; only the count is public.
