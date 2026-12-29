# Race Application

Unified project documentation for backend, frontend, local development (Windows + macOS), deployment on Render, email setup, and external APIs.

## 1) Project Overview

This repository contains:
- **Backend:** Flask + SQLAlchemy + JWT + Marshmallow + Flask-Migrate + Flask-Mail
- **Frontend:** React + Vite + Vitest + ESLint
- **Database:** SQLite locally (default), PostgreSQL in production (recommended on Render)

## 2) Prerequisites

- Python 3.10+
- Node.js 18+ and npm
- Git

Optional for local email testing:
- [Mailpit](https://mailpit.axllent.org/) (local SMTP server with a web inbox; see 4.1). Windows: `winget install axllent.mailpit`, macOS: `brew install mailpit`
- or `aiosmtpd` (already in `requirements-dev.txt`), which prints mail to the terminal

## 3) Development Setup

### 3.1 Backend setup (root folder)

Install backend dependencies:

```bash
pip install -r requirements-dev.txt
```

Create `.env` in the repository root. It holds only secrets and values that differ between deployments; fixed settings (JWT lifetimes, upload limit, Brevo webhook header name, request logging) live in `app/config.py`, and `DevelopmentConfig`/`ProductionConfig` supply per-environment defaults for SMTP and the refresh cookie.

```env
FLASK_CONFIG=app.config.DevelopmentConfig
SECRET_KEY=dev-secret-key
JWT_SECRET_KEY=dev-jwt-secret
DATABASE_URL=sqlite:///app.db

# Comma-separated list of allowed frontend origins
CORS_ORIGINS=http://localhost:5173

# DevelopmentConfig sends mail to Mailpit or another local SMTP sink (localhost:1025, no TLS; see 4.1).
# Set MAIL_SERVER/MAIL_PORT/MAIL_USE_TLS only to send through another server.
MAIL_USERNAME=
MAIL_PASSWORD=
MAIL_DEFAULT_SENDER=noreply@localhost.dev
# Admin notification recipients for completed registrations
# Use one or both settings below.
ADMIN_EMAIL=admin@example.com
REGISTRATION_ADMIN_EMAILS=admin1@example.com,admin2@example.com

# Optional branding in emails (see 4.8)
# APP_NAME=Race App
# SUPPORT_EMAIL=help@example.com

# Brevo delivery webhook auth
BREVO_WEBHOOK_SECRET=replace-with-random-secret

# Optional image storage override
# IMAGE_UPLOAD_FOLDER=./app/static/images

# Production-only strong secrets:
# Use 32+ random characters; never reuse development secrets.
# Example generation:
# python -c "import secrets; print(secrets.token_urlsafe(48))"

# Stripe (registration payments), see 4.3
# Currency and prices are set per race in the Admin UI.
# STRIPE_MODE (test or live, default test) picks which key set is used.
STRIPE_MODE=test
STRIPE_TEST_RESTRICTED_KEY=
STRIPE_TEST_PUBLISHABLE_KEY=
# Locally: the secret printed by `stripe listen` (see 4.4)
STRIPE_TEST_WEBHOOK_SECRET=

# Logging
LOG_LEVEL=INFO
```

### 3.2 Production JWT cookie settings

`ProductionConfig` defaults to `JWT_COOKIE_SECURE=true` and `JWT_COOKIE_SAMESITE=None`, which is what a frontend on a separate HTTPS domain needs:

```env
FLASK_CONFIG=app.config.ProductionConfig
CORS_ORIGINS=https://your-frontend.example.com
```

`SameSite=None` is required for the browser to send the HTTP-only refresh cookie with cross-site requests, and it requires `Secure` and HTTPS. Set `CORS_ORIGINS` to the exact frontend origin without a trailing slash. If frontend and backend share a site, you can set `JWT_COOKIE_SAMESITE=Lax`. Local development (`DevelopmentConfig`) uses `Lax` and a non-secure cookie.

Run database migrations:

```bash
flask db upgrade
```

Start backend:

```bash
python run.py
```

Backend default URL: `http://localhost:5000`

API docs (Flasgger): `http://localhost:5000/apidocs`

### 3.2 Frontend setup (`my-frontend` folder)

```bash
cd my-frontend
npm install
```

Create `my-frontend/.env`:

```env
VITE_API_URL=http://localhost:5000
VITE_MAPY_API_KEY=your-mapy-api-key
VITE_DEBUG_MODE=true
# Optional: app name in the top bar and browser tab (see 4.8)
# VITE_APP_NAME=Race App
```

Start frontend:

```bash
npm run dev
```

Frontend default URL: `http://localhost:5173`

### 3.3 Windows quick commands

Backend:

```powershell
pip install -r requirements-dev.txt
flask db upgrade
python run.py
```

Frontend:

```powershell
cd my-frontend
npm install
npm run dev
```

### 3.4 macOS quick commands

Backend:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
flask db upgrade
python run.py
```

Frontend:

```bash
cd my-frontend
npm install
npm run dev
```

### 3.5 macOS port 5000 conflict note

On macOS, AirPlay/Control Center may bind port `5000`.

If needed:
- Use `VITE_API_URL=http://127.0.0.1:5000`, or
- Run Flask on a different port and update `VITE_API_URL` accordingly.

### 3.6 CORS configuration

The frontend and backend run on different origins (e.g. `http://localhost:5173` and `http://localhost:5000`), so the browser only lets the frontend call the API when the backend answers with CORS headers. CORS is configured in `create_app()` in `app/__init__.py` using Flask-CORS.

**Allowed origins** come from the `CORS_ORIGINS` environment variable (root `.env`):

```env
# single origin
CORS_ORIGINS=http://localhost:5173
# several origins, comma-separated
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

- If `CORS_ORIGINS` is not set, it defaults to `http://localhost:5173` (the Vite dev server).
- Each value must exactly match the browser's origin: protocol, host and port, without a path or trailing slash. `http://localhost:5173` and `http://127.0.0.1:5173` are different origins.
- The first origin in the list is also used as `FRONTEND_URL`, the base URL for links in emails (e.g. password reset) and for Stripe checkout return URLs, so put the main frontend URL first.
- In production, set it to the deployed frontend URL (e.g. `https://your-frontend.onrender.com`). The backend logs a `config_safety_check` warning if `ProductionConfig` still allows `localhost`/`127.0.0.1`.

**What the backend allows** for those origins:

| Setting | Value |
| --- | --- |
| Paths | `/api/*`, `/auth/*`, `/static/images/*` |
| Methods | `GET`, `HEAD`, `POST`, `OPTIONS`, `PUT`, `PATCH`, `DELETE` |
| Request headers | `Authorization`, `Content-Type`, `X-Requested-With`, `Accept` |
| Exposed response headers | `Content-Type`, `Authorization` |
| Credentials | Allowed (`supports_credentials=True`), needed for the HTTP-only refresh-token cookie |

Requests from an origin that is not listed still reach the server, but the response has no `Access-Control-Allow-Origin` header, so the browser blocks the frontend from reading it. If the frontend and backend are on different sites in production, also set the cookie options from [3.2 Production JWT cookie settings](#32-production-jwt-cookie-settings).

**Quick preflight check.** An allowed origin gets `Access-Control-Allow-Origin: <origin>` back; an origin that is not allowed gets no CORS headers:

```bash
curl -i -X OPTIONS 'http://127.0.0.1:5000/api/race/' \
  -H 'Origin: http://localhost:5173' \
  -H 'Access-Control-Request-Method: POST' \
  -H 'Access-Control-Request-Headers: Authorization, Content-Type'
```

## 4) Email Setup

### 4.1 Local development (Mailpit)

`DevelopmentConfig` sends mail to `localhost:1025` without TLS. Run Mailpit in a separate terminal to catch it:

```bash
mailpit
```

Mailpit accepts SMTP on port 1025 and shows every email at http://localhost:8025: the rendered HTML, its source, the headers and the plain-text part, plus an HTML compatibility check (CSS that email clients such as Gmail or Outlook don't support), a link checker and a spam score. Nothing is delivered to the real recipients. Mailpit keeps its messages only until it stops unless you pass `--database mailpit.db`.

Without Mailpit, `aiosmtpd` (in `requirements-dev.txt`) also listens on port 1025 and prints raw messages to the terminal:

```bash
python -m aiosmtpd -n -l localhost:1025
```

Test endpoint:

```bash
curl -X POST http://localhost:5000/auth/request-password-reset/ \
  -H "Content-Type: application/json" \
  -d '{"email":"test@example.com"}'
```

### 4.2 Production email (Brevo SMTP)

`ProductionConfig` sends through Brevo (`smtp-relay.brevo.com:587`, TLS) by default; override with `MAIL_SERVER`, `MAIL_PORT` and `MAIL_USE_TLS` for another provider. Set in backend environment:

```env
MAIL_USERNAME=your-brevo-email@example.com
MAIL_PASSWORD=your-brevo-smtp-key
MAIL_DEFAULT_SENDER=noreply@yourdomain.com
ADMIN_EMAIL=admin@yourdomain.com
REGISTRATION_ADMIN_EMAILS=admin1@yourdomain.com,admin2@yourdomain.com
```

### 4.3 Stripe payments (registration checkout)

Backend uses Stripe Checkout for registration payments.

Stripe keeps test and live mode apart: each mode has its own API keys and its own webhook endpoints (each with its own signing secret). The backend holds both key sets side by side and `STRIPE_MODE` picks the one in use:

```env
STRIPE_MODE=test                      # test (default) or live

STRIPE_TEST_RESTRICTED_KEY=rk_test_...
STRIPE_TEST_PUBLISHABLE_KEY=pk_test_...
STRIPE_TEST_WEBHOOK_SECRET=whsec_...  # of the test-mode webhook endpoint

STRIPE_LIVE_RESTRICTED_KEY=rk_live_...
STRIPE_LIVE_PUBLISHABLE_KEY=pk_live_...
STRIPE_LIVE_WEBHOOK_SECRET=whsec_...  # of the live-mode webhook endpoint
```

Only the set of the selected mode has to be filled in. Going live is then a single change, `STRIPE_MODE=live`, plus a restart.

Safety checks:
- The backend refuses to start when `STRIPE_MODE` is not `test`/`live`, or when a key of the selected set belongs to the other mode or is the wrong kind (restricted key must start with `rk_<mode>_` or `sk_<mode>_`, publishable key with `pk_<mode>_`). `ProductionConfig` also requires the restricted key of the selected mode.
- Webhook secrets don't show their mode. Instead the webhook rejects (400) events whose `livemode` doesn't match `STRIPE_MODE` and logs `Stripe webhook mode mismatch`; Stripe keeps retrying, so the payment is confirmed once the secret is fixed.
- In test mode the admin pages and the public registration page show a "test mode" banner.
- The old variables `STRIPE_RESTRICTED_KEY`, `STRIPE_PUBLISHABLE_KEY` and `STRIPE_WEBHOOK_SECRET` are no longer read; a startup warning names any that are still set.

Before switching a deployment to live: test registrations and payment attempts made in test mode stay in the database, and their Stripe sessions can't be looked up with live keys. Delete test races/registrations first.

Required permissions for the restricted keys:
- `Checkout Sessions: Write` (required; backend creates sessions)
- `Checkout Sessions: Read` (recommended; useful for operational checks)
- `Payment Intents: Read` (required for resolving receipt URL in confirmation emails)
- `Charges: Read` (required fallback for resolving receipt URL)
- `Webhooks: not required on API key` (signature validation uses the webhook secret)

How to configure restricted key in Stripe Dashboard:
1. Open `Developers -> API keys`.
2. Create or edit a Restricted key.
3. Enable the permissions listed above.
4. Use that key value as `STRIPE_TEST_RESTRICTED_KEY` / `STRIPE_LIVE_RESTRICTED_KEY`.
5. Repeat for both Test mode and Live mode (permissions are configured separately).

Webhook endpoints in Stripe Dashboard: add the endpoint URL below (event `checkout.session.completed`) once in test mode and once in live mode, and put each endpoint's signing secret into `STRIPE_TEST_WEBHOOK_SECRET` / `STRIPE_LIVE_WEBHOOK_SECRET`.

**Several deployments on one Stripe account:** Stripe sends each event to every endpoint of the account, so each deployment also receives the others' payments. Each one handles only the Checkout sessions it created (known by session id, or marked with its `INSTANCE_ID` in the session metadata) and answers `200 Event ignored` to the rest. `INSTANCE_ID` defaults to the first `CORS_ORIGINS` entry, so it needs setting only when two deployments share that value. Each deployment still needs its own webhook endpoint and signing secret.

Webhook endpoint in backend:

```text
POST /api/race/registration/stripe/webhook/
```

Behavior summary:
- Public registration creates checkout session via backend.
- Race-level pricing strategy supports `team_flat` and `driver_codriver`.
- Stripe webhook `checkout.session.completed` confirms payment for the registration.
- Duplicate webhook deliveries are handled idempotently (no duplicate side effects).
- Team activation/race actions are gated by confirmed payment.

Note: For local webhook testing, use Stripe CLI and forward events to your local backend.

### 4.4 Stripe CLI local testing

Use Stripe CLI to forward test webhooks to local backend.

1) Install Stripe CLI:
- macOS: `brew install stripe/stripe-cli/stripe`
- Windows: install from Stripe docs, then verify with `stripe --version`

2) Authenticate CLI:

