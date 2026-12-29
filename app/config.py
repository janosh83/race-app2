"""Application configuration.

Only values that are secret or differ between deployments are read from the
environment. Everything else is a plain class attribute: change it here, or
override it in DevelopmentConfig / ProductionConfig.
"""
import os
from datetime import timedelta

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

# Variables that should be set in every production deployment. A missing one
# is logged as a config_safety_check warning at startup.
PRODUCTION_ENV_VARS = (
    "DATABASE_URL",
    "CORS_ORIGINS",
    "MAIL_USERNAME",
    "MAIL_PASSWORD",
    "MAIL_DEFAULT_SENDER",
    "BREVO_WEBHOOK_SECRET",
    "STRIPE_MODE",
)

STRIPE_MODES = ("test", "live")
# Variables from before STRIPE_MODE; set ones are reported at startup.
LEGACY_STRIPE_ENV_VARS = (
    "STRIPE_RESTRICTED_KEY",
    "STRIPE_PUBLISHABLE_KEY",
    "STRIPE_WEBHOOK_SECRET",
)


def env_str(name, default=""):
    return os.environ.get(name, default).strip()


def env_bool(name, default):
    value = os.environ.get(name)
    if value is None or not value.strip():
        return default
    return value.strip().lower() == "true"


def env_int(name, default):
    value = os.environ.get(name)
    if value is None or not value.strip():
        return default
    return int(value)


def env_list(name):
    """Comma- or semicolon-separated list."""
    return [item.strip() for item in env_str(name).replace(";", ",").split(",") if item.strip()]


class Config:
    # --- Secrets (environment only) ---
    # Empty when unset: ProductionConfig then refuses to start, while
    # DevelopmentConfig and TestConfig fall back to fixed dev values.
    SECRET_KEY = env_str("SECRET_KEY")
    JWT_SECRET_KEY = env_str("JWT_SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = env_str("DATABASE_URL") or "sqlite:///app.db"
    MAIL_USERNAME = env_str("MAIL_USERNAME")
    MAIL_PASSWORD = env_str("MAIL_PASSWORD")
    BREVO_WEBHOOK_SECRET = env_str("BREVO_WEBHOOK_SECRET")

    # Stripe: both key sets can be set side by side; STRIPE_MODE picks the one
    # in use (default test), so going live means changing a single value.
    # create_app() refuses to start on an unknown mode or a key of the other mode.
    STRIPE_MODE = (env_str("STRIPE_MODE") or "test").lower()
    _STRIPE_PREFIX = "STRIPE_LIVE_" if STRIPE_MODE == "live" else "STRIPE_TEST_"
    STRIPE_RESTRICTED_KEY = env_str(_STRIPE_PREFIX + "RESTRICTED_KEY")
    STRIPE_PUBLISHABLE_KEY = env_str(_STRIPE_PREFIX + "PUBLISHABLE_KEY")
    STRIPE_WEBHOOK_SECRET = env_str(_STRIPE_PREFIX + "WEBHOOK_SECRET")

    # --- Per-deployment settings (environment, with defaults) ---
    CORS_ORIGINS = env_list("CORS_ORIGINS") or ["http://localhost:5173"]
    FRONTEND_URL = CORS_ORIGINS[0]
    # Marks this deployment's Stripe payments, because every deployment sharing
    # a Stripe account receives the webhooks of all of them. Must be unique.
    INSTANCE_ID = env_str("INSTANCE_ID") or FRONTEND_URL
    MAIL_DEFAULT_SENDER = env_str("MAIL_DEFAULT_SENDER") or "noreply@raceapp.com"
    # Branding in emails. SUPPORT_EMAIL is the contact address for races
    # without their own; EMAIL_LOGO_URL must be a public image URL.
    APP_NAME = env_str("APP_NAME") or "Race App"
    SUPPORT_EMAIL = env_str("SUPPORT_EMAIL")
    EMAIL_LOGO_URL = env_str("EMAIL_LOGO_URL") or f"{FRONTEND_URL}/logo192.png"
    ADMIN_EMAIL = env_str("ADMIN_EMAIL")
    REGISTRATION_ADMIN_EMAILS = env_list("REGISTRATION_ADMIN_EMAILS")
    IMAGE_UPLOAD_FOLDER = env_str("IMAGE_UPLOAD_FOLDER") or os.path.join(BASE_DIR, "static", "images")
    LOG_LEVEL = env_str("LOG_LEVEL") or "INFO"

    # SMTP server: Brevo by default; DevelopmentConfig points at the local sink.
    MAIL_SERVER = env_str("MAIL_SERVER") or "smtp-relay.brevo.com"
    MAIL_PORT = env_int("MAIL_PORT", 587)
    MAIL_USE_TLS = env_bool("MAIL_USE_TLS", True)

    # Refresh cookie: Lax over plain HTTP locally. ProductionConfig switches to
    # Secure + SameSite=None for a frontend on a separate HTTPS domain.
    JWT_COOKIE_SECURE = env_bool("JWT_COOKIE_SECURE", False)
    JWT_COOKIE_SAMESITE = env_str("JWT_COOKIE_SAMESITE") or "Lax"

    # --- Fixed application settings (code only) ---
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    JWT_ACCESS_TOKEN_EXPIRES = timedelta(minutes=30)
    JWT_REFRESH_TOKEN_EXPIRES = timedelta(days=30)
    # After rotation the previous refresh token stays usable this long, so
    # concurrent refreshes or a lost refresh response don't log the user out.
    JWT_REFRESH_GRACE_PERIOD = timedelta(seconds=60)
    JWT_TOKEN_LOCATION = ["headers", "cookies"]
    JWT_COOKIE_HTTPONLY = True
    JWT_COOKIE_PATH = "/"
    JWT_REFRESH_COOKIE_PATH = "/"
    JWT_COOKIE_CSRF_PROTECT = False

    MAIL_USE_SSL = False
    MAIL_TIMEOUT = 10  # seconds to wait for the SMTP server
    BREVO_WEBHOOK_SECRET_HEADER = "X-Brevo-Webhook-Secret"

    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # upload limit, bytes
    LOG_REQUESTS = True


DEV_SECRET_KEY = "dev-secret-key"
DEV_JWT_SECRET_KEY = "dev-jwt-secret"


class TestConfig(Config):
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    TESTING = True
    SECRET_KEY = Config.SECRET_KEY or DEV_SECRET_KEY
    JWT_SECRET_KEY = Config.JWT_SECRET_KEY or DEV_JWT_SECRET_KEY


class DevelopmentConfig(Config):
    DEBUG = True
    SECRET_KEY = Config.SECRET_KEY or DEV_SECRET_KEY
    JWT_SECRET_KEY = Config.JWT_SECRET_KEY or DEV_JWT_SECRET_KEY
    # Local SMTP sink: mailpit (web inbox at http://localhost:8025)
    # or python -m aiosmtpd -n -l localhost:1025
    MAIL_SERVER = env_str("MAIL_SERVER") or "localhost"
    MAIL_PORT = env_int("MAIL_PORT", 1025)
    MAIL_USE_TLS = env_bool("MAIL_USE_TLS", False)


class ProductionConfig(Config):
    DEBUG = False
    JWT_COOKIE_SECURE = env_bool("JWT_COOKIE_SECURE", True)
    JWT_COOKIE_SAMESITE = env_str("JWT_COOKIE_SAMESITE") or "None"
