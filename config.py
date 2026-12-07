"""
Application Configuration Module

This module centralizes all configuration settings and environment variables
for Gmail Read Later. It provides a single source of truth
for configuration values that are used across multiple modules.

Environment Variables (local `.env`):
    FLASK_SECRET_KEY: Secret key for Flask session management. Required
        unless FLASK_DEBUG is on and ALLOWED_USER_EMAIL is unset.
    FLASK_DEBUG: Enable/disable Flask debug mode (default False)
    MEDIA_ARCHIVE_LABEL: Gmail label for the hierarchical archive
        (default "Media Archive")
    READ_LATER_LABEL: Gmail label for the reading list (default "Read Later")
    APP_LOG_LEVEL: Logging level (default INFO)
    MESSAGES_PER_PAGE: Messages rendered per pagination chunk (default 100)
    GMAIL_API_TIMEOUT: Socket timeout in seconds per Gmail request
        (default 60)
    GMAIL_MAX_RETRIES: Retry attempts for failed API calls (default 5)
    GMAIL_CACHE_TTL: Cache time-to-live in seconds (default 900)
    PORT: Listen port (default 5000). Change it locally when 5000 is taken;
        Cloud Run sets it on its own.

Environment Variables (deployment only — set on Cloud Run, not in `.env`):
    ALLOWED_USER_EMAIL: Enables the app-level auth gate. When set, every
        route requires a session authenticated as this Google account.
        Required whenever the app looks internet-facing: TOKEN_GCS_BUCKET,
        an https APP_BASE_URL, SECURE_COOKIES, a non-loopback HOST, or
        K_SERVICE (which Cloud Run sets on every service).
    APP_BASE_URL: Public base URL. Drives the OAuth redirect URI instead of
        the request host.
    HOST: Bind address ("0.0.0.0" in the container image, which gunicorn
        binds; default "127.0.0.1"). FLASK_DEBUG must be off unless it is
        loopback.
    SECURE_COOKIES: Marks the session cookie Secure (default False)
    CREDENTIALS_FILE: Path to the OAuth client JSON, a Secret Manager mount
        when deployed. Unset locally: the app then uses the one
        client_secret_*.json in the working directory
    TOKEN_FILE: Path to the local token file (default "token.json"); ignored
        when TOKEN_GCS_BUCKET is set
    TOKEN_GCS_BUCKET: Switches token storage from a local file to a GCS
        object in this bucket
"""

import ipaddress
import os

from dotenv import load_dotenv

# Released version, shown in the page footer. Bump this when cutting a
# CHANGELOG release; test_version_matches_newest_changelog_release keeps the
# two in step.
__version__ = "1.2.2"

# Load environment variables from .env file
load_dotenv()


