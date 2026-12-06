"""
Gmail Read Later - Flask Web Application

This module provides the main Flask application for browsing and managing Gmail
emails. It serves as the entry point and handles all HTTP routing, request
processing, and response formatting.

Features:
    - Hierarchical label navigation for organized email browsing
    - Read Later email list management
    - Individual email viewing with HTML content rendering
    - Single and bulk operations for email management
    - RESTful API endpoints for frontend interactions
    - CSRF protection via Flask-WTF (session-based, non-expiring tokens)
    - Dynamic OAuth redirect URIs based on the request host

Security:
    - CSRF protection on all POST endpoints (requires X-CSRFToken header)
    - HTML content sanitized via bleach in gmail_manager.py
    - App-level auth gate (ALLOWED_USER_EMAIL) restricting every route to
      the owner's Google account when deployed; OAuth login CSRF-protected
      by session state; session expiry + logout
    - Security response headers (CSP, X-Frame-Options, nosniff, Referrer)
    - Generic error responses; internal exception text is logged, not shown

Architecture:
    - @api_handler / @page_handler decorators centralize Gmail init and
      error handling for API and HTML routes respectively
    - Lazy, lock-guarded Gmail service initialization on first request
    - AuthorizationRequired exception triggers OAuth flow redirect
    - Template caching disabled for development

Routes:
    Authentication Routes:
        GET  /authorize      - Initiate OAuth 2.0 flow
        GET  /oauth2callback - Handle OAuth callback from Google
        POST /logout         - Clear the session

    Page Routes:
        GET /                           - Home page with browse options
        GET /browse/<browse_type>       - Browse Media Archive or Read Later
        GET /hierarchy/<label_path>     - Hierarchical label navigation
        GET /message/<message_id>       - View individual email

    API Routes (Single Operations):
        POST /api/mark-read/<message_id>        - Mark as read
        POST /api/mark-unread/<message_id>      - Mark as unread
        POST /api/add-read-later/<message_id>   - Add Read Later label
        POST /api/remove-read-later/<message_id> - Remove Read Later label
        POST /api/delete/<message_id>           - Delete (trash) message
        GET  /api/message/<message_id>/status   - Get read/label status

    API Routes (Bulk Operations):
        POST /api/bulk/mark-read    - Bulk mark as read
        POST /api/bulk/mark-unread  - Bulk mark as unread
        POST /api/bulk/add-label    - Bulk add label
        POST /api/bulk/remove-label - Bulk remove label
        POST /api/bulk/delete       - Bulk delete (trash)

Usage:
    python app.py

    The application runs on http://127.0.0.1:5000 by default.
    Configure via environment variables (see config.py).
    OAuth redirect URIs are generated from the request host and must be
    registered in Google Cloud Console.
"""

import errno
import http.client
import os
import re
import secrets
import socket
import ssl
import threading
from datetime import timedelta
from functools import wraps
from typing import Callable, List, Optional, Tuple
from flask import (
    Flask,
    g,
    render_template,
    jsonify,
    request,
    redirect,
    session,
    url_for,
)
from flask_wtf.csrf import CSRFProtect
import google.auth.exceptions
from googleapiclient.errors import HttpError
import httplib2
from werkzeug.middleware.proxy_fix import ProxyFix
from gmail_auth import GmailAuthenticator
from gmail_manager import GmailManager, is_rate_limit_error
from token_store import make_token_store, make_epoch_store
from logger import AppLogger
from config import Config, __version__ as APP_VERSION
from exceptions import (
    GmailAppError,
    GmailAPIError,
    ValidationError,
    AuthenticationError,
    ErrorMessages,
)

app = Flask(__name__)
app.config["SECRET_KEY"] = Config.SECRET_KEY
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0  # Disable static file caching
app.config["WTF_CSRF_TIME_LIMIT"] = None  # CSRF tokens don't expire (session-based)

# Session cookie hardening (Secure only on https deployments)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = Config.SECURE_COOKIES
# Sessions expire, so a leaked cookie doesn't grant access indefinitely
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=7)

# Behind Cloud Run's proxy, trust X-Forwarded-Proto for https detection.
# NOT x_host: Cloud Run does not strip a client-supplied X-Forwarded-Host,
# so trusting it would let a caller spoof request.host.
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)

# Initialize CSRF protection
csrf = CSRFProtect(app)