```bash
stripe login
```

3) Start local backend (`http://localhost:5000`) and listen/forward events:

```bash
stripe listen --events checkout.session.completed --forward-to localhost:5000/api/race/registration/stripe/webhook/
```

Recent Stripe CLI versions require an event filter (`--events`, `--all-snapshot` or `--all-thin`). The backend only handles `checkout.session.completed` and answers `200 Event ignored` to anything else, so forwarding just that event keeps the output readable.

CLI prints a webhook signing secret like `whsec_...`.
Copy it into backend `.env` (with `STRIPE_MODE=test`):

```env
STRIPE_TEST_WEBHOOK_SECRET=whsec_...
```

The secret normally stays the same between `stripe listen` runs, so this is a one-time step; `stripe listen --print-secret` shows the current one.

4) Pay a registration: open a race's public registration page, submit it and pay in Stripe Checkout with the test card `4242 4242 4242 4242` (any future expiry date, any CVC).

Don't use `stripe trigger checkout.session.completed`: its events carry no `race_id`/`team_id` metadata, so the backend answers `200 Event ignored` and no registration changes.

5) Verify behavior:
- backend logs contain webhook processing with `request_id`,
- payment for matching registration is marked confirmed,
- duplicate deliveries remain idempotent.

Optional (resend an event by id):