def _is_loopback(host):
    """True when a bind address is reachable from this machine only."""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class Config:
    """
    Application configuration class.

    This class loads and validates all configuration settings from environment
    variables. It provides typed access to configuration values and sensible
    defaults for all settings.
    """

    # Flask Configuration
    FLASK_DEBUG = os.getenv("FLASK_DEBUG", "False").lower() == "true"
    _secret_key = os.getenv("FLASK_SECRET_KEY")
    # ALLOWED_USER_EMAIL: when set, every route requires a session
    # authenticated as this Google account (the app-level auth gate).
    # Read early because it gates the debug secret-key fallback below.
    # Stripped: when sourced from a Secret Manager secret a stray trailing
    # newline is easy to introduce and would silently break the gate match.
    ALLOWED_USER_EMAIL = (os.getenv("ALLOWED_USER_EMAIL") or "").strip() or None

    # Secret key resolution. The hardcoded debug fallback is only safe when
    # the app is NOT internet-facing: with the auth gate enabled, a known
    # signing key would let anyone forge an owner session cookie.
    if _secret_key:
        SECRET_KEY = _secret_key
    elif FLASK_DEBUG and not ALLOWED_USER_EMAIL:
        SECRET_KEY = "dev-secret-key-for-debug-only"
    elif ALLOWED_USER_EMAIL:
        raise ValueError(
            "FLASK_SECRET_KEY is required when ALLOWED_USER_EMAIL is set "
            "(the auth gate must not run on the known debug signing key)."
        )
    else:
        raise ValueError(
            "FLASK_SECRET_KEY environment variable is required in production. "
            "Set FLASK_DEBUG=true for development or provide a secure secret key."
        )
    PORT = int(os.getenv("PORT", "5000"))

    # Deployment configuration (Cloud Run)
    # HOST: bind address for the dev server ("0.0.0.0" in containers)
    HOST = os.getenv("HOST") or "127.0.0.1"
    # APP_BASE_URL: public https base URL; drives the OAuth redirect URI
    APP_BASE_URL = (os.getenv("APP_BASE_URL") or "").strip() or None
    # SECURE_COOKIES: mark session cookies Secure (https-only deployments)
    SECURE_COOKIES = os.getenv("SECURE_COOKIES", "False").lower() == "true"
    # Credential/token locations (Secret Manager mount + GCS on Cloud Run)
    CREDENTIALS_FILE = os.getenv("CREDENTIALS_FILE") or None
    TOKEN_FILE = os.getenv("TOKEN_FILE", "token.json")
    TOKEN_GCS_BUCKET = os.getenv("TOKEN_GCS_BUCKET") or None

    # The gate is opt-in, so a deployment that lost ALLOWED_USER_EMAIL
    # (an empty secret version, a dropped --set-secrets mapping) would serve
    # the mailbox to anyone, and the login alert would never fire because
    # nobody signs in. Refuse to start when anything says the app is
    # internet-facing but the gate is off. There is deliberately no opt-out:
    # an ungated app belongs on loopback only. K_SERVICE is Cloud Run's own
    # marker, and the Dockerfile sets HOST to what gunicorn binds, so a
    # deployment that bypasses scripts/deploy.sh is still caught.
    _public_signals = [
        name
        for name, present in (
            ("K_SERVICE", os.getenv("K_SERVICE")),
            ("TOKEN_GCS_BUCKET", TOKEN_GCS_BUCKET),
            (
                "APP_BASE_URL (https)",
                (APP_BASE_URL or "").lower().startswith("https://"),
            ),
            ("SECURE_COOKIES", SECURE_COOKIES),
            ("HOST (not loopback)", not _is_loopback(HOST)),
        )
        if present
    ]
    if _public_signals and not ALLOWED_USER_EMAIL:
        raise ValueError(
            "ALLOWED_USER_EMAIL is required when the app is internet-facing "
            f"(found {', '.join(_public_signals)}). Set it to enable the auth "
            "gate, or run on a loopback HOST."
        )
    # Flask's interactive debugger executes arbitrary Python for whoever
    # reaches it, so it must never listen beyond this machine.
    if FLASK_DEBUG and not _is_loopback(HOST):
        raise ValueError(
            f"FLASK_DEBUG must be off when HOST is not loopback (HOST={HOST})."
        )

    # Gmail Label Configuration
    MEDIA_ARCHIVE_LABEL = os.getenv("MEDIA_ARCHIVE_LABEL", "Media Archive")
    READ_LATER_LABEL = os.getenv("READ_LATER_LABEL", "Read Later")

    # Gmail System Labels (not configurable)
    UNREAD_LABEL = "UNREAD"
    INBOX_LABEL = "INBOX"
    TRASH_LABEL = "TRASH"
    SPAM_LABEL = "SPAM"

    # Logging Configuration
    LOG_LEVEL = os.getenv("APP_LOG_LEVEL", "INFO")

    # UI Configuration
    # Messages rendered per page in folder views; further chunks load on
    # scroll via the fragment endpoint
    MESSAGES_PER_PAGE = int(os.getenv("MESSAGES_PER_PAGE", "100"))

    # Gmail API Configuration
    GMAIL_API_TIMEOUT = int(os.getenv("GMAIL_API_TIMEOUT", "60"))
    GMAIL_MAX_RETRIES = int(os.getenv("GMAIL_MAX_RETRIES", "5"))
    GMAIL_CACHE_TTL = int(
        os.getenv("GMAIL_CACHE_TTL", "900")
    )  # 15 minutes (900 seconds)

    @classmethod
    def validate(cls):
        """
        Validate configuration settings.

        Raises:
            ValueError: If any required configuration is invalid
        """
        if cls.GMAIL_API_TIMEOUT <= 0:
            raise ValueError("GMAIL_API_TIMEOUT must be positive")
        if cls.GMAIL_MAX_RETRIES < 0:
            raise ValueError("GMAIL_MAX_RETRIES must be non-negative")
        if cls.GMAIL_CACHE_TTL < 0:
            raise ValueError("GMAIL_CACHE_TTL must be non-negative")
        if cls.MESSAGES_PER_PAGE <= 0:
            raise ValueError("MESSAGES_PER_PAGE must be positive")

    @classmethod
    def get_summary(cls):
        """
        Get a summary of current configuration (for logging).

        Returns:
            dict: Configuration summary (without sensitive values)
        """
        return {
            "debug": cls.FLASK_DEBUG,
            "port": cls.PORT,
            "media_archive_label": cls.MEDIA_ARCHIVE_LABEL,
            "read_later_label": cls.READ_LATER_LABEL,
            "log_level": cls.LOG_LEVEL,
            "gmail_timeout": cls.GMAIL_API_TIMEOUT,
            "gmail_retries": cls.GMAIL_MAX_RETRIES,
            "cache_ttl": cls.GMAIL_CACHE_TTL,
        }


# Validate configuration on module load
Config.validate()