# Disable template caching completely
app.config["TEMPLATES_AUTO_RELOAD"] = True
app.jinja_env.auto_reload = True
app.jinja_env.cache = {}

authenticator = GmailAuthenticator(
    credentials_file=Config.CREDENTIALS_FILE,
    token_file=Config.TOKEN_FILE,
    token_store=make_token_store(),
    request_timeout=Config.GMAIL_API_TIMEOUT,
)
service = None
gmail_manager = None
_gmail_init_lock = threading.Lock()
logger = AppLogger(os.path.splitext(os.path.basename(__file__))[0]).get_logger()

# Session epoch: a persisted integer stamped into each session at login and
# checked by the auth gate. "Sign out everywhere" bumps it, so every existing
# session (carrying an older epoch) is invalidated without rotating the
# cookie-signing secret / redeploying. Cached in memory to avoid a store read
# per request — the service runs a single instance (max-instances=1), so the
# cache stays coherent; it's (re)loaded from the store on cold start.
_epoch_store = make_epoch_store()
_epoch_lock = threading.Lock()
_session_epoch = None


def _load_epoch():
    """Read the epoch from the store, defaulting to 0 when absent/malformed."""
    raw = _epoch_store.load()
    try:
        return int(raw) if raw else 0
    except (TypeError, ValueError):
        return 0


def get_session_epoch():
    """Current session epoch, loaded from the store once then cached."""
    global _session_epoch
    if _session_epoch is None:
        with _epoch_lock:
            if _session_epoch is None:
                _session_epoch = _load_epoch()
    return _session_epoch


def bump_session_epoch():
    """Invalidate all sessions by incrementing the persisted epoch + cache."""
    global _session_epoch
    with _epoch_lock:
        base = _session_epoch if _session_epoch is not None else _load_epoch()
        _session_epoch = base + 1
        _epoch_store.save(str(_session_epoch))
    return _session_epoch


def csp_nonce():
    """Per-request CSP nonce, generated once and memoized on flask.g.

    Both the template context (inline <script nonce=...>) and the CSP
    response header read this, so they always agree for a given request.
    """
    if not hasattr(g, "csp_nonce"):
        g.csp_nonce = secrets.token_urlsafe(16)
    return g.csp_nonce


@app.context_processor
def inject_globals():
    """Expose template globals: the auth-gate flag (so the sign-out control
    shows only when there's a session to sign out of), the per-request CSP
    nonce that inline <script> blocks must carry, and the app version shown
    in the footer."""
    return {
        "auth_gate_enabled": bool(Config.ALLOWED_USER_EMAIL),
        "csp_nonce": csp_nonce(),
        "app_version": APP_VERSION,
    }


@app.after_request
def add_header(response):
    """
    Add headers to prevent browser caching of HTML pages.

    This ensures that users always see the latest version of pages,
    especially important during development and when data changes frequently.
    Static files (CSS, JS) are still cached normally.
    """
    if response.content_type and "text/html" in response.content_type:
        response.headers["Cache-Control"] = (
            "no-store, no-cache, must-revalidate, post-check=0, pre-check=0, max-age=0"
        )
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "-1"

    # Security response headers (defense-in-depth). script-src uses a
    # per-request nonce (no 'unsafe-inline'), so only our own inline
    # <script nonce=...> blocks run. style-src keeps 'unsafe-inline'
    # because sanitized email bodies carry inline styles; img-src permits
    # https/data so those bodies still render; frame-ancestors blocks
    # clickjacking.
    #
    # frame-src 'self' is declared for explicitness only. A srcdoc iframe is
    # governed by CSP inheritance from this document, not by a frame-src match
    # against its about:srcdoc URL, so this directive does not gate email
    # rendering in either direction — do not treat it as the control that
    # makes the iframe work. frame-ancestors 'none' is a different directive
    # and still applies: it stops others framing us.
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "img-src 'self' https: data:; "
        "style-src 'self' 'unsafe-inline'; "
        f"script-src 'self' 'nonce-{csp_nonce()}'; "
        "frame-src 'self'; "
        "base-uri 'self'; "
        "object-src 'none'; "
        "frame-ancestors 'none'"
    )
    return response