```bash
stripe events resend <event_id> --webhook-endpoint=<webhook_endpoint_id>
```

### 4.5 Admin registration-completed notifications

When Stripe confirms a registration payment (`checkout.session.completed`), backend sends an admin notification email.

Configuration:
- `REGISTRATION_ADMIN_EMAILS` supports comma- or semicolon-separated addresses.
- `ADMIN_EMAIL` is used as fallback when `REGISTRATION_ADMIN_EMAILS` is empty.

Delivery details:
- Every email has an HTML part and a plain-text part generated from it (`app/services/email_text.py`).
- Email language is resolved from race default language (`race.default_language`) with fallback to app default language.
- Localized templates are used from:
  - `app/templates/emails/en/admin_registration_completed.html`
  - `app/templates/emails/cs/admin_registration_completed.html`
  - `app/templates/emails/de/admin_registration_completed.html`

### 4.6 Brevo webhook setup (email delivery tracking)

Backend endpoint:

```text
POST /api/race/registration/brevo/webhook/
```

1) Configure backend environment variables:

```env
BREVO_WEBHOOK_SECRET=replace-with-random-secret
```

2) Deploy backend so endpoint is publicly reachable (Brevo cannot call localhost directly).

3) In Brevo dashboard, create a transactional webhook (menu naming may vary by Brevo UI version):
- URL: `https://<your-backend-domain>/api/race/registration/brevo/webhook/`
- Method: `POST`
- Header name: `X-Brevo-Webhook-Secret` (`BREVO_WEBHOOK_SECRET_HEADER` in `app/config.py`)
- Header value: value from `BREVO_WEBHOOK_SECRET`

