"""
Gmail Read Later App - Flask Web Application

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
    - OAuth 2.0 with dynamic redirect URIs based on request host

Architecture:
    - @api_handler decorator provides consistent error handling for all API routes
    - Lazy Gmail service initialization on first request
    - AuthorizationRequired exception triggers OAuth flow redirect
    - Template caching disabled for development

Routes:
    Authentication Routes:
        GET /authorize      - Initiate OAuth 2.0 flow with dynamic redirect URI
        GET /oauth2callback - Handle OAuth callback from Google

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

import os
from functools import wraps
from typing import Callable, List
from flask import Flask, render_template, jsonify, request, redirect, session, url_for
from flask_wtf.csrf import CSRFProtect
from gmail_auth import GmailAuthenticator
from gmail_manager import GmailManager
from logger import AppLogger
from config import Config
from exceptions import GmailAppError, ValidationError, ErrorMessages

app = Flask(__name__)
app.config["SECRET_KEY"] = Config.SECRET_KEY
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0  # Disable static file caching
app.config["WTF_CSRF_TIME_LIMIT"] = None  # CSRF tokens don't expire (session-based)

# Initialize CSRF protection
csrf = CSRFProtect(app)

# Disable template caching completely
app.config["TEMPLATES_AUTO_RELOAD"] = True
app.jinja_env.auto_reload = True
app.jinja_env.cache = {}

authenticator = GmailAuthenticator()
service = None
gmail_manager = None
logger = AppLogger(os.path.splitext(os.path.basename(__file__))[0]).get_logger()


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
    return response


def get_redirect_uri():
    """
    Generate dynamic OAuth redirect URI based on the incoming request host.

    The resulting URI must be registered in Google Cloud Console.
    """
    host = request.host  # e.g., "localhost:5000" or "127.0.0.1:5000"
    return f"http://{host}/oauth2callback"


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
    # Get the stored redirect_uri from session
    redirect_uri = session.get("oauth_redirect_uri")
    if not redirect_uri:
        # Fallback to current host if session data is missing
        redirect_uri = get_redirect_uri()
        logger.warning("oauth_redirect_uri not found in session, using current host")

    try:
        # Pass the full URL with authorization code to handle_oauth_callback
        authenticator.handle_oauth_callback(request.url, redirect_uri)
        logger.info("OAuth callback successful, redirecting to home")

        # Clear OAuth session data
        session.pop("oauth_state", None)
        session.pop("oauth_redirect_uri", None)

        return redirect(url_for("index"))
    except Exception as e:
        logger.error(f"OAuth callback failed: {e}")
        return render_template("error.html", error=f"Authentication failed: {e}")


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
    if service is None:
        # Check if authorization is needed before attempting to authenticate
        if authenticator.needs_authorization():
            logger.info("Authorization required, redirecting to OAuth flow")
            raise AuthorizationRequired()

        logger.info("Initializing Gmail service")
        service = authenticator.authenticate()

        gmail_manager = GmailManager(
            service,
            request_timeout=Config.GMAIL_API_TIMEOUT,
            max_retries=Config.GMAIL_MAX_RETRIES,
            cache_ttl=Config.GMAIL_CACHE_TTL,
        )
        logger.info(
            f"Gmail service initialized successfully with "
            f"timeout: {Config.GMAIL_API_TIMEOUT}s, "
            f"retries: {Config.GMAIL_MAX_RETRIES}, "
            f"cache TTL: {Config.GMAIL_CACHE_TTL}s"
        )


@app.route("/")
def index():
    """Home page with browse options"""
    try:
        init_gmail()
        logger.debug("Rendering home page")
        return render_template("index.html")
    except AuthorizationRequired:
        return redirect(url_for("authorize"))
    except Exception as e:
        logger.error(f"Error rendering home page: {e}")
        return render_template("error.html", error=str(e))


@app.route("/browse/<browse_type>")
def browse(browse_type):
    """Browse Media Archive or Read Later"""
    try:
        init_gmail()
        logger.info(f"Browsing {browse_type}")
        if browse_type == "media-archive":
            return hierarchy(Config.MEDIA_ARCHIVE_LABEL)
        elif browse_type == "read-later":
            # Use the same hierarchy view for Read Later (it handles empty folder lists)
            return hierarchy(Config.READ_LATER_LABEL)
        else:
            logger.warning(f"Invalid browse type requested: {browse_type}")
            return render_template("error.html", error="Invalid browse type")
    except AuthorizationRequired:
        return redirect(url_for("authorize"))
    except Exception as e:
        logger.error(f"Error browsing {browse_type}: {e}")
        return render_template("error.html", error=str(e))


@app.route("/hierarchy/<path:label_path>")
def hierarchy(label_path):
    """Hierarchical navigation through label structure"""
    try:
        init_gmail()
        logger.info(f"Navigating hierarchy: {label_path}")

        # Get immediate children and emails at this level
        children = gmail_manager.get_immediate_children(label_path)
        messages = gmail_manager.get_label_messages(label_path, recursive=False)

        # Render only the first page; further chunks load on scroll via
        # /api/hierarchy/<label>/messages
        page = messages[: Config.MESSAGES_PER_PAGE]
        summaries = gmail_manager.get_message_summaries(page) if page else []
        total_count = len(messages)
        has_more = total_count > len(page)

        unread_count = sum(1 for s in summaries if s.get("is_unread"))
        if has_more:
            # Loaded subset can't see all unread; use exact label counts
            counts = gmail_manager.get_label_counts(label_path)
            if counts:
                unread_count = counts.get("messagesUnread", unread_count)

        logger.debug(
            f"Found {len(children)} children and {len(summaries)}/{total_count} "
            f"messages at {label_path}"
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
            total_count=total_count,
            unread_count=unread_count,
            has_more=has_more,
            next_offset=len(page),
            breadcrumbs=breadcrumbs,
            read_later_label=Config.READ_LATER_LABEL,
        )
    except AuthorizationRequired:
        return redirect(url_for("authorize"))
    except Exception as e:
        logger.error(f"Error navigating hierarchy {label_path}: {e}")
        return render_template("error.html", error=str(e))


@app.route("/message/<message_id>")
def view_message(message_id):
    try:
        init_gmail()
        logger.info(f"Viewing message: {message_id}")
        message = gmail_manager.get_message_details(message_id)
        return render_template("message.html", message=message)
    except AuthorizationRequired:
        return redirect(url_for("authorize"))
    except Exception as e:
        logger.error(f"Error viewing message {message_id}: {e}")
        return render_template("error.html", error=str(e))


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
            init_gmail()
            return func(*args, **kwargs)
        except AuthorizationRequired:
            return api_error("Authorization required. Please visit /authorize", 401)
        except ValidationError as e:
            return api_error(e.message, e.status_code)
        except GmailAppError as e:
            logger.error(f"API error in {func.__name__}: {e.message}")
            return api_error(e.message, e.status_code)
        except Exception as e:
            logger.error(f"Unexpected error in {func.__name__}: {e}")
            return api_error(str(e))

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
    """Get read status and Read Later label presence"""
    is_unread = gmail_manager.check_message_read_status(message_id)
    has_read_later = gmail_manager.check_message_has_label(
        message_id, Config.READ_LATER_LABEL
    )
    return api_success({"is_read": not is_unread, "has_read_later": has_read_later})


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
    page_size = Config.MESSAGES_PER_PAGE

    messages = gmail_manager.get_label_messages(label_path, recursive=False)
    chunk = messages[offset : offset + page_size]
    summaries = gmail_manager.get_message_summaries(chunk) if chunk else []

    return api_success(
        {
            "html": render_template("_message_cards.html", messages=summaries),
            "next_offset": offset + len(chunk),
            "has_more": offset + len(chunk) < len(messages),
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

    logger.info(f"Starting Gmail Read Later App on http://127.0.0.1:{Config.PORT}")
    logger.info(f"Debug mode: {Config.FLASK_DEBUG}")
    logger.info(f"Configuration: {Config.get_summary()}")
    app.run(host="127.0.0.1", port=Config.PORT, debug=Config.FLASK_DEBUG, threaded=True)