def get_redirect_uri():
    """
    Resolve the OAuth redirect URI.

    Uses APP_BASE_URL when configured (Cloud Run: a stable https URL);
    otherwise falls back to the incoming request host for local dev.
    The resulting URI must be registered in Google Cloud Console.
    """
    if Config.APP_BASE_URL:
        return f"{Config.APP_BASE_URL.rstrip('/')}/oauth2callback"
    # Local dev fallback: honor the request scheme (http for the dev server)
    return f"{request.scheme}://{request.host}/oauth2callback"


# Endpoints reachable without an authenticated session: the OAuth flow
# itself, logout, and static assets
AUTH_EXEMPT_ENDPOINTS = {"authorize", "oauth2callback", "logout", "static"}

# Gmail message ids are hexadecimal; used to reject junk /message/<id>
# requests (e.g. from relative image URLs in email bodies) before any API call
_VALID_MESSAGE_ID = re.compile(r"[0-9a-fA-F]+")


@app.before_request
def enforce_auth_gate():
    """
    App-level auth gate for public deployments.

    When ALLOWED_USER_EMAIL is set (Cloud Run), every non-exempt request
    must carry a session authenticated as that Google account — the OAuth
    sign-in doubles as the app login. Unset (local dev), the gate is off.
    """
    if not Config.ALLOWED_USER_EMAIL:
        return None
    if request.endpoint in AUTH_EXEMPT_ENDPOINTS:
        return None

    user = session.get("authenticated_user")
    if user and user.lower() == Config.ALLOWED_USER_EMAIL.lower():
        # "Sign out everywhere" bumps the epoch; a session stamped with an
        # older one is stale and must re-authenticate.
        if session.get("session_epoch") == get_session_epoch():
            return None
        logger.info("Rejecting session with stale epoch (signed out everywhere)")
        session.clear()
        if request.path.startswith("/api/"):
            return api_error("Authentication required", 401)
        return redirect(url_for("authorize"))

    if user:
        logger.warning(f"Rejected request from non-owner session: {user}")
        if request.path.startswith("/api/"):
            return api_error("Forbidden", 403)
        return render_template("error.html", error="This app is private."), 403

    if request.path.startswith("/api/"):
        return api_error("Authentication required", 401)
    return redirect(url_for("authorize"))


@app.route("/authorize")
def authorize():
    """Initiate OAuth 2.0 authorization flow."""
    redirect_uri = get_redirect_uri()
    logger.info(f"Starting OAuth flow with redirect_uri: {redirect_uri}")

    try:
        authorization_url, state = authenticator.get_authorization_url(redirect_uri)
        # Store state and redirect_uri in session for callback verification
        session["oauth_state"] = state
        session["oauth_redirect_uri"] = redirect_uri
        return redirect(authorization_url)
    except FileNotFoundError as e:
        logger.error(f"OAuth credentials file not found: {e}")
        return render_template("error.html", error=str(e))


@app.route("/oauth2callback")
def oauth2callback():
    """Handle OAuth 2.0 callback from Google."""
    global service, gmail_manager

    # Login-CSRF defense: the state echoed by Google must match the one this
    # browser's session recorded when it started /authorize. Without this, an
    # attacker could feed the owner a callback URL for the attacker's own
    # completed flow.
    expected_state = session.get("oauth_state")
    if not expected_state or request.args.get("state") != expected_state:
        logger.warning("OAuth callback state mismatch or missing session state")
        return render_template("error.html", error="Invalid sign-in state."), 403

    redirect_uri = session.get("oauth_redirect_uri") or get_redirect_uri()

    try:
        # with an auth gate configured this also verifies WHICH account was
        # authorized before the token is saved
        email = authenticator.handle_oauth_callback(
            request.url, redirect_uri, allowed_email=Config.ALLOWED_USER_EMAIL
        )
    except AuthenticationError as e:
        # Wrong account, or no matching pending flow
        logger.warning(f"OAuth callback rejected: {e}")
        session.pop("oauth_state", None)
        session.pop("oauth_redirect_uri", None)
        return render_template("error.html", error=str(e)), 403
    except Exception as e:
        # Don't leak internal exception text to the caller
        logger.error(f"OAuth callback failed: {e}")
        session.pop("oauth_state", None)
        session.pop("oauth_redirect_uri", None)
        return render_template("error.html", error="Sign-in failed."), 400

    # Session rotation on login: clear() drops every pre-existing key
    # (including the transient oauth_state and any attacker-seeded values),
    # then the writes below emit a freshly-signed session cookie. This
    # defeats session fixation — no pre-login cookie survives sign-in.
    session.clear()
    if email:
        session["authenticated_user"] = email
        # Stamp the current epoch so "sign out everywhere" can invalidate this
        # session later by bumping it.
        session["session_epoch"] = get_session_epoch()
        session.permanent = True
        # Structured, greppable login line: a Cloud Monitoring log-based
        # alert matches "login-event" and emails the owner on every sign-in.
        # remote_addr comes from X-Forwarded-For via ProxyFix on Cloud Run.
        logger.info(
            "login-event authenticated_user=%s ip=%s user_agent=%r",
            email,
            request.remote_addr,
            request.headers.get("User-Agent", "-"),
        )

    # A fresh token means the cached service holds stale credentials; drop it
    # so the next request rebuilds it against the new token.
    with _gmail_init_lock:
        service = None
        gmail_manager = None

    logger.info("OAuth callback successful, redirecting to home")
    return redirect(url_for("index"))


