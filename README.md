# Race Application

A web application for running orienteering-style races: organisers set up races with checkpoints and tasks, teams register and pay online, and during the race they log visits from their phones with a photo and GPS position. Admins follow progress live and publish standings.

**Contents**

1. [Architecture](#1-architecture)
2. [Main features](#2-main-features)
3. [Development setup](#3-development-setup)
4. [Testing and linting](#4-testing-and-linting)
5. [Production deployment (Render)](#5-production-deployment-render)
6. [Configuration reference](#6-configuration-reference)
7. [Stripe payments](#7-stripe-payments)
8. [Email (Brevo)](#8-email-brevo)
9. [Logging and troubleshooting](#9-logging-and-troubleshooting)

## 1) Architecture

```text
 Browser (React SPA)                     Flask API                        External services
┌───────────────────────┐   HTTPS/JSON  ┌───────────────────────────┐
│ my-frontend/          │ ────────────▶ │ app/  (gunicorn run:app)  │ ──▶ PostgreSQL (prod) / SQLite (dev)
│ React 19, Vite,       │  JWT access   │ Flask, SQLAlchemy 2.1,    │ ──▶ Stripe Checkout (payments)
│ React Router 7,       │  token +      │ Marshmallow, JWT,         │ ◀── Stripe webhook
│ i18next, Leaflet      │  refresh      │ Flask-Migrate, Flask-Mail │ ──▶ Brevo SMTP (emails)
└───────────────────────┘  cookie       └───────────────────────────┘ ◀── Brevo webhook (delivery status)
          │                                         │
          └──▶ Mapy.com map tiles                   └──▶ uploaded photos on disk (IMAGE_UPLOAD_FOLDER)
```

| Part | Technology |
| --- | --- |
| Backend | Flask 3, SQLAlchemy 2.1, Flask-JWT-Extended, Marshmallow 4, Flask-Migrate (Alembic), Flask-Mail, Flasgger, Stripe SDK, Pillow |
| Frontend | React 19, Vite 8, React Router 7, i18next (en/cs/de), Leaflet + Mapy.com tiles, Bootstrap 5, DOMPurify, piexifjs |
| Database | SQLite locally (`instance/app.db`), PostgreSQL in production (psycopg 3) |
| Tests | pytest, Vitest, Playwright (end-to-end); all run on GitHub Actions |

### Repository layout

```text
app/
  __init__.py          app factory create_app(): config, CORS, logging, production safety checks
  config.py            DevelopmentConfig / ProductionConfig / TestConfig, all settings
  models.py            SQLAlchemy models        schemas.py   Marshmallow schemas
  routes/              auth.py, race.py, checkpoint.py, task.py, team.py, user.py, race_category.py
  routes/race_api/     race-scoped endpoints: registration (+ Stripe/Brevo webhooks), visits, results,
                       statistics, positions, team_paths, checkpoints, tasks, team_payment, ...
  services/            email_service.py, email_text.py, email_tracking_service.py,
                       registration_email_service.py, stripe_service.py
  templates/emails/    localized email templates (en/cs/de)
migrations/            Alembic migrations
tests/                 backend tests (pytest)
seed.py                sample data loader
scripts/e2e_server.py  backend used by the Playwright tests
my-frontend/
  src/components/      Pages/ (route pages), Admin/ (admin dashboard), Layouts/
  src/services/        API modules (authApi, raceApi, adminApi, userApi)
  src/utils/api.js     fetch wrapper: token injection, silent refresh on 401
  src/locales/         translations (en/cs/de)
  e2e/                 Playwright tests
```

### Data model (short)

- **Race** has Checkpoints, Tasks, RaceCategories and Registrations. Races, checkpoints, tasks and categories have translation tables (`RaceTranslation`, ...), one row per language.
- **Team** has members (Users) and Registrations. A **Registration** links Race + Team + RaceCategory and tracks payment (`payment_confirmed`, `stripe_session_id`, `RegistrationPaymentAttempt` rows) and sent emails (`RegistrationEmailLog` rows).
- **CheckpointLog / TaskLog**: one visit per (checkpoint or task, team, race), with photo and GPS. **TeamPosition** stores live positions reported during the race.

### Authentication

- Short-lived JWT access token (30 min) kept in `localStorage`; long-lived refresh token (30 days) in an HttpOnly cookie, rotated on use.
- The frontend refreshes the access token silently (on 401, on window focus).
- Admin endpoints require `User.is_administrator`.

## 2) Main features

**For racers (mobile-first)**
- Active race page with countdown, race switcher and checkpoint/task lists.
- Map of checkpoints, finish and bivouacs with the racer's current location.
- Logging a checkpoint or task visit with a photo; photos are resized in the browser and keep their EXIF, so the backend can read the photo's GPS position.
- Live standings.
- Works without a connection: see [2.1](#21-using-the-app-without-a-connection).

**Public registration and payment**
- Per-race registration page (`/register/<slug>`) for teams or individuals, with team size limits and categories.
- Payment through Stripe Checkout. Pricing per race: `team_flat` (one price per team) or `driver_codriver` (driver and co-driver pay separately), in the race's currency.
- Localized confirmation email to each team member (with receipt link and a link to set a password) and a notification email to admins.

**For organisers (admin dashboard)**
- Race, checkpoint, task and category management with translations (en/cs/de); checkpoints placed on a map.
- Time windows: `fixed` (same windows for all teams) or `registration_shift` (each team's windows start from its own payment time).
- Registrations list with CSV import; payment attempts and email delivery status overview.
- Visit review (photos, GPS), results/standings, race statistics, team paths and live positions on a map.
- User and team management.

### 2.1 Using the app without a connection

- **Before the race:** once checkpoints are shown, opening the app with a connection downloads the checkpoints and tasks of all the racer's current races. During the "shown, but logging not open yet" window a notice confirms that everything is saved.
- **In the field:** the app opens offline, and visits, task completions and photos are saved in the phone first. They are sent as soon as there is a connection and the app is open; phones don't send them in the background (iOS doesn't support it).
- **Deadline:** the server checks the logging window when a visit *arrives*, so everything must be sent before logging closes. Later visits are refused; the racer sees the reason. The visit time shown to organisers is the time it arrived.
- Not available offline: background map tiles, favourites, deleting visits that were already sent, standings.
- Racers should add the app to the home screen and log in **there**: phones are less likely to delete its data, and on iOS its storage is separate from Safari's.

The in-app help (`/help`, linked from the menu and the login screen) explains this to racers in all three languages; iPhone users who haven't added the app to the home screen get a notice linking to it. Keep the `help` texts in `src/locales` in step with the app.

Code: `src/serviceWorker.js` (the app itself; production build only, `vite.config.mjs` writes `dist/sw.js`), `src/utils/offline*.js` (saved content and unsent logs in IndexedDB), `src/components/OfflineStatus.jsx` (download, sending, notices).

## 3) Development setup

### 3.1 Prerequisites

- Python 3.11 (the version used in CI)
- Node.js 22 (Vite 8 needs Node 20.19+ or 22.12+)
- Git, and optionally the [Stripe CLI](https://docs.stripe.com/stripe-cli) for payment testing and [Mailpit](https://mailpit.axllent.org/) for viewing emails (Windows: `winget install axllent.mailpit`, macOS: `brew install mailpit`)

### 3.2 Backend

Run from the repository root.

```bash
python -m venv .venv
# Windows (PowerShell): .venv\Scripts\Activate.ps1
# macOS/Linux:          source .venv/bin/activate
pip install -r requirements-dev.txt
```

Create `.env` in the repository root. This is enough for local development; every other setting has a working default (see [6) Configuration reference](#6-configuration-reference)):

```env
FLASK_CONFIG=app.config.DevelopmentConfig
SECRET_KEY=dev-secret-key
JWT_SECRET_KEY=dev-jwt-secret
DATABASE_URL=sqlite:///app.db
CORS_ORIGINS=http://localhost:5173

# Mail goes to localhost:1025 without TLS by default, see 3.5
MAIL_DEFAULT_SENDER=noreply@localhost.dev
ADMIN_EMAIL=admin@example.com

# Stripe test mode, see 7)
STRIPE_MODE=test
STRIPE_TEST_RESTRICTED_KEY=rk_test_...
STRIPE_TEST_PUBLISHABLE_KEY=pk_test_...
STRIPE_TEST_WEBHOOK_SECRET=whsec_...   # printed by `stripe listen`

# Optional: lets you try the Brevo webhook locally with curl, see 8.3
BREVO_WEBHOOK_SECRET=dev-brevo-secret
```

Create the database and (optionally) load sample data:

```bash
flask db upgrade
python seed.py        # WARNING: deletes all rows first. Sample users all have the password "password".
```

Start the API:

```bash
python run.py         # http://localhost:5000, API docs at http://localhost:5000/apidocs
```

After changing `app/models.py`, create and apply a migration:

```bash
flask db migrate -m "describe the change"
flask db upgrade
```

### 3.3 Frontend

```bash
cd my-frontend
npm install
```

Create `my-frontend/.env`:

```env
VITE_API_URL=http://localhost:5000
VITE_MAPY_API_KEY=your-mapy-api-key
VITE_DEBUG_MODE=true                   # verbose logging in the browser console
```

```bash
npm run dev           # http://localhost:5173
```

### 3.4 macOS: port 5000

AirPlay Receiver (Control Center) may already listen on port 5000. Turn it off in System Settings, or use `VITE_API_URL=http://127.0.0.1:5000`, or run Flask on another port and update `VITE_API_URL`.

### 3.5 Local email

`DevelopmentConfig` sends mail to `localhost:1025` without TLS. Run Mailpit in a separate terminal to catch it:

```bash
mailpit
```

It shows every email at http://localhost:8025: rendered HTML, source, headers and the plain-text part, plus an HTML compatibility check for email clients and a link checker. Nothing is delivered to the real recipients. Messages are kept only until Mailpit stops unless you pass `--database mailpit.db`.

Without Mailpit, `aiosmtpd` (in `requirements-dev.txt`) prints raw messages to the terminal:

```bash
python -m aiosmtpd -n -l localhost:1025
```

Try it:

```bash
curl -X POST http://localhost:5000/auth/request-password-reset/ \
  -H "Content-Type: application/json" \
  -d '{"email":"test@example.com"}'
```

## 4) Testing and linting

```bash
pytest                          # backend, from the repo root
cd my-frontend
npm test                        # frontend unit tests (Vitest)
npm run lint                    # ESLint (npm run lint:fix to fix)
npx playwright install chromium # once
npm run test:e2e                # end-to-end tests (Playwright)
```

`npm run test:e2e` starts its own backend (`scripts/e2e_server.py` on port 5055, with a fresh seeded SQLite database in `.e2e/`) and its own Vite server (port 5175), so your dev servers and `instance/app.db` are not touched. Useful options: `npx playwright test --ui` (interactive), `--headed` (watch the browser), `npx playwright show-trace <trace.zip>` (inspect a failure). Set `E2E_PYTHON` if your Python executable is not `python` (for example a virtualenv path).

By default the end-to-end tests use the Vite dev server, which has no service worker, so the tests that open the app offline are skipped. Set `E2E_BUILD=1` to run everything against the production build.

All suites run on GitHub Actions for pushes to `master`/`develop` and for pull requests (`.github/workflows/tests.yml`).

Note: `tests/conftest.py` fails any test that compares an integer column with the JWT identity string, because PostgreSQL rejects that even though SQLite allows it. Use `app.utils.current_user_id()` in queries.

## 5) Production deployment (Render)

Two services: a **Web Service** for the backend and a **Static Site** for the frontend, plus a Render **PostgreSQL** database.

### 5.1 Backend (Web Service)

| Setting | Value |
| --- | --- |
| Root directory | repository root |
| Build command | `pip install -r requirements.txt` |
| Start command | `gunicorn run:app` (not `app:app`: the `app` package only has the `create_app()` factory) |
| Pre-deploy command | `flask db upgrade` |
| Persistent disk | e.g. mount path `/var/data`, for uploaded photos (see below) |

Environment variables (only the ones that differ from development; full list in [6)](#6-configuration-reference)):

```env
PYTHON_VERSION=3.11.11                           # otherwise Render uses its newest Python; CI tests on 3.11
FLASK_CONFIG=app.config.ProductionConfig
SECRET_KEY=<random, 32+ chars>
JWT_SECRET_KEY=<random, 32+ chars, different from SECRET_KEY>
DATABASE_URL=<Render PostgreSQL internal connection string>
CORS_ORIGINS=https://your-frontend.onrender.com

MAIL_USERNAME=<Brevo SMTP login>
MAIL_PASSWORD=<Brevo SMTP key>
MAIL_DEFAULT_SENDER=noreply@yourdomain.com       # must be a sender/domain verified in Brevo
REGISTRATION_ADMIN_EMAILS=admin1@yourdomain.com,admin2@yourdomain.com
BREVO_WEBHOOK_SECRET=<random string>

# Branding (5.4); keep APP_NAME equal to the frontend's VITE_APP_NAME
APP_NAME=Your Race App
SUPPORT_EMAIL=help@yourdomain.com

# test while trying the app out; switch to live when real payments start (7.2)
STRIPE_MODE=test
STRIPE_TEST_RESTRICTED_KEY=rk_test_...
STRIPE_TEST_PUBLISHABLE_KEY=pk_test_...
STRIPE_TEST_WEBHOOK_SECRET=whsec_...
STRIPE_LIVE_RESTRICTED_KEY=rk_live_...
STRIPE_LIVE_PUBLISHABLE_KEY=pk_live_...
STRIPE_LIVE_WEBHOOK_SECRET=whsec_...

IMAGE_UPLOAD_FOLDER=/var/data/images            # on the persistent disk
```

Generate secrets with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.

`ProductionConfig` already defaults to Brevo SMTP and to a refresh cookie with `Secure` and `SameSite=None`, which a frontend on a separate HTTPS domain needs.

What is checked at startup:

- It **refuses to start** if `SECRET_KEY` or `JWT_SECRET_KEY` is shorter than 32 characters or a known default, if the restricted key of the selected Stripe mode is empty, or if the Stripe configuration is invalid (see [7.2](#72-setup)).
- It **logs a `config_safety_check` warning** for missing mail, Brevo, Stripe, database or CORS variables, for old Stripe variables that are no longer read, for a SQLite database, for `localhost` in `CORS_ORIGINS`, and when no admin notification recipient is set. Check the deploy log for these after every configuration change.

Uploaded photos are stored on the filesystem in `IMAGE_UPLOAD_FOLDER` (default `app/static/images`). Everything outside a persistent disk is wiped on each deploy, so `IMAGE_UPLOAD_FOLDER` must point to a folder on the service's persistent disk (the folder is created at startup). A service with a disk runs as a single instance and has no zero-downtime deploys.

### 5.2 Frontend (Static Site)

| Setting | Value |
| --- | --- |
| Root directory | `my-frontend` |
| Build command | `npm ci && npm run build` |
| Publish directory | `dist` |
| Rewrite rule (Redirects/Rewrites tab) | source `/*`, destination `/index.html`, action Rewrite |

The rewrite rule makes deep links such as `/register/<slug>` load the app instead of returning 404.

```env
VITE_API_URL=https://your-backend.onrender.com
VITE_MAPY_API_KEY=your-mapy-api-key
VITE_DEBUG_MODE=false
VITE_APP_NAME=Your Race App
VITE_SUPPORT_EMAIL=help@yourdomain.com
```

`VITE_*` values are built into the JavaScript bundle, so changing them requires a new build.

### 5.3 After the first deploy

1. Create the first admin account, for example with `FLASK_CONFIG=app.config.ProductionConfig python seed.py` in the Render Shell. In production mode it **recreates the schema** (all data is lost) and creates only one admin user, so run it only on an empty database and change the password right away.
2. Set up the Stripe webhook ([7.2](#72-setup)) and the Brevo webhook ([8.2](#82-delivery-tracking-webhook)).
3. Make a test registration (`STRIPE_MODE=test`) and check that the confirmation and admin emails arrive. After switching to live, repeat it with a small real payment.

### 5.4 Branding and contact details

Nothing about one organiser is written into the code: each deployment sets its name, and each race its contact details. Backend variables are read at startup, the frontend's at build time.

| Variable | Where | Default | Used for |
| --- | --- | --- | --- |
| `APP_NAME` | backend | `Race App` | sender name, email header, password reset email |
| `SUPPORT_EMAIL` | backend | none | Reply-To of all emails; contact address in registration emails of races without their own |
| `EMAIL_LOGO_URL` | backend | `<frontend URL>/logo192.png` | logo in the email header; must be a public URL |
| `VITE_APP_NAME` | frontend | `Race App` | top bar, login screen, browser tab title, web app manifest |
| `VITE_SUPPORT_EMAIL` | frontend | none | contact on the help page before login and for races without their own; keep equal to `SUPPORT_EMAIL` |

To use your own logo, replace `favicon.ico`, `logo192.png` and `logo512.png` in `my-frontend/public/`. Emails load the logo from the deployed frontend, so locally it only shows while the frontend dev server runs, and many email clients show images only after the reader allows them.

Per race (admin race form, Basics):

- **Contact email**: shown on the help page and in the registration confirmation as the address for questions, and replies go there; empty uses `SUPPORT_EMAIL`.
- **Contact note**: an optional extra line under it, such as "You can also ask in the WhatsApp group."; translatable like the race greeting.

When neither is set, the registration email has no contact line.

## 6) Configuration reference

The environment holds only secrets and values that differ between deployments. The default applies when the variable is not set.

### Backend (root `.env` or service environment)

| Variable | Default | Notes |
| --- | --- | --- |
| `FLASK_CONFIG` | `app.config.DevelopmentConfig` | `app.config.ProductionConfig` in production |
| `SECRET_KEY`, `JWT_SECRET_KEY` | fixed dev values in development, none in production | 32+ random characters in production (enforced) |
| `DATABASE_URL` | `sqlite:///app.db` | SQLite file lives in `instance/` |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated frontend origins. The **first** one is also used as the base URL for links in emails |
| `JWT_COOKIE_SECURE` | `false`; `true` in production | |
| `JWT_COOKIE_SAMESITE` | `Lax`; `None` in production | `None` is required when frontend and backend are on different sites, and needs `Secure` and HTTPS. Can be `Lax` if they share a site |
| `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USE_TLS` | development: `localhost`, `1025`, `false`; production: `smtp-relay.brevo.com`, `587`, `true` | Set only to use another server |
| `MAIL_USERNAME`, `MAIL_PASSWORD` | empty | Brevo SMTP login and SMTP key |
| `MAIL_DEFAULT_SENDER` | `noreply@raceapp.com` | Sent with `APP_NAME` as the sender name, unless it carries its own: `Some Name <noreply@yourdomain.com>` |
| `REGISTRATION_ADMIN_EMAILS` | empty | Recipients of "registration completed" emails, separated by `,` or `;` |
| `ADMIN_EMAIL` | empty | Used when `REGISTRATION_ADMIN_EMAILS` is empty |
| `BREVO_WEBHOOK_SECRET` | empty | Brevo webhook returns 503 while empty |
| `INSTANCE_ID` | first `CORS_ORIGINS` entry | Marks this deployment's Stripe payments; must differ between deployments sharing a Stripe account, see [7.2](#72-setup) |
| `APP_NAME`, `SUPPORT_EMAIL`, `EMAIL_LOGO_URL` | see [5.4](#54-branding-and-contact-details) | Branding in emails |
| `STRIPE_MODE` | `test` | `test` or `live`; picks the key set below |
| `STRIPE_TEST_RESTRICTED_KEY`, `STRIPE_LIVE_RESTRICTED_KEY` | empty | The selected mode's key is required in production |
| `STRIPE_TEST_PUBLISHABLE_KEY`, `STRIPE_LIVE_PUBLISHABLE_KEY` | empty | Returned to the frontend with the checkout session |
| `STRIPE_TEST_WEBHOOK_SECRET`, `STRIPE_LIVE_WEBHOOK_SECRET` | empty | Stripe webhook returns 503 while the selected mode's secret is empty |
| `IMAGE_UPLOAD_FOLDER` | `app/static/images` | Where uploaded photos are stored |
| `LOG_LEVEL` | `INFO` | `DEBUG` for more detail |

Fixed settings are plain attributes in `app/config.py`, not environment variables: JWT lifetimes (access 30 min, refresh 30 days, 60 s grace period for a rotated refresh token), `MAX_CONTENT_LENGTH` (5 MB; larger uploads get `413`), `BREVO_WEBHOOK_SECRET_HEADER` (`X-Brevo-Webhook-Secret`), `MAIL_TIMEOUT` (10 seconds to wait for the SMTP server) and `LOG_REQUESTS` (one log line per request, see [9.1](#91-logging)). Registration currency and prices are set per race in the admin UI.

### Frontend (`my-frontend/.env`)

| Variable | Notes |
| --- | --- |
| `VITE_API_URL` | Backend base URL |
| `VITE_MAPY_API_KEY` | [Mapy.com](https://developer.mapy.com/) API key for map tiles |
| `VITE_DEBUG_MODE` | `true` enables the debug logger (`src/utils/logger.js`) |
| `VITE_APP_NAME` | App name, default `Race App`; see [5.4](#54-branding-and-contact-details) |
| `VITE_SUPPORT_EMAIL` | Contact address on the help page; see [5.4](#54-branding-and-contact-details) |

### CORS

CORS is configured in `create_app()` for `/api/*`, `/auth/*` and `/static/images/*`, with credentials allowed (needed for the refresh cookie). Each origin in `CORS_ORIGINS` must match the browser's origin exactly: scheme, host and port, no path or trailing slash (`http://localhost:5173` and `http://127.0.0.1:5173` are different origins). A request from an origin that is not listed still reaches the server, but the browser blocks the frontend from reading the response.

Quick check: an allowed origin gets `Access-Control-Allow-Origin` back, a disallowed one gets no CORS headers.

```bash
curl -i -X OPTIONS http://127.0.0.1:5000/api/race/ \
  -H "Origin: http://localhost:5173" \
  -H "Access-Control-Request-Method: POST"
```

## 7) Stripe payments

### 7.1 How it works

1. The public registration page creates the team and registration, then calls `POST /api/race/registration/<slug>/checkout/`. The backend creates a Stripe Checkout Session with `race_id`, `team_id` and `payment_type` (`team`, `driver` or `codriver`), plus this deployment's `INSTANCE_ID`, in its **metadata**, and the browser is redirected to Stripe.
2. After paying, Stripe sends the user back to `/register/<slug>?checkout=success&team_id=...` (or `checkout=cancel`) on the origin the page was opened from. The page then polls `GET /api/race/registration/<slug>/payment-status/?team_id=<id>`.
3. Stripe calls the webhook `POST /api/race/registration/stripe/webhook/` with `checkout.session.completed`. **Only this webhook confirms a payment.** The backend verifies the signature, marks the `RegistrationPaymentAttempt` and the registration as paid, stamps the team's time windows (in `registration_shift` mode) and saves all of it. Only then does it send the confirmation emails and the admin notification, so a mail server problem can't affect the payment.
4. Duplicate deliveries of the same event are ignored. Other event types get `200 Event ignored`.

### 7.2 Setup

**Test and live mode.** Stripe keeps the modes apart: each has its own API keys and webhook endpoints. The backend holds both key sets (`STRIPE_TEST_*` and `STRIPE_LIVE_*`) and `STRIPE_MODE` picks the one in use; only that set has to be filled in. Going live is a single change, `STRIPE_MODE=live`, plus a restart.

- The backend refuses to start when `STRIPE_MODE` is not `test`/`live`, or when a key of the selected set belongs to the other mode or is the wrong kind (restricted key `rk_<mode>_` or `sk_<mode>_`, publishable key `pk_<mode>_`).
- Webhook secrets don't show their mode, so the webhook instead rejects (400) events whose `livemode` doesn't match `STRIPE_MODE`. Stripe keeps retrying, so the payment is confirmed once the secret is fixed.
- In test mode the admin pages and the public registration page show a "test mode" banner.
- The old variables `STRIPE_RESTRICTED_KEY`, `STRIPE_PUBLISHABLE_KEY` and `STRIPE_WEBHOOK_SECRET` are no longer read; a startup warning names any that are still set.

Before switching a deployment to live, delete test races/registrations: they stay in the database, and their Stripe sessions can't be looked up with live keys.

**Restricted API key** (Dashboard → Developers → API keys → Create restricted key), separately in test mode and live mode:

| Permission | Why |
| --- | --- |
| Checkout Sessions: Write | create sessions (required) |
| Payment Intents: Read | find the receipt URL for the confirmation email |
| Charges: Read | fallback for the receipt URL |

Webhooks need no API key permission; they are verified with the webhook signing secret. Put the keys into `STRIPE_TEST_RESTRICTED_KEY` / `STRIPE_LIVE_RESTRICTED_KEY`.

**Webhook endpoint** (Dashboard → Developers → Webhooks → Add endpoint), once in test mode and once in live mode:

- URL: `https://<backend-domain>/api/race/registration/stripe/webhook/`
- Event: `checkout.session.completed`
- Copy the endpoint's signing secret (`whsec_...`) into `STRIPE_TEST_WEBHOOK_SECRET` / `STRIPE_LIVE_WEBHOOK_SECRET`.

**Several deployments on one Stripe account.** Stripe sends each event to every endpoint of the account, so each deployment also receives the others' payments. Each one handles only the Checkout sessions it created (known by session id, or marked with its `INSTANCE_ID` in the session metadata) and answers `200 Event ignored` to the rest. `INSTANCE_ID` needs setting only when two deployments have the same first `CORS_ORIGINS` entry. Each deployment still needs its own webhook endpoint and signing secret.

### 7.3 Local testing and debugging

Forward webhooks to your local backend with the Stripe CLI:

```bash
stripe login
stripe listen --events checkout.session.completed \
  --forward-to localhost:5000/api/race/registration/stripe/webhook/
```

`stripe listen` prints a signing secret `whsec_...`. Put it into `.env` as `STRIPE_TEST_WEBHOOK_SECRET` (with `STRIPE_MODE=test`) and restart the backend. The secret normally stays the same between runs; `stripe listen --print-secret` shows it. Keep `stripe listen` running; it prints every event and the HTTP status your backend answered with.

Then make a real test payment: open a race's registration page (`http://localhost:5173/register/<slug>`, registration must be enabled for the race in the admin), register, and pay with the test card `4242 4242 4242 4242` (any future expiry date, any CVC). Card numbers for declines, 3-D Secure etc. are listed in [Stripe's testing docs](https://docs.stripe.com/testing).

> `stripe trigger checkout.session.completed` is only useful to check that the signature is accepted. The triggered session has no `race_id`/`team_id` metadata, so the backend answers `200 Event ignored` and nothing is marked as paid.

**Reading the webhook response** (shown by `stripe listen` and in Dashboard → Webhooks → endpoint → event deliveries):

| Response | Meaning | What to check |
| --- | --- | --- |
| `200 Payment confirmed.` | Registration marked as paid | |
| `200 Payment already confirmed.` | Duplicate delivery | Nothing; this is expected on retries |
| `200 Event ignored` | Not `checkout.session.completed`, metadata missing, or a session created by another deployment | Was the session created by this app? The log line `belongs to another instance` names the other one |
| `400 Invalid webhook signature.` | Signature check failed | `STRIPE_<MODE>_WEBHOOK_SECRET` belongs to a different endpoint (CLI vs Dashboard); a proxy changed the request body |
| `400` with `Stripe webhook mode mismatch` in the log | Event from the other Stripe mode | `STRIPE_<MODE>_WEBHOOK_SECRET` holds the other mode's secret |
| `404 Registration not found.` | This deployment's payment, but the registration no longer exists | Registration or team deleted after checkout started |
| `503 Webhook is not configured.` | The selected mode's webhook secret (or restricted key) is empty | Environment variables |

More hints:

- Backend log lines start with `Stripe webhook ...` or `Stripe payment confirmed ...`; set `LOG_LEVEL=DEBUG` to also see ignored event types. Use the `request_id` to find all lines of one request ([9.1](#91-logging)).
- To re-send a failed delivery: `stripe events resend <event_id>`, or "Resend" on the event in the Dashboard.
- Payment stays "pending" on the registration page: the webhook never arrived (is `stripe listen` running? is the production endpoint URL right, including the trailing slash?).
- Checkout creation fails: check the key has `Checkout Sessions: Write`. The admin dashboard's payments summary lists all payment attempts.
- Links in emails point to the wrong site: the first entry in `CORS_ORIGINS` is used as the frontend URL. (Stripe return URLs come from the registration page's own origin; the first `CORS_ORIGINS` entry is only a fallback for API clients that don't send them.)
- No receipt link in the confirmation email: the key is missing `Payment Intents: Read` / `Charges: Read`.

## 8) Email (Brevo)

### 8.1 Sending

The backend sends email through SMTP with Flask-Mail: password reset, registration confirmation (to each team member, in their language) and the "registration completed" notification to admins (in the race's default language). Templates are in `app/templates/emails/<en|cs|de>/`. Every email has an HTML part and a plain-text part generated from it (`app/services/email_text.py`).

Brevo setup: Brevo → SMTP & API → SMTP tab gives the login (`MAIL_USERNAME`) and lets you create an SMTP key (`MAIL_PASSWORD`). Verify the sender or domain used in `MAIL_DEFAULT_SENDER` (Senders, Domains & Dedicated IPs), otherwise Brevo rejects or blocks the emails.

Each registration email is recorded in `RegistrationEmailLog`. The row is saved as `pending` together with the payment, before the email is sent, then becomes `sent` or `failed` (with the SMTP error). The admin dashboard's payments summary lists them with filters by status.

If the server stops while sending, rows stay `pending`: send the missing emails with the registration email button in the admin, which skips members who already got theirs.

### 8.2 Delivery tracking webhook

Brevo reports what happened to each email to `POST /api/race/registration/brevo/webhook/`, and the backend updates the email log status (`sent` → `delivered` → `opened`, or `bounced` / `blocked`). A status never goes back to a lower one, except that a delivery replaces a soft bounce or our own SMTP error.

1. Set `BREVO_WEBHOOK_SECRET` on the backend.
2. In Brevo → Transactional → Settings → Webhook, add a webhook:
   - URL: `https://<backend-domain>/api/race/registration/brevo/webhook/`
   - Custom header: `X-Brevo-Webhook-Secret: <BREVO_WEBHOOK_SECRET>`
   - Events: sent, delivered, opened/clicked, soft and hard bounce, blocked, spam, unsubscribed, invalid email, error.
3. Send a test from Brevo.

How events are matched to log rows: every email is sent with a unique id in the `X-Mailin-custom` header, which is stored in `RegistrationEmailLog.provider_message_id` and which Brevo repeats in its events. Events with an unknown id (password resets, emails of another deployment on the same Brevo account) are counted as `skipped`.

### 8.3 Debugging email

| Symptom | What to check |
| --- | --- |
| Nothing arrives locally | Is Mailpit (or `aiosmtpd`) running on port 1025, and no `MAIL_SERVER`/`MAIL_PORT`/`MAIL_USE_TLS` in `.env` pointing elsewhere? |
| Log status `failed` | The error message on the log row / backend log (`Failed to send email to ...`): wrong SMTP key, sender not verified, port blocked |
| Status stays `sent` in production | Webhook not set up, wrong URL, or rejected. Check the webhook logs in Brevo and the backend log for `Brevo webhook ...` lines |
| Webhook `401` | Header name or value differs from `X-Brevo-Webhook-Secret` / `BREVO_WEBHOOK_SECRET` |
| Webhook `400` | Body is not JSON, or an event has no `event` field or no identity (`email` / `message-id`) |
| Webhook `503` | `BREVO_WEBHOOK_SECRET` is empty |
| Webhook `200` with `"skipped"` > 0 | Unknown event type, or no log row with the event's `X-Mailin-custom` id (password reset, another deployment's email). The response says how many events were `updated` and `skipped`, the log line `Brevo webhook processed` also the reasons |
| Status `blocked` or `bounced` | Brevo → Transactional → Logs shows the reason; check sender domain authentication (SPF/DKIM) |

Brevo cannot reach `localhost`. To test the webhook locally, send an event yourself with the `provider_message_id` of a registration email log row (for example after a local test payment), or expose your backend with a tunnel such as `ngrok http 5000` and point a test webhook in Brevo at it:

```bash
curl -X POST http://localhost:5000/api/race/registration/brevo/webhook/ \
  -H "Content-Type: application/json" \
  -H "X-Brevo-Webhook-Secret: dev-brevo-secret" \
  -d '{"event":"delivered","email":"racer@example.com","X-Mailin-custom":"<provider_message_id of the log row>","date":"2026-03-13T10:00:00Z"}'
```

## 9) Logging and troubleshooting

### 9.1 Logging

Every request gets a correlation id: an incoming `X-Request-ID` header is reused, otherwise one is generated. It is returned in the `X-Request-ID` response header and included in every log line of that request. With `LOG_REQUESTS = True` in `app/config.py` (the default) and `LOG_LEVEL` at `INFO` or lower, each request ends with a line like:

```text
[2026-02-23 10:12:34,567] INFO in app [request_id=5db4...]: request_completed method=POST path=/api/race/registration/stripe/webhook/ status=200 duration_ms=32.17 remote_addr=127.0.0.1
```

On the frontend, `VITE_DEBUG_MODE=true` turns on debug output in the browser console.

### 9.2 Troubleshooting

| Problem | What to check |
| --- | --- |
| CORS errors in the browser | `CORS_ORIGINS` matches the frontend origin exactly; restart the backend after changing it |
| Logged out after reload / refresh fails in production | `FLASK_CONFIG` is `ProductionConfig` and `JWT_COOKIE_SECURE`/`JWT_COOKIE_SAMESITE` are not overridden when frontend and backend are on different domains; HTTPS on both |
| Auth redirect loop | `VITE_API_URL` points to the right backend (and the frontend was rebuilt after changing it) |
| Production backend does not start | Deploy log: `Unsafe production signing secrets` `Missing required STRIPE_<MODE>_RESTRICTED_KEY`, or `Invalid Stripe configuration` (a key doesn't match `STRIPE_MODE`; the message names the variable) |
| Map does not load | `VITE_MAPY_API_KEY` set and valid |
| Location not available on phones | Browser geolocation works only over HTTPS (or on `localhost`) and needs the user's permission |
| Photo upload rejected | `413`: larger than `MAX_CONTENT_LENGTH`; `400`: not a valid image (extension, MIME type and content are checked) |
| Photos disappear after a deploy | `IMAGE_UPLOAD_FOLDER` is not on a persistent disk |
| Deep link returns 404 on Render | Rewrite rule `/*` → `/index.html` missing on the static site |
| Payments or emails | See [7.3](#73-local-testing-and-debugging) and [8.3](#83-debugging-email) |