4) Enable delivery lifecycle events used by backend status tracking:
- `sent`
- `delivered`
- `opened` (or unique open/click variants)
- `hard_bounce` / `soft_bounce` (bounce variants)
- `blocked` / `spam` / `unsubscribed`

5) Save and send a test webhook from Brevo.

How events are matched: every email is sent with a unique id in the `X-Mailin-custom` header, which is stored in `RegistrationEmailLog.provider_message_id` and which Brevo repeats in its events. Events with an unknown id (password resets, emails of another deployment on the same Brevo account) are counted as `skipped`; the log line `Brevo webhook processed` lists the reasons.

Email log statuses: the row is saved as `pending` together with the payment, before the email is sent, then becomes `sent` or `failed`, and Brevo events move it on to `delivered`, `opened`, `bounced` or `blocked`. If the server stops while sending, rows stay `pending`: send the missing emails with the registration email button in the admin, which skips members who already got theirs. The backend waits at most 10 seconds for the SMTP server (`MAIL_TIMEOUT` in `app/config.py`).

Expected behavior:
- `200` when webhook secret and payload are valid.
- `401` when secret/header do not match backend config.
- `400` for invalid JSON or missing required event identity fields.

Quick manual test from terminal:

```bash
curl -X POST https://<your-backend-domain>/api/race/registration/brevo/webhook/ \
  -H "Content-Type: application/json" \
  -H "X-Brevo-Webhook-Secret: replace-with-random-secret" \
  -d '{"event":"delivered","email":"user@example.com","X-Mailin-custom":"<provider_message_id of the log row>","date":"2026-03-13T10:00:00Z"}'
```

