import os
from flask import Flask, render_template, jsonify, request
from gmail_auth import GmailAuthenticator
from gmail_manager import GmailManager
from logger import AppLogger
from config import Config

app = Flask(__name__)
app.config["SECRET_KEY"] = Config.SECRET_KEY
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0  # Disable static file caching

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


def init_gmail():
    """
    Initialize Gmail service and manager with configuration from Config class.

    This function is called lazily on first request to ensure authentication
    happens only when needed.
    """
    global service, gmail_manager
    if service is None:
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
        summaries = gmail_manager.get_message_summaries(messages) if messages else []

        logger.debug(
            f"Found {len(children)} children and {len(summaries)} messages at {label_path}"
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
            breadcrumbs=breadcrumbs,
        )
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
    return api_success({
        "results": results,
        "summary": {
            "total": len(results),
            "succeeded": succeeded,
            "failed": failed,
        },
    })


@app.route("/api/remove-read-later/<message_id>", methods=["POST"])
def remove_read_later(message_id):
    try:
        init_gmail()
        gmail_manager.remove_label(message_id, Config.READ_LATER_LABEL)
        return api_success()
    except Exception as e:
        return api_error(str(e))


@app.route("/api/mark-read/<message_id>", methods=["POST"])
def mark_read(message_id):
    try:
        init_gmail()
        gmail_manager.mark_as_read(message_id)
        return api_success()
    except Exception as e:
        return api_error(str(e))


@app.route("/api/delete/<message_id>", methods=["POST"])
def delete_message(message_id):
    try:
        init_gmail()
        gmail_manager.delete_message(message_id)
        return api_success()
    except Exception as e:
        return api_error(str(e))


@app.route("/api/message/<message_id>/status", methods=["GET"])
def get_message_status(message_id):
    """Get read status and Read Later label presence"""
    try:
        init_gmail()
        is_unread = gmail_manager.check_message_read_status(message_id)
        has_read_later = gmail_manager.check_message_has_label(
            message_id, Config.READ_LATER_LABEL
        )
        return api_success({"is_read": not is_unread, "has_read_later": has_read_later})
    except Exception as e:
        return api_error(str(e))


@app.route("/api/mark-unread/<message_id>", methods=["POST"])
def mark_unread(message_id):
    """Mark a single message as unread"""
    try:
        init_gmail()
        gmail_manager.mark_as_unread(message_id)
        return api_success()
    except Exception as e:
        return api_error(str(e))


@app.route("/api/add-read-later/<message_id>", methods=["POST"])
def add_read_later(message_id):
    """Add Read Later label to a message"""
    try:
        init_gmail()
        gmail_manager.add_label(message_id, Config.READ_LATER_LABEL)
        return api_success()
    except Exception as e:
        return api_error(str(e))


@app.route("/api/bulk/mark-read", methods=["POST"])
def bulk_mark_read():
    """Bulk mark messages as read"""
    try:
        init_gmail()
        data = request.get_json()
        message_ids = data.get("message_ids", [])
        if not message_ids:
            return api_error("No message IDs provided", 400)
        results = gmail_manager.bulk_operation(message_ids, gmail_manager.mark_as_read)
        return api_bulk_response("mark as read", results)
    except Exception as e:
        return api_error(str(e))


@app.route("/api/bulk/mark-unread", methods=["POST"])
def bulk_mark_unread():
    """Bulk mark messages as unread"""
    try:
        init_gmail()
        data = request.get_json()
        message_ids = data.get("message_ids", [])
        if not message_ids:
            return api_error("No message IDs provided", 400)
        results = gmail_manager.bulk_operation(
            message_ids, gmail_manager.mark_as_unread
        )
        return api_bulk_response("mark as unread", results)
    except Exception as e:
        return api_error(str(e))


@app.route("/api/bulk/add-label", methods=["POST"])
def bulk_add_label():
    """Bulk add label to messages"""
    try:
        init_gmail()
        data = request.get_json()
        message_ids = data.get("message_ids", [])
        label = data.get("label", "")
        if not message_ids:
            return api_error("No message IDs provided", 400)
        if not label:
            return api_error("Label name is required", 400)
        results = gmail_manager.bulk_operation(
            message_ids, gmail_manager.add_label, label
        )
        return api_bulk_response(f"add label '{label}'", results)
    except Exception as e:
        return api_error(str(e))


@app.route("/api/bulk/remove-label", methods=["POST"])
def bulk_remove_label():
    """Bulk remove label from messages"""
    try:
        init_gmail()
        data = request.get_json()
        message_ids = data.get("message_ids", [])
        label = data.get("label", "")
        if not message_ids:
            return api_error("No message IDs provided", 400)
        if not label:
            return api_error("Label name is required", 400)
        results = gmail_manager.bulk_operation(
            message_ids, gmail_manager.remove_label, label
        )
        return api_bulk_response(f"remove label '{label}'", results)
    except Exception as e:
        return api_error(str(e))


@app.route("/api/bulk/delete", methods=["POST"])
def bulk_delete():
    """Bulk delete (trash) messages"""
    try:
        init_gmail()
        data = request.get_json()
        message_ids = data.get("message_ids", [])
        if not message_ids:
            return api_error("No message IDs provided", 400)
        results = gmail_manager.bulk_operation(
            message_ids, gmail_manager.delete_message
        )
        return api_bulk_response("delete", results)
    except Exception as e:
        return api_error(str(e))


if __name__ == "__main__":
    logger.info(f"Starting Gmail Read Later App on http://127.0.0.1:{Config.PORT}")
    logger.info(f"Debug mode: {Config.FLASK_DEBUG}")
    logger.info(f"Configuration: {Config.get_summary()}")
    app.run(host="127.0.0.1", port=Config.PORT, debug=Config.FLASK_DEBUG)