@app.route("/logout", methods=["POST"])
def logout():
    """Clear the session and return to sign-in."""
    session.clear()
    return redirect(url_for("index"))


@app.route("/logout-all", methods=["POST"])
def logout_all():
    """Sign out every device: bump the session epoch (invalidating all
    existing sessions) and clear this one. Requires an authenticated session —
    the gate protects it, so an anonymous caller can't force-log-out the owner.
    """
    bump_session_epoch()
    logger.info("Sign-out-everywhere: session epoch bumped")
    session.clear()
    return redirect(url_for("index"))


class AuthorizationRequired(Exception):
    """Raised when OAuth authorization is needed."""

    pass


def init_gmail():
    """
    Initialize Gmail service and manager with configuration from Config class.

    This function is called lazily on first request to ensure authentication
    happens only when needed.

    Raises:
        AuthorizationRequired: If OAuth authorization is needed
    """
    global service, gmail_manager
    if service is not None:
        return

    # Serialize concurrent first-requests (gunicorn threads after a cold
    # start) so the service is built once and gmail_manager is never
    # observed as None while service is set.
    with _gmail_init_lock:
        if service is not None:
            return

        # Check if authorization is needed before attempting to authenticate
        if authenticator.needs_authorization():
            logger.info("Authorization required, redirecting to OAuth flow")
            raise AuthorizationRequired()

        logger.info("Initializing Gmail service")
        new_service = authenticator.authenticate()
        gmail_manager = GmailManager(
            new_service,
            request_timeout=Config.GMAIL_API_TIMEOUT,
            max_retries=Config.GMAIL_MAX_RETRIES,
            cache_ttl=Config.GMAIL_CACHE_TTL,
        )
        # Publish service LAST: init_gmail's fast-path keys off it, so
        # gmail_manager is always set by the time service is visible.
        service = new_service
        logger.info(
            f"Gmail service initialized successfully with "
            f"timeout: {Config.GMAIL_API_TIMEOUT}s, "
            f"retries: {Config.GMAIL_MAX_RETRIES}, "
            f"cache TTL: {Config.GMAIL_CACHE_TTL}s"
        )


# What the Gmail transport raises when the network fails. httplib2 wraps a
# DNS failure in ServerNotFoundError, and google-auth wraps a failed token
# refresh in TransportError, so neither is an OSError.
_NETWORK_ERRORS = (
    ConnectionError,
    TimeoutError,
    ssl.SSLError,
    socket.gaierror,
    http.client.HTTPException,
    httplib2.ServerNotFoundError,
    google.auth.exceptions.TransportError,
)
# A bare OSError would also catch local file errors, which are not Gmail's
# fault, so only these errno values count.
_NETWORK_ERRNOS = frozenset(
    {errno.ENETUNREACH, errno.ENETDOWN, errno.EHOSTUNREACH, errno.EHOSTDOWN}
)


def describe_gmail_failure(error: Exception) -> Optional[Tuple[str, int]]:
    """
    The owner-facing message and status for a failed Gmail call, or None
    when the error is not one. Messages come from a fixed set; Gmail's own
    error text is logged, never shown.
    """
    if isinstance(error, HttpError):
        if is_rate_limit_error(error):
            return ErrorMessages.RATE_LIMITED, 429
        if error.resp.status >= 500:
            return ErrorMessages.GMAIL_UNAVAILABLE, 502
        return ErrorMessages.GMAIL_REFUSED.format(status=error.resp.status), 502
    if isinstance(error, _NETWORK_ERRORS) or (
        isinstance(error, OSError) and error.errno in _NETWORK_ERRNOS
    ):
        return ErrorMessages.GMAIL_UNREACHABLE, 502
    return None


