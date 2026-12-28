import pytest

from app import create_app
from app.config import DEV_JWT_SECRET_KEY, DEV_SECRET_KEY, Config


def test_production_config_rejects_unset_signing_secrets():
    """Production config must not start when the signing secrets are not set."""
    class ProductionConfig(Config):
        SECRET_KEY = ""
        JWT_SECRET_KEY = ""
        STRIPE_RESTRICTED_KEY = "rk_test_123"

    with pytest.raises(RuntimeError, match="Unsafe production signing secrets: SECRET_KEY, JWT_SECRET_KEY"):
        create_app(ProductionConfig)


def test_production_config_rejects_dev_signing_secrets():
    """Production config must not start with the development fallback secrets."""
    class ProductionConfig(Config):
        SECRET_KEY = DEV_SECRET_KEY
        JWT_SECRET_KEY = DEV_JWT_SECRET_KEY
        STRIPE_RESTRICTED_KEY = "rk_test_123"

    with pytest.raises(RuntimeError, match="Unsafe production signing secrets"):
        create_app(ProductionConfig)


def test_production_config_rejects_weak_signing_secrets():
    """Production config must reject signing secrets that are too short or obviously weak."""
    class ProductionConfig(Config):
        SECRET_KEY = "short-secret"
        JWT_SECRET_KEY = "another-weak-secret"
        STRIPE_RESTRICTED_KEY = "rk_test_123"

    with pytest.raises(RuntimeError, match="strong values"):
        create_app(ProductionConfig)


def test_production_config_allows_strong_signing_secrets():
    """Production config starts when signing secrets and Stripe key are configured."""
    class ProductionConfig(Config):
        SECRET_KEY = "x7P7YNj5jHk5M5Q2aD6nL9sWmB8vC1uT"
        JWT_SECRET_KEY = "g7qT2xFz9mVnL4cP8sR6dK1wH3jY5nQx"
        STRIPE_RESTRICTED_KEY = "rk_test_123"

    app = create_app(ProductionConfig)
    assert app is not None


STRONG_SECRET = "x7P7YNj5jHk5M5Q2aD6nL9sWmB8vC1uT"
STRONG_JWT_SECRET = "g7qT2xFz9mVnL4cP8sR6dK1wH3jY5nQx"


def _stripe_config(mode, restricted="", publishable=""):
    class ProductionConfig(Config):
        SECRET_KEY = STRONG_SECRET
        JWT_SECRET_KEY = STRONG_JWT_SECRET
        STRIPE_MODE = mode
        STRIPE_RESTRICTED_KEY = restricted
        STRIPE_PUBLISHABLE_KEY = publishable

    return ProductionConfig


def test_production_config_names_the_missing_key_of_the_selected_mode():
    """The startup error names the variable to set for the current STRIPE_MODE."""
    with pytest.raises(RuntimeError, match="STRIPE_LIVE_RESTRICTED_KEY"):
        create_app(_stripe_config("live"))


@pytest.mark.parametrize(
    "mode, restricted, publishable, message",
    [
        ("live", "rk_test_123", "pk_live_123", "STRIPE_LIVE_RESTRICTED_KEY is a test key but STRIPE_MODE is live"),
        ("live", "rk_live_123", "pk_test_123", "STRIPE_LIVE_PUBLISHABLE_KEY is a test key but STRIPE_MODE is live"),
        ("test", "sk_live_123", "pk_test_123", "STRIPE_TEST_RESTRICTED_KEY is a live key but STRIPE_MODE is test"),
        ("test", "pk_test_123", "pk_test_123", "STRIPE_TEST_RESTRICTED_KEY is not a Stripe key"),
        ("test", "rk_test_123", "whsec_123", "STRIPE_TEST_PUBLISHABLE_KEY is not a Stripe key"),
        ("production", "rk_live_123", "pk_live_123", "STRIPE_MODE must be 'test' or 'live'"),
    ],
)
def test_stripe_keys_must_match_stripe_mode(mode, restricted, publishable, message):
    """A key of the other mode, or of the wrong kind, stops the app from starting."""
    with pytest.raises(RuntimeError, match=message):
        create_app(_stripe_config(mode, restricted, publishable))


def test_stripe_keys_are_checked_outside_production_too():
    """Development also refuses a key that doesn't match STRIPE_MODE."""
    class DevelopmentConfig(Config):
        STRIPE_MODE = "test"
        STRIPE_RESTRICTED_KEY = "rk_live_123"

    with pytest.raises(RuntimeError, match="is a live key"):
        create_app(DevelopmentConfig)


@pytest.mark.parametrize("mode", ["test", "live"])
def test_production_config_starts_with_keys_of_the_selected_mode(mode):
    """Matching restricted (rk_ or sk_) and publishable keys pass the check."""
    app = create_app(_stripe_config(mode, f"rk_{mode}_123", f"pk_{mode}_123"))
    assert app.config["STRIPE_MODE"] == mode
    assert create_app(_stripe_config(mode, f"sk_{mode}_123")) is not None


def test_stripe_mode_selects_the_matching_key_set(monkeypatch):
    """Config reads STRIPE_TEST_* or STRIPE_LIVE_* depending on STRIPE_MODE."""
    import importlib

    import app.config as config_module

    for mode in ("test", "live"):
        upper = mode.upper()
        monkeypatch.setenv(f"STRIPE_{upper}_RESTRICTED_KEY", f"rk_{mode}_abc")
        monkeypatch.setenv(f"STRIPE_{upper}_PUBLISHABLE_KEY", f"pk_{mode}_abc")
        monkeypatch.setenv(f"STRIPE_{upper}_WEBHOOK_SECRET", f"whsec_{mode}")

    try:
        monkeypatch.setenv("STRIPE_MODE", "Live")
        reloaded = importlib.reload(config_module)
        assert reloaded.Config.STRIPE_MODE == "live"
        assert reloaded.Config.STRIPE_RESTRICTED_KEY == "rk_live_abc"
        assert reloaded.Config.STRIPE_PUBLISHABLE_KEY == "pk_live_abc"
        assert reloaded.Config.STRIPE_WEBHOOK_SECRET == "whsec_live"

        monkeypatch.delenv("STRIPE_MODE")
        reloaded = importlib.reload(config_module)
        assert reloaded.Config.STRIPE_MODE == "test"
        assert reloaded.Config.STRIPE_RESTRICTED_KEY == "rk_test_abc"
        assert reloaded.Config.STRIPE_WEBHOOK_SECRET == "whsec_test"
    finally:
        monkeypatch.undo()
        importlib.reload(config_module)


def test_legacy_stripe_variables_are_reported(monkeypatch, caplog):
    """Old unprefixed variables are no longer read, so a set one is logged."""
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_old")

    with caplog.at_level("WARNING"):
        create_app(_stripe_config("test", "rk_test_123"))

    assert "variable=STRIPE_WEBHOOK_SECRET is no longer read" in caplog.text