### 4.7 Upload validation and limits

Image uploads for checkpoint/task logging are validated by:
- extension allowlist,
- MIME type allowlist,
- binary signature verification via Pillow.

Oversized upload requests are rejected with `413` and invalid image payloads are rejected with `400`.

Configuration:
- `MAX_CONTENT_LENGTH` in `app/config.py` (bytes), `5242880` (5 MB).

### 4.8 Branding and contact details

Nothing about one organiser is written into the code: each deployment sets its name, and each race its contact details.

Per deployment (environment variables; they are read at startup, and the frontend's at build time):

| Variable | Where | Default | Used for |
|---|---|---|---|
| `APP_NAME` | backend | `Race App` | sender name, email header, password reset email |
| `SUPPORT_EMAIL` | backend | none | Reply-To of all emails; contact address in registration emails of races without their own |
| `EMAIL_LOGO_URL` | backend | `<frontend URL>/logo192.png` | logo in the email header; must be a public URL |
| `VITE_APP_NAME` | frontend | `Race App` | top bar, login screen, browser tab title, web app manifest |

To use your own logo, replace `favicon.ico`, `logo192.png` and `logo512.png` in `my-frontend/public/`. Emails load the logo from the deployed frontend, so locally it only shows while the frontend dev server runs, and many email clients show images only after the reader allows them.

Per race (admin race form, Basics):
- **Contact email:** shown in the registration confirmation as the address for questions, and replies go there; empty uses `SUPPORT_EMAIL`.
- **Contact note:** an optional extra line under it, such as "You can also ask in the WhatsApp group."; translatable like the race greeting.

When neither is set, the registration email has no contact line.

## 5) Deployment on Render

Use **two services**: backend web service + frontend static site.

### 5.1 Backend (Render Web Service)

- **Root Directory:** repository root
- **Build Command:**

```bash
pip install -r requirements.txt
```

- **Start Command:**

```bash
gunicorn run:app
```

- **Recommended Environment Variables:**

> Production signing secrets must be at least 32 characters long and must not be default/dev placeholders. Generate them with a strong random source such as `python -c "import secrets; print(secrets.token_urlsafe(48))"`.

```env
FLASK_CONFIG=app.config.ProductionConfig
SECRET_KEY=replace-with-strong-random-secret-32-plus-chars
JWT_SECRET_KEY=replace-with-strong-random-jwt-secret-32-plus-chars
DATABASE_URL=<Render PostgreSQL connection string>
CORS_ORIGINS=https://your-frontend.onrender.com

MAIL_USERNAME=your-brevo-email@example.com
MAIL_PASSWORD=your-brevo-smtp-key
MAIL_DEFAULT_SENDER=noreply@yourdomain.com
ADMIN_EMAIL=admin@yourdomain.com
REGISTRATION_ADMIN_EMAILS=admin1@yourdomain.com,admin2@yourdomain.com
BREVO_WEBHOOK_SECRET=replace-with-random-secret

# Branding in emails (4.8); keep APP_NAME equal to the frontend's VITE_APP_NAME
APP_NAME=Your Race App
SUPPORT_EMAIL=help@yourdomain.com

# test while trying the app out; switch to live when real payments start (4.3)
STRIPE_MODE=test
STRIPE_TEST_RESTRICTED_KEY=rk_test_...
STRIPE_TEST_PUBLISHABLE_KEY=pk_test_...
STRIPE_TEST_WEBHOOK_SECRET=whsec_...
STRIPE_LIVE_RESTRICTED_KEY=rk_live_...
STRIPE_LIVE_PUBLISHABLE_KEY=pk_live_...
STRIPE_LIVE_WEBHOOK_SECRET=whsec_...

LOG_LEVEL=INFO
```

After deploy, run migrations:

```bash
flask db upgrade
```

### 5.2 Frontend (Render Static Site)

- **Root Directory:** `my-frontend`
- **Build Command:**

```bash
npm install && npm run build
```

- **Publish Directory:**

```bash
dist
```

- **Environment Variables:**

```env
VITE_API_URL=https://your-backend.onrender.com
VITE_MAPY_API_KEY=your-mapy-api-key
VITE_DEBUG_MODE=false
VITE_APP_NAME=Your Race App
```

SPA routing fallback is already configured via `static.json`.

## 6) External APIs and Services Used

### 6.1 Mapy.com Map Tiles API

- Used in frontend map components for base map rendering.
- Configured via `VITE_MAPY_API_KEY`.
- Endpoint pattern used by frontend:

```text
https://api.mapy.com/v1/maptiles/basic/256/{z}/{x}/{y}?apikey=<API_KEY>
```

### 6.2 Brevo SMTP (Email Delivery)

- Used by backend (`Flask-Mail`) for password reset and registration confirmation emails.
- SMTP relay host: `smtp-relay.brevo.com`.

### 6.3 Browser Geolocation API

- Used in frontend map flow to capture user location during checkpoint/task logging.
- Depends on browser permissions and HTTPS in production.

### 6.4 Stripe API (Checkout + Webhooks)

- Used by backend registration flow to create checkout sessions and verify webhook signatures.
- Checkout confirmation source of truth is persisted in backend registration payment fields.
- Webhook endpoint: `/api/race/registration/stripe/webhook/`.
- Restricted key must allow `Checkout Sessions: Write`, `Payment Intents: Read`, and `Charges: Read` for receipt URL enrichment.

## 7) Quality and Testing

Backend tests:

```bash
pytest
```

Frontend tests:

```bash
cd my-frontend
npm test
```

End-to-end tests (Playwright: real browser, frontend and backend together):

```bash
cd my-frontend
npx playwright install chromium   # once
npm run test:e2e
```

`npm run test:e2e` starts its own backend (`scripts/e2e_server.py`, port 5055, with a fresh
SQLite database in `.e2e/` seeded with test users and races) and Vite (port 5175), so your
dev servers and `instance/app.db` are not touched. The tests live in `my-frontend/e2e/`.
Useful options: `npx playwright test --ui` (interactive), `--headed` (watch the browser),
`npx playwright show-trace <trace.zip>` (inspect a failure). Set `E2E_PYTHON` if your Python
executable isn't `python` (e.g. a virtualenv path).

All three suites run on GitHub Actions for pushes to `master`/`develop` and for pull
requests (`.github/workflows/tests.yml`).

Frontend static analysis:

```bash
cd my-frontend
npm run lint
npm run lint:fix
```

## 8) Troubleshooting

- **CORS issues:** verify `CORS_ORIGINS` exactly matches the frontend origin (protocol, host and port, no trailing slash) and restart the backend after changing it. See [3.6 CORS configuration](#36-cors-configuration).
- **Auth redirect loops:** verify `VITE_API_URL` points to the correct backend URL.
- **Emails not sending:** verify SMTP credentials, sender identity, and backend logs.
- **Map not loading:** verify `VITE_MAPY_API_KEY` is present and valid.
- **Backend won't start, `Invalid Stripe configuration`:** a key doesn't match `STRIPE_MODE`; the message names the variable.
- **Stripe checkout fails:** verify the restricted key of the selected mode (`STRIPE_<MODE>_RESTRICTED_KEY`) has `Checkout Sessions: Write` and frontend/backend URLs for return links.
- **Receipt URL missing in confirmation email:** verify restricted key has `Payment Intents: Read` and `Charges: Read`.
- **Stripe webhook rejected:** verify `STRIPE_<MODE>_WEBHOOK_SECRET` is the signing secret of the endpoint in the same Stripe mode (locally: the `stripe listen` secret). `Stripe webhook mode mismatch` in the log means it holds the other mode's secret.
- **Brevo webhook rejected (401):** verify `BREVO_WEBHOOK_SECRET` matches the `X-Brevo-Webhook-Secret` header Brevo sends.
- **Brevo webhook returns 400:** verify payload contains `event` and at least one identity (`message-id`/`message_id`/`messageId`/`smtp-id`/`smtp_id` or recipient `email`).
- **Missing request logs:** verify `LOG_LEVEL` is `INFO` or lower (`LOG_REQUESTS` in `app/config.py` must be `True`).

## 9) Logging and Request Tracing

Backend logging now supports request correlation IDs and request timing.

- Incoming `X-Request-ID` is reused if provided; otherwise backend generates one.
- Response includes `X-Request-ID` for client-side correlation.
- Request completion logs include method, path, status, duration, and remote address.

Environment variables:

```env
LOG_LEVEL=INFO
```

Request logging is switched on by `LOG_REQUESTS = True` in `app/config.py`.

Example log format:

```text
[2026-02-23 10:12:34,567] INFO in app [request_id=5db4...]: request_completed method=POST path=/api/race/registration/stripe/webhook/ status=200 duration_ms=32.17 remote_addr=127.0.0.1
```