def page_handler(func: Callable) -> Callable:
    """
    Decorator for HTML page routes: initialize Gmail, then render.

    Redirects to /authorize when authorization is needed; on any other
    failure logs the detail and renders the error page with the message
    describe_gmail_failure() picks, or a generic one (500), so internal
    exception text never reaches the browser.
    """

    @wraps(func)
    def wrapper(*args, **kwargs):
        try:
            init_gmail()
            return func(*args, **kwargs)
        except AuthorizationRequired:
            return redirect(url_for("authorize"))
        except Exception as e:
            logger.error(f"Error in {func.__name__}: {e}")
            message, status = describe_gmail_failure(e) or (
                ErrorMessages.UNEXPECTED,
                500,
            )
            return render_template("error.html", error=message), status

    return wrapper


def _load_message_page(label_path: str, offset: int = 0) -> dict:
    """
    Fetch one pagination chunk of message summaries for a label.

    Returns a dict with the chunk's `summaries`, the label's `total_count`,
    the `next_offset`, and whether there is `more` beyond this chunk. Shared
    by the hierarchy page (offset 0) and the scroll fragment endpoint.
    """
    messages = gmail_manager.get_label_messages(label_path)
    chunk = messages[offset : offset + Config.MESSAGES_PER_PAGE]
    summaries = gmail_manager.get_message_summaries(chunk) if chunk else []
    next_offset = offset + len(chunk)
    return {
        "summaries": summaries,
        "total_count": len(messages),
        "next_offset": next_offset,
        "more": next_offset < len(messages),
    }


@app.route("/")
@page_handler
def index():
    """Home page with browse options"""
    logger.debug("Rendering home page")
    return render_template("index.html")


@app.route("/browse/<browse_type>")
@page_handler
def browse(browse_type):
    """Browse Media Archive or Read Later"""
    logger.info(f"Browsing {browse_type}")
    if browse_type == "media-archive":
        return hierarchy(Config.MEDIA_ARCHIVE_LABEL)
    elif browse_type == "read-later":
        # Use the same hierarchy view for Read Later (handles empty folders)
        return hierarchy(Config.READ_LATER_LABEL)
    logger.warning(f"Invalid browse type requested: {browse_type}")
    return render_template("error.html", error="Invalid browse type"), 404


@app.route("/hierarchy/<path:label_path>")
@page_handler
def hierarchy(label_path):
    """Hierarchical navigation through label structure"""
    logger.info(f"Navigating hierarchy: {label_path}")

    children = gmail_manager.get_immediate_children(label_path)
    page = _load_message_page(label_path, offset=0)
    summaries = page["summaries"]

    unread_count = sum(1 for s in summaries if s.get("is_unread"))
    if page["more"]:
        # Loaded subset can't see all unread; use exact label counts
        counts = gmail_manager.get_label_counts(label_path)
        if counts:
            unread_count = counts.get("messagesUnread", unread_count)

    logger.debug(
        f"Found {len(children)} children and {len(summaries)}/"
        f"{page['total_count']} messages at {label_path}"
    )

    # Build breadcrumbs
    parts = label_path.split("/")
    breadcrumbs = []
    for i in range(len(parts)):
        path = "/".join(parts[: i + 1])
        breadcrumbs.append({"name": parts[i], "path": path})

    return render_template(
        "hierarchy.html",
        current_label=label_path,
        children=children,
        messages=summaries,
        total_count=page["total_count"],
        unread_count=unread_count,
        has_more=page["more"],
        next_offset=page["next_offset"],
        breadcrumbs=breadcrumbs,
        read_later_label=Config.READ_LATER_LABEL,
    )


# Prepended to every email body before it goes into the iframe's srcdoc.
# The email renders as a white "sheet of paper" regardless of how the app
# itself is styled: emails assume a light background, and auto-darkening their
# content is a lossy transform. img/table rules live here rather than in
# style.css because the body is now its own document, which the app's
# stylesheet cannot reach.
MESSAGE_FRAME_PREAMBLE = (
    "<style>"
    "html,body{margin:0}"
    "body{padding:16px;background:#fff;color:#111;"
    "font-family:system-ui,-apple-system,sans-serif;word-wrap:break-word}"
    "img{max-width:100%;height:auto}"
    "table{max-width:100%}"
    "</style>"
)


