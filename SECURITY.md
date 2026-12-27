# DREKXUS security setup

DREKXUS now uses a single-owner password login. The dashboard and every API route are protected. If either required security setting is missing, the app returns HTTP 503 instead of exposing an unauthenticated interface.

## Required Vercel environment variables

Set these in the Vercel project settings for **Production, Preview, and Development** as appropriate:

- `APP_SECRET`: a cryptographically random secret of at least 32 characters.
- `DREKXUS_PASSWORD_HASH`: a Werkzeug password hash. Never store the plaintext password in Vercel or GitHub.

Generate values in a trusted local Python environment (do not paste the password into ChatGPT):

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Use the generated output as `APP_SECRET`.

Generate a password hash locally. Replace the prompt input with your chosen password only in your local terminal; do not put it in shell history if your terminal records commands:

```bash
python -c "from getpass import getpass; from werkzeug.security import generate_password_hash; print(generate_password_hash(getpass('New DREKXUS password: ')))"
```

Use the resulting hash as `DREKXUS_PASSWORD_HASH`. Werkzeug's default PBKDF2-SHA256 password hash is used.

After saving both values in Vercel, redeploy. Until then the application deliberately remains locked with HTTP 503.

## Session protections

- HTTP-only, Secure, SameSite=Lax session cookies.
- 12-hour session lifetime.
- CSRF token required for state-changing form and API requests.
- Password verification uses a one-way password hash.
- No public registration or password-reset endpoint.

## Important limitations / next hardening

This is single-owner application login, not a substitute for Vercel deployment protection or a managed identity provider. The login endpoint still needs edge-level rate limiting / bot protection before internet-wide production use. Keep provider keys and database credentials only in Vercel environment variables. Rotate `APP_SECRET` to invalidate existing sessions.