def build_message_srcdoc(body):
    """Assemble the iframe srcdoc payload: base styling plus the sanitized body.

    Built here rather than concatenated in the template because Jinja escapes
    only the variable it interpolates. A preamble spliced into srcdoc="..."
    inside the template would end the attribute at its first double quote.
    One string, one autoescape.
    """
    return MESSAGE_FRAME_PREAMBLE + (body or "")


@app.route("/message/<message_id>")
@page_handler
def view_message(message_id):
    logger.info(f"Viewing message: {message_id}")
    # Relative URLs in email bodies (e.g. <img src="spacer.gif">) resolve
    # against this page and hit /message/<junk>. Gmail message ids are hex,
    # so reject anything else with a plain 404 — no Gmail API call, no error
    # page, no log spam from a 400 "Invalid id value".
    if not _VALID_MESSAGE_ID.fullmatch(message_id):
        logger.info(f"Rejecting non-Gmail message id: {message_id}")
        return render_template("error.html", error="Message not found."), 404
    message = gmail_manager.get_message_details(message_id)
    return render_template(
        "message.html",
        message=message,
        message_srcdoc=build_message_srcdoc(message.get("body")),
    )


# API helper functions
def api_success(data=None):
    """Return a standardized success response."""
    response = {"success": True}
    if data is not None:
        response["data"] = data
    return jsonify(response)


def api_error(message, status_code=500):
    """Return a standardized error response."""
    return jsonify({"success": False, "error": message}), status_code


def api_bulk_response(operation_name, results):
    """Return a standardized bulk operation response."""
    succeeded = sum(1 for success in results.values() if success)
    failed = len(results) - succeeded
    logger.info(f"Bulk {operation_name}: {succeeded} succeeded, {failed} failed")
    return api_success(
        {
            "results": results,
            "summary": {
                "total": len(results),
                "succeeded": succeeded,
                "failed": failed,
            },
        }
    )


def api_handler(func: Callable) -> Callable:
    """
    Decorator for API endpoints that handles common patterns:
    - Gmail initialization
    - Error handling with standardized responses
    - Logging
    """

    @wraps(func)
    def wrapper(*args, **kwargs):
        try:
            try:
                init_gmail()
                return func(*args, **kwargs)
            except Exception as e:
                # Gmail refused or failed the call, and the manager no longer
                # swallows that into a false success (KI-01, KI-04). Translate
                # it into the app's own hierarchy, so GmailAppError is the one
                # place a status code is decided.
                failure = describe_gmail_failure(e)
                if failure is None:
                    raise
                logger.error(f"Gmail API error in {func.__name__}: {e}")
                message, status = failure
                raise GmailAPIError(
                    message, original_error=e, status_code=status
                ) from e
        except AuthorizationRequired:
            return api_error("Authorization required. Please visit /authorize", 401)
        except ValidationError as e:
            return api_error(e.message, e.status_code)
        except GmailAppError as e:
            logger.error(f"API error in {func.__name__}: {e.message}")
            return api_error(e.message, e.status_code)
        except Exception as e:
            # Log the detail; return a generic message so internal exception
            # text (paths, library internals) never reaches the client.
            logger.error(f"Unexpected error in {func.__name__}: {e}")
            return api_error("An unexpected error occurred.")

    return wrapper


def validate_message_ids(data: dict) -> List[str]:
    """Validate and extract message IDs from request data."""
    if not data:
        raise ValidationError(ErrorMessages.REQUEST_BODY_REQUIRED)
    message_ids = data.get("message_ids", [])
    if not message_ids:
        raise ValidationError(ErrorMessages.NO_MESSAGE_IDS)
    if not isinstance(message_ids, list):
        raise ValidationError(ErrorMessages.MESSAGE_IDS_MUST_BE_ARRAY)
    if len(message_ids) > 100:
        raise ValidationError(ErrorMessages.MAX_BULK_EXCEEDED)
    return message_ids


def validate_label(data: dict) -> str:
    """Validate and extract label from request data."""
    label = data.get("label", "")
    if not label:
        raise ValidationError(ErrorMessages.LABEL_REQUIRED)
    if not isinstance(label, str):
        raise ValidationError(ErrorMessages.LABEL_MUST_BE_STRING)
    return label


@app.route("/api/remove-read-later/<message_id>", methods=["POST"])
@api_handler
def remove_read_later(message_id):
    gmail_manager.remove_label(message_id, Config.READ_LATER_LABEL)
    return api_success()


@app.route("/api/mark-read/<message_id>", methods=["POST"])
@api_handler
def mark_read(message_id):
    gmail_manager.mark_as_read(message_id)
    return api_success()


@app.route("/api/delete/<message_id>", methods=["POST"])
@api_handler
def delete_message(message_id):
    gmail_manager.delete_message(message_id)
    return api_success()


@app.route("/api/message/<message_id>/status", methods=["GET"])
@api_handler
def get_message_status(message_id):
    """Get read status and Read Later label presence, from one Gmail fetch."""
    return api_success(
        gmail_manager.get_message_status(message_id, Config.READ_LATER_LABEL)
    )


@app.route("/api/mark-unread/<message_id>", methods=["POST"])
@api_handler
def mark_unread(message_id):
    """Mark a single message as unread"""
    gmail_manager.mark_as_unread(message_id)
    return api_success()


@app.route("/api/add-read-later/<message_id>", methods=["POST"])
@api_handler
def add_read_later(message_id):
    """Add Read Later label to a message"""
    gmail_manager.add_label(message_id, Config.READ_LATER_LABEL)
    return api_success()


@app.route("/api/hierarchy/<path:label_path>/messages")
@api_handler
def hierarchy_messages(label_path):
    """Fragment endpoint: rendered message cards for one pagination chunk."""
    offset = max(0, request.args.get("offset", type=int, default=0))
    page = _load_message_page(label_path, offset=offset)

    return api_success(
        {
            "html": render_template("_message_cards.html", messages=page["summaries"]),
            "next_offset": page["next_offset"],
            "has_more": page["more"],
        }
    )


@app.route("/api/bulk/mark-read", methods=["POST"])
@api_handler
def bulk_mark_read():
    """Bulk mark messages as read"""
    message_ids = validate_message_ids(request.get_json())
    results = gmail_manager.bulk_modify(message_ids, remove_label_ids=["UNREAD"])
    return api_bulk_response("mark as read", results)


@app.route("/api/bulk/mark-unread", methods=["POST"])
@api_handler
def bulk_mark_unread():
    """Bulk mark messages as unread"""
    message_ids = validate_message_ids(request.get_json())
    results = gmail_manager.bulk_modify(message_ids, add_label_ids=["UNREAD"])
    return api_bulk_response("mark as unread", results)


@app.route("/api/bulk/add-label", methods=["POST"])
@api_handler
def bulk_add_label():
    """Bulk add label to messages"""
    data = request.get_json()
    message_ids = validate_message_ids(data)
    label = validate_label(data)
    results = gmail_manager.bulk_add_label(message_ids, label)
    return api_bulk_response(f"add label '{label}'", results)


@app.route("/api/bulk/remove-label", methods=["POST"])
@api_handler
def bulk_remove_label():
    """Bulk remove label from messages"""
    data = request.get_json()
    message_ids = validate_message_ids(data)
    label = validate_label(data)
    results = gmail_manager.bulk_remove_label(message_ids, label)
    return api_bulk_response(f"remove label '{label}'", results)


@app.route("/api/bulk/delete", methods=["POST"])
@api_handler
def bulk_delete():
    """Bulk delete (trash) messages"""
    message_ids = validate_message_ids(request.get_json())
    results = gmail_manager.bulk_delete_messages(message_ids)
    return api_bulk_response("delete", results)


if __name__ == "__main__":
    # Dev server only: the app serves plain http on loopback, but oauthlib
    # rejects OAuth callbacks over http unless this is set. Google permits
    # http redirect URIs for localhost; production (Cloud Run) is https and
    # runs under gunicorn, so this block never executes there.
    os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")

    logger.info(f"Starting Gmail Read Later on http://{Config.HOST}:{Config.PORT}")
    logger.info(f"Debug mode: {Config.FLASK_DEBUG}")
    logger.info(f"Configuration: {Config.get_summary()}")
    app.run(host=Config.HOST, port=Config.PORT, debug=Config.FLASK_DEBUG, threaded=True)
