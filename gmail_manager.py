"""
Gmail Manager Module - Core Email Operations

This module provides the primary interface for interacting with the Gmail API.
It handles all email operations including fetching, parsing, modifying, and
organizing messages and labels.

Key Components:
    GmailManager: Main class for Gmail API interactions
    CacheStore: TTL-based cache for reducing API calls
    retry_with_backoff: Decorator for automatic retry with exponential backoff
    sanitize_html: Security function to clean email HTML content

Features:
    Label Management:
        - Get all labels with caching
        - Navigate hierarchical label structures
        - Get label details including message counts

    Message Operations:
        - Fetch message details with full HTML content
        - Get lightweight message summaries for list views
        - Mark messages as read/unread
        - Add/remove labels from messages
        - Delete (trash) messages

    Bulk Operations:
        - Execute operations on multiple messages
        - Returns detailed success/failure results

    Performance:
        - Multi-level caching (labels, messages, summaries)
        - Configurable TTL for cache entries
        - Automatic retry with exponential backoff
        - Rate limit handling (HTTP 429)

    Security:
        - HTML sanitization using bleach library
        - Style/script tag removal to prevent CSS injection
        - Allowed tags whitelist for safe rendering

Configuration:
    DEFAULT_REQUEST_TIMEOUT: 30 seconds
    DEFAULT_MAX_RETRIES: 3 attempts
    DEFAULT_CACHE_TTL: 300 seconds (5 minutes)
    MAX_PAGE_SIZE: 500 messages per API request

Example:
    >>> from gmail_auth import GmailAuthenticator
    >>> from gmail_manager import GmailManager
    >>>
    >>> auth = GmailAuthenticator()
    >>> service = auth.authenticate()
    >>> manager = GmailManager(service)
    >>>
    >>> # Get messages from a label
    >>> messages = manager.get_label_messages("Read Later")
    >>> summaries = manager.get_message_summaries(messages)
    >>>
    >>> # Mark a message as read
    >>> manager.mark_as_read(message_id)

Internal Architecture:
    Message Modification Pattern:
        All modification operations (mark read/unread, add/remove label, delete)
        use the `_modify_message()` wrapper which:
        - Executes the Gmail API call
        - Invalidates relevant caches automatically
        - Provides consistent error handling and logging

    Body Parsing Pipeline:
        `_get_message_body()` delegates to helper methods:
        - `_decode_body_data()` - Base64 decoding with error handling
        - `_extract_body_parts()` - Recursive multipart extraction
        - `_format_body_content()` - HTML/plain text formatting
"""

import base64
import os
import re
import time
from email.utils import parsedate_to_datetime
from typing import List, Dict, Optional, Callable, Any, Tuple
from functools import wraps
from logger import AppLogger
from googleapiclient.errors import HttpError
import ssl
import socket
from datetime import datetime
import bleach


# Module-level logger for retry decorator
_module_logger = AppLogger("gmail_manager").get_logger()

# API and retry configuration constants
DEFAULT_REQUEST_TIMEOUT = 30
DEFAULT_MAX_RETRIES = 3
DEFAULT_CACHE_TTL = 300  # 5 minutes
DEFAULT_RETRY_DELAY = 1.0
DEFAULT_BACKOFF_FACTOR = 2.0
MAX_PAGE_SIZE = 500  # Gmail API max per request


# HTML sanitization configuration for email content
ALLOWED_TAGS = [
    "a",
    "abbr",
    "acronym",
    "address",
    "b",
    "big",
    "blockquote",
    "br",
    "center",
    "cite",
    "code",
    "col",
    "colgroup",
    "dd",
    "del",
    "dfn",
    "dir",
    "div",
    "dl",
    "dt",
    "em",
    "font",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "hr",
    "i",
    "img",
    "ins",
    "kbd",
    "li",
    "ol",
    "p",
    "pre",
    "q",
    "s",
    "samp",
    "small",
    "span",
    "strike",
    "strong",
    "sub",
    "sup",
    "table",
    "tbody",
    "td",
    "tfoot",
    "th",
    "thead",
    "tr",
    "tt",
    "u",
    "ul",
    "var",
]

ALLOWED_ATTRIBUTES = {
    "*": ["class", "id", "style", "title", "dir", "lang"],
    "a": ["href", "target", "rel"],
    "img": ["src", "alt", "width", "height"],
    "table": ["border", "cellpadding", "cellspacing", "width", "align"],
    "td": ["colspan", "rowspan", "width", "height", "align", "valign"],
    "th": ["colspan", "rowspan", "width", "height", "align", "valign"],
    "col": ["width", "span"],
    "colgroup": ["span"],
    "font": ["color", "face", "size"],
}


def sanitize_html(html_content: str) -> str:
    """
    Sanitize HTML content to prevent XSS attacks.

    Args:
        html_content: Raw HTML content from email

    Returns:
        Sanitized HTML safe for rendering
    """
    if not html_content:
        return ""

    # Remove <style> and <script> tags and their contents entirely
    # (bleach.clean with strip=True removes tags but leaves content as text)
    html_content = re.sub(
        r"<style[^>]*>.*?</style>", "", html_content, flags=re.IGNORECASE | re.DOTALL
    )
    html_content = re.sub(
        r"<script[^>]*>.*?</script>", "", html_content, flags=re.IGNORECASE | re.DOTALL
    )

    return bleach.clean(
        html_content, tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRIBUTES, strip=True
    )


class CacheStore:
    """
    Generic cache store with TTL support and automatic cleanup.

    Features:
        - Time-based expiration (TTL) for all cached entries
        - Automatic cleanup of expired entries every N set operations
        - Thread-unsafe (designed for single-threaded Flask request handling)

    Methods:
        get(key): Retrieve item if valid, None otherwise
        set(key, value): Store item with current timestamp
        remove(key): Explicitly remove an item
        clear(): Remove all cached items
        contains(key): Check if key exists and is valid
        clean_expired(): Manually trigger cleanup of expired entries

    Usage:
        >>> cache = CacheStore(ttl=300)  # 5 minute TTL
        >>> cache.set("key", {"data": "value"})
        >>> cache.get("key")  # Returns {"data": "value"}
        >>> # After 300 seconds...
        >>> cache.get("key")  # Returns None (expired)
    """

    # Clean expired entries every N set operations
    _CLEANUP_FREQUENCY = 10

    def __init__(self, ttl: int):
        """
        Initialize cache store.

        Args:
            ttl: Time-to-live in seconds for cached items
        """
        self._data: Dict[str, Any] = {}
        self._timestamps: Dict[str, datetime] = {}
        self.ttl = ttl
        self._operation_count = 0

    def get(self, key: str) -> Optional[Any]:
        """Get item from cache if valid."""
        if key not in self._data:
            return None
        if not self._is_valid(key):
            self.remove(key)
            return None
        return self._data[key]

    def set(self, key: str, value: Any):
        """Set item in cache with automatic periodic cleanup."""
        self._data[key] = value
        self._timestamps[key] = datetime.now()

        # Periodically clean expired entries
        self._operation_count += 1
        if self._operation_count >= self._CLEANUP_FREQUENCY:
            self._operation_count = 0
            self._clean_expired()

    def remove(self, key: str):
        """Remove item from cache."""
        self._data.pop(key, None)
        self._timestamps.pop(key, None)

    def _is_valid(self, key: str) -> bool:
        """Check if cached item is still valid."""
        if key not in self._timestamps:
            return False
        age = (datetime.now() - self._timestamps[key]).total_seconds()
        return age < self.ttl

    def _clean_expired(self) -> int:
        """Remove expired items and return count of removed items."""
        expired = [k for k in list(self._timestamps.keys()) if not self._is_valid(k)]
        for key in expired:
            self.remove(key)
        return len(expired)

    def contains(self, key: str) -> bool:
        """Check if key exists and is valid."""
        return key in self._data and self._is_valid(key)

    def clear(self):
        """Clear all items from cache."""
        self._data.clear()
        self._timestamps.clear()

    def clean_expired(self) -> int:
        """
        Manually trigger cleanup of expired entries.

        Returns:
            Number of expired entries that were removed.
        """
        return self._clean_expired()


def parse_sender(sender: str) -> Tuple[str, str]:
    """
    Parse a sender string into name and email components.

    Args:
        sender: Full sender string like "John Doe <john@example.com>" or "john@example.com"

    Returns:
        Tuple of (name, email). If no name found, name will be empty string.
    """
    if not sender:
        return ("", "")

    # Try to match "Name <email>" format
    match = re.match(r"^(.+?)\s*<([^>]+)>$", sender.strip())
    if match:
        name = match.group(1).strip().strip("\"'")
        email = match.group(2).strip()
        return (name, email)

    # Try to match just an email address
    email_match = re.match(r"^([^@]+@[^@]+\.[^@]+)$", sender.strip())
    if email_match:
        return ("", email_match.group(1))

    # Fallback - return as name with no email
    return (sender.strip(), "")


def parse_email_date(date_str: str) -> int:
    """
    Parse an email date string into a Unix timestamp for sorting.

    Args:
        date_str: Email date string like "Mon, 30 Dec 2024 10:15:00 -0800"

    Returns:
        Unix timestamp as integer, or 0 if parsing fails
    """
    if not date_str:
        return 0
    try:
        dt = parsedate_to_datetime(date_str)
        return int(dt.timestamp())
    except Exception:
        return 0


def retry_with_backoff(
    max_retries: int = DEFAULT_MAX_RETRIES,
    initial_delay: float = DEFAULT_RETRY_DELAY,
    backoff_factor: float = DEFAULT_BACKOFF_FACTOR,
):
    """
    Decorator to retry a function with exponential backoff on transient failures.

    Retryable Errors:
        - Network errors: SSLError, socket.timeout, ConnectionError, OSError
        - Server errors: HTTP 5xx status codes
        - Rate limiting: HTTP 429 (Too Many Requests)

    Non-Retryable Errors:
        - Client errors: HTTP 4xx (except 429)
        - All other exceptions (re-raised immediately)

    Args:
        max_retries: Maximum number of retry attempts (default: 3)
        initial_delay: Initial delay in seconds before first retry (default: 1.0)
        backoff_factor: Multiplier for delay between retries (default: 2.0)

    Returns:
        Decorated function that will retry on transient failures

    Example:
        @retry_with_backoff(max_retries=5)
        def fetch_data():
            return api.get("/data")
    """

    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs) -> Any:
            delay = initial_delay
            last_exception = None

            for attempt in range(max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except (ssl.SSLError, socket.timeout, ConnectionError, OSError) as e:
                    last_exception = e
                    if attempt < max_retries:
                        _module_logger.warning(
                            f"Attempt {attempt + 1}/{max_retries + 1} failed for "
                            f"{func.__name__}: {type(e).__name__}: {str(e)}"
                        )
                        _module_logger.info(f"Retrying in {delay:.1f} seconds...")
                        time.sleep(delay)
                        delay *= backoff_factor
                    else:
                        _module_logger.error(
                            f"All {max_retries + 1} attempts failed for "
                            f"{func.__name__}: {type(e).__name__}: {str(e)}"
                        )
                        raise
                except HttpError as e:
                    # For HTTP errors, only retry on 5xx server errors or rate limiting
                    if e.resp.status >= 500 or e.resp.status == 429:
                        last_exception = e
                        if attempt < max_retries:
                            _module_logger.warning(
                                f"Attempt {attempt + 1}/{max_retries + 1} failed for "
                                f"{func.__name__}: HTTP {e.resp.status}"
                            )
                            _module_logger.info(f"Retrying in {delay:.1f} seconds...")
                            time.sleep(delay)
                            delay *= backoff_factor
                        else:
                            _module_logger.error(
                                f"All {max_retries + 1} attempts failed for "
                                f"{func.__name__}: HTTP {e.resp.status}"
                            )
                            raise
                    else:
                        # Don't retry client errors (4xx except 429)
                        raise
                except Exception as e:
                    # Don't retry other exceptions
                    _module_logger.error(
                        f"Non-retryable error in {func.__name__}: "
                        f"{type(e).__name__}: {str(e)}"
                    )
                    raise

            # This should never be reached, but just in case
            if last_exception:
                raise last_exception

        return wrapper

    return decorator


class GmailManager:
    """
    Primary interface for Gmail API operations with caching and retry support.

    This class provides methods for:
        - Fetching and navigating hierarchical labels
        - Retrieving message details and summaries
        - Modifying messages (mark read/unread, add/remove labels, delete)
        - Bulk operations on multiple messages

    Features:
        - Multi-level caching with configurable TTL
        - Automatic retry with exponential backoff for transient failures
        - Unified cache invalidation after modifications
        - HTML sanitization for email content

    Attributes:
        service: Authenticated Gmail API service instance
        request_timeout: API request timeout in seconds
        cache_ttl: Cache entry lifetime in seconds
        max_retries: Maximum retry attempts for failed API calls

    Internal Caches:
        _labels_cache: All labels (no TTL, cleared on label changes)
        _label_map_cache: Label ID to name mapping
        _message_cache: Full message details (TTL-based)
        _summary_cache: Message summaries without body (TTL-based)
        _label_details_cache: Label metadata including counts (TTL-based)
    """

    # Class-level configuration for retry behavior
    max_retries = 3  # Can be set from environment

    def __init__(
        self,
        service,
        request_timeout: int = DEFAULT_REQUEST_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        cache_ttl: int = DEFAULT_CACHE_TTL,
    ):
        """
        Initialize Gmail Manager

        Args:
            service: Authenticated Gmail API service
            request_timeout: Timeout in seconds for API requests (default: 30)
            max_retries: Maximum number of retry attempts for failed API calls (default: 3)
            cache_ttl: Time-to-live for cached items in seconds (default: 300 = 5 minutes)
        """
        self.service = service
        self._labels_cache = None
        self._label_map_cache = None
        self._message_cache = CacheStore(cache_ttl)
        self._summary_cache = CacheStore(cache_ttl)
        self._label_details_cache = CacheStore(cache_ttl)
        self.request_timeout = request_timeout
        self.cache_ttl = cache_ttl
        GmailManager.max_retries = max_retries
        self.logger = AppLogger(
            os.path.splitext(os.path.basename(__file__))[0]
        ).get_logger()
        self.logger.info(
            f"GmailManager initialized with timeout: {request_timeout}s, max retries: {max_retries}, cache TTL: {cache_ttl}s"
        )

    def _invalidate_caches(
        self, message_id: str = None, clear_label_counts: bool = True
    ):
        """
        Invalidate relevant caches after message modifications.

        Args:
            message_id: If provided, invalidates message and summary cache for this ID
            clear_label_counts: If True, clears all cached label counts
        """
        if message_id:
            self._message_cache.remove(message_id)
            self._summary_cache.remove(message_id)
            self.logger.debug(f"Invalidated cache for message {message_id}")

        if clear_label_counts:
            self._label_details_cache.clear()
            self.logger.debug("Invalidated label details cache")

    @retry_with_backoff()
    def get_labels(self, use_cache: bool = True) -> List[Dict]:
        if use_cache and self._labels_cache is not None:
            return self._labels_cache

        results = self.service.users().labels().list(userId="me").execute()
        labels = results.get("labels", [])
        self._labels_cache = labels
        self._label_map_cache = {label["id"]: label["name"] for label in labels}
        return labels

    def get_label_id(self, label_name: str) -> Optional[str]:
        labels = self.get_labels()
        for label in labels:
            if label["name"] == label_name:
                return label["id"]
        return None

    def get_label_map(self) -> Dict[str, str]:
        """Get cached mapping of label ID to label name"""
        if self._label_map_cache is None:
            self.get_labels()
        return self._label_map_cache or {}

    @retry_with_backoff()
    def get_label_messages(
        self, label_name: str, recursive: bool = False, max_results: int = None
    ) -> List[Dict]:
        """
        Get messages from a label, optionally including all descendant labels.

        Args:
            label_name: Name of the label to fetch messages from
            recursive: If True, also fetch messages from all child labels
            max_results: Maximum number of messages to return (None for all messages)

        Returns:
            List of message objects (contains 'id' and 'threadId')
        """
        # If recursive, collect from this label and all descendants
        if recursive:
            all_labels = self.get_labels()
            relevant_labels = [label_name]

            # Find all descendant labels
            for label in all_labels:
                if label["type"] == "user" and label["name"].startswith(
                    label_name + "/"
                ):
                    relevant_labels.append(label["name"])

            # Collect messages from all relevant labels
            all_messages = []
            seen_ids = set()

            for lbl_name in relevant_labels:
                messages = self.get_label_messages(
                    lbl_name, recursive=False, max_results=None
                )
                for msg in messages:
                    if msg["id"] not in seen_ids:
                        all_messages.append(msg)
                        seen_ids.add(msg["id"])

                        # Stop if we've reached max_results
                        if max_results is not None and len(all_messages) >= max_results:
                            return all_messages[:max_results]

            return all_messages if max_results is None else all_messages[:max_results]

        # Non-recursive: fetch only from this specific label
        label_id = self.get_label_id(label_name)
        if not label_id:
            return []

        try:
            messages = []
            page_token = None

            while True:
                page_size = (
                    MAX_PAGE_SIZE
                    if max_results is None
                    else min(MAX_PAGE_SIZE, max_results - len(messages))
                )

                results = (
                    self.service.users()
                    .messages()
                    .list(
                        userId="me",
                        labelIds=[label_id],
                        maxResults=page_size,
                        pageToken=page_token,
                    )
                    .execute()
                )

                page_messages = results.get("messages", [])
                messages.extend(page_messages)

                # Check if we should continue pagination
                page_token = results.get("nextPageToken")
                if not page_token:
                    break

                # Stop if we've reached max_results
                if max_results is not None and len(messages) >= max_results:
                    messages = messages[:max_results]
                    break

            return messages
        except Exception as e:
            self.logger.error(f"Error fetching messages: {e}")
            return []

    @retry_with_backoff()
    def get_message_details(self, message_id: str, use_cache: bool = True) -> Dict:
        """Get message details with caching support"""
        # Clean expired cache periodically
        self._message_cache.clean_expired()

        # Check cache first
        if use_cache:
            cached = self._message_cache.get(message_id)
            if cached:
                self.logger.debug(f"Cache hit for message {message_id}")
                return cached

        try:
            message = (
                self.service.users()
                .messages()
                .get(userId="me", id=message_id, format="full")
                .execute()
            )
            parsed = self._parse_message(message)

            # Cache the result
            if parsed:
                self._message_cache.set(message_id, parsed)
                self.logger.debug(f"Cached message {message_id}")

            return parsed
        except Exception as e:
            self.logger.error(f"Error fetching message details: {e}")
            return {}

    def _parse_message(self, message: Dict) -> Dict:
        """Parse message with robust error handling for missing or malformed data"""
        if not message:
            self.logger.warning("Received None or empty message in _parse_message")
            return {}

        try:
            # Safely get payload
            payload = message.get("payload")
            if not payload:
                self.logger.warning(
                    f"Message {message.get('id', 'unknown')} has no payload"
                )
                return {
                    "id": message.get("id", ""),
                    "thread_id": message.get("threadId", ""),
                    "subject": "No subject",
                    "sender": "Unknown",
                    "date": "",
                    "body": "",
                    "labels": [],
                    "snippet": message.get("snippet", ""),
                }

            # Safely get headers
            headers = payload.get("headers", [])
            subject = ""
            sender = ""
            date = ""

            for header in headers:
                try:
                    if header.get("name") == "Subject":
                        subject = header.get("value", "")
                    elif header.get("name") == "From":
                        sender = header.get("value", "")
                    elif header.get("name") == "Date":
                        date = header.get("value", "")
                except (KeyError, TypeError) as e:
                    self.logger.warning(f"Error parsing header: {e}")
                    continue

            # Safely get body
            try:
                body = self._get_message_body(payload)
            except Exception as e:
                self.logger.warning(
                    f"Error parsing message body for {message.get('id', 'unknown')}: {e}"
                )
                body = ""

            label_ids = message.get("labelIds", [])
            labels = self._get_label_names(label_ids)

            return {
                "id": message.get("id", ""),
                "thread_id": message.get("threadId", ""),
                "subject": subject or "No subject",
                "sender": sender or "Unknown",
                "date": date,
                "body": sanitize_html(body),
                "labels": labels,
                "snippet": message.get("snippet", ""),
            }
        except Exception as e:
            self.logger.error(f"Unexpected error in _parse_message: {e}")
            return {
                "id": message.get("id", ""),
                "thread_id": message.get("threadId", ""),
                "subject": "Error parsing message",
                "sender": "Unknown",
                "date": "",
                "body": "<p>Error parsing message</p>",
                "labels": [],
                "snippet": message.get("snippet", ""),
            }

    def _decode_body_data(self, data: str, content_type: str = "body") -> Optional[str]:
        """
        Decode base64 encoded body data.

        Args:
            data: Base64 encoded string
            content_type: Type for logging purposes (e.g., "HTML", "plain text")

        Returns:
            Decoded string or None if decoding fails
        """
        if not data:
            return None
        try:
            return base64.urlsafe_b64decode(data).decode("utf-8")
        except Exception as e:
            self.logger.warning(f"Error decoding {content_type} body: {e}")
            return None

    def _extract_body_parts(
        self, parts: List[Dict]
    ) -> Tuple[Optional[str], Optional[str]]:
        """
        Recursively extract HTML and plain text parts from message parts.

        Args:
            parts: List of message part dictionaries

        Returns:
            Tuple of (html_body, plain_body), either may be None
        """
        html_body = None
        plain_body = None

        for part in parts:
            if not part:
                continue

            try:
                mime_type = part.get("mimeType", "")

                # Check for nested parts (multipart/alternative, multipart/mixed, etc.)
                if "parts" in part:
                    nested_html, nested_plain = self._extract_body_parts(
                        part.get("parts", [])
                    )
                    if nested_html and not html_body:
                        html_body = nested_html
                    if nested_plain and not plain_body:
                        plain_body = nested_plain
                elif mime_type == "text/html" and not html_body:
                    data = part.get("body", {}).get("data", "")
                    html_body = self._decode_body_data(data, "HTML")
                elif mime_type == "text/plain" and not plain_body:
                    data = part.get("body", {}).get("data", "")
                    plain_body = self._decode_body_data(data, "plain text")
            except Exception as e:
                self.logger.warning(f"Error processing message part: {e}")
                continue

        return html_body, plain_body

    def _format_body_content(
        self, html_body: Optional[str], plain_body: Optional[str]
    ) -> str:
        """
        Format body content, prioritizing HTML over plain text.

        Args:
            html_body: HTML content or None
            plain_body: Plain text content or None

        Returns:
            Formatted body string (HTML preferred, plain text wrapped in <pre>)
        """
        if html_body:
            return html_body
        elif plain_body:
            return f"<pre>{plain_body}</pre>"
        return ""

    def _get_message_body(self, payload: Dict) -> str:
        """Extract message body with robust error handling, prioritizing HTML over plain text"""
        if not payload:
            return ""

        try:
            if "parts" in payload:
                html_body, plain_body = self._extract_body_parts(
                    payload.get("parts", [])
                )
                return self._format_body_content(html_body, plain_body)
            else:
                # Single-part message
                body_data = payload.get("body", {})
                if not body_data:
                    return ""

                data = body_data.get("data", "")
                decoded = self._decode_body_data(data, "message")
                if decoded:
                    mime_type = payload.get("mimeType", "")
                    if mime_type == "text/html":
                        return decoded
                    return f"<pre>{decoded}</pre>"
        except Exception as e:
            self.logger.error(f"Error in _get_message_body: {e}")

        return ""

    def _get_label_names(self, label_ids: List[str]) -> List[str]:
        label_map = self.get_label_map()
        return [label_map.get(lid, lid) for lid in label_ids]

    def _modify_message(
        self, message_id: str, operation_name: str, api_call: Callable
    ) -> bool:
        """
        Generic wrapper for message modification operations.

        Args:
            message_id: The Gmail message ID to modify
            operation_name: Human-readable name for logging (e.g., "mark as read")
            api_call: Callable that performs the Gmail API operation

        Returns:
            True if successful, False otherwise
        """
        try:
            api_call()
            self._invalidate_caches(message_id)
            self.logger.debug(f"Successfully {operation_name} for message {message_id}")
            return True
        except Exception as e:
            self.logger.error(f"Error {operation_name}: {e}")
            return False

    @retry_with_backoff()
    def remove_label(self, message_id: str, label_name: str) -> bool:
        label_id = self.get_label_id(label_name)
        if not label_id:
            return False

        return self._modify_message(
            message_id,
            f"removing label '{label_name}'",
            lambda: self.service.users()
            .messages()
            .modify(userId="me", id=message_id, body={"removeLabelIds": [label_id]})
            .execute(),
        )

    @retry_with_backoff()
    def mark_as_read(self, message_id: str) -> bool:
        return self._modify_message(
            message_id,
            "marking as read",
            lambda: self.service.users()
            .messages()
            .modify(userId="me", id=message_id, body={"removeLabelIds": ["UNREAD"]})
            .execute(),
        )

    @retry_with_backoff()
    def delete_message(self, message_id: str) -> bool:
        return self._modify_message(
            message_id,
            "deleting",
            lambda: self.service.users()
            .messages()
            .trash(userId="me", id=message_id)
            .execute(),
        )

    @retry_with_backoff()
    def _get_label_details(self, label_id: str, use_cache: bool = True) -> Dict:
        """Get detailed information about a label including message counts with caching"""
        # Clean expired cache periodically
        self._label_details_cache.clean_expired()

        # Check cache first
        if use_cache:
            cached = self._label_details_cache.get(label_id)
            if cached:
                self.logger.debug(f"Cache hit for label details {label_id}")
                return cached

        result = self.service.users().labels().get(userId="me", id=label_id).execute()

        # Cache the result
        if result:
            self._label_details_cache.set(label_id, result)

        return result

    def get_immediate_children(self, parent_label: str) -> List[Dict]:
        """Get only direct children of a label (not all descendants)"""
        all_labels = self.get_labels()
        parent_depth = parent_label.count("/")

        children = []
        # First pass: collect immediate children
        for label in all_labels:
            if label["type"] != "user":
                continue

            name = label["name"]
            if not name.startswith(parent_label + "/"):
                continue

            # Check if this is an immediate child (depth = parent_depth + 1)
            depth = name.count("/")
            if depth == parent_depth + 1:
                # Get message count and unread count
                msg_count = 0
                unread_count = 0
                try:
                    result = self._get_label_details(label["id"])
                    msg_count = result.get("messagesTotal", 0)
                    unread_count = result.get("messagesUnread", 0)
                except Exception:
                    pass

                children.append(
                    {
                        "id": label["id"],
                        "name": name,
                        "short_name": name.replace(parent_label + "/", ""),
                        "message_count": msg_count,
                        "unread_count": unread_count,
                        "subfolder_count": 0,  # Will be calculated below
                    }
                )

        # Second pass: count subfolders for each child
        for child in children:
            child_name = child["name"]
            child_depth = child_name.count("/")
            subfolder_count = 0

            for label in all_labels:
                if label["type"] != "user":
                    continue
                name = label["name"]

                # Check if this label is a direct child of current child
                if name.startswith(child_name + "/"):
                    depth = name.count("/")
                    if depth == child_depth + 1:
                        subfolder_count += 1

            child["subfolder_count"] = subfolder_count

        return sorted(children, key=lambda x: x["short_name"])

    @retry_with_backoff()
    def mark_as_unread(self, message_id: str) -> bool:
        """Mark a message as unread"""
        return self._modify_message(
            message_id,
            "marking as unread",
            lambda: self.service.users()
            .messages()
            .modify(userId="me", id=message_id, body={"addLabelIds": ["UNREAD"]})
            .execute(),
        )

    @retry_with_backoff()
    def add_label(self, message_id: str, label_name: str) -> bool:
        """Add a label to a message"""
        label_id = self.get_label_id(label_name)
        if not label_id:
            return False

        return self._modify_message(
            message_id,
            f"adding label '{label_name}'",
            lambda: self.service.users()
            .messages()
            .modify(userId="me", id=message_id, body={"addLabelIds": [label_id]})
            .execute(),
        )

    @retry_with_backoff()
    def _get_message_labels(self, message_id: str) -> List[str]:
        """
        Get the label IDs for a message.

        Args:
            message_id: The Gmail message ID

        Returns:
            List of label IDs, or empty list on error
        """
        try:
            message = (
                self.service.users()
                .messages()
                .get(userId="me", id=message_id, format="minimal")
                .execute()
            )
            return message.get("labelIds", [])
        except Exception as e:
            self.logger.error(f"Error fetching message labels: {e}")
            return []

    def check_message_read_status(self, message_id: str) -> bool:
        """Check if message is unread. Returns True if unread, False if read"""
        label_ids = self._get_message_labels(message_id)
        return "UNREAD" in label_ids

    def check_message_has_label(self, message_id: str, label_name: str) -> bool:
        """Check if message has a specific label"""
        label_id = self.get_label_id(label_name)
        if not label_id:
            return False
        label_ids = self._get_message_labels(message_id)
        return label_id in label_ids

    def get_message_summaries(self, message_ids: List[str]) -> List[Dict]:
        """
        Get lightweight message summaries for list views (metadata only, no body).

        This method fetches only the essential information needed for email lists:
        subject, sender, date, snippet, and labels. It does NOT fetch the full
        message body, making it much faster for displaying large lists.

        Args:
            message_ids: List of message objects containing 'id' and 'threadId'

        Returns:
            List of message summary dicts with id, subject, sender, date, snippet,
            labels, labelIds, and is_unread fields
        """
        summaries = []
        for msg_id in message_ids:
            summary = self._fetch_message_summary(msg_id)
            if summary:
                summaries.append(summary)

        return summaries

    @retry_with_backoff()
    def _fetch_message_summary(self, msg_id: Dict, use_cache: bool = True) -> Dict:
        """
        Fetch a single message summary with retry logic and caching.

        Args:
            msg_id: Message object containing 'id' and 'threadId'
            use_cache: Whether to use cached results (default: True)

        Returns:
            Message summary dict, or None if fetch fails after retries
        """
        message_id = msg_id["id"]

        # Clean expired cache periodically
        self._summary_cache.clean_expired()

        # Check cache first
        if use_cache:
            cached = self._summary_cache.get(message_id)
            if cached:
                self.logger.debug(f"Summary cache hit for message {message_id}")
                return cached

        try:
            # Use format='metadata' to fetch only headers, not the body
            # This is MUCH faster than fetching full messages
            msg = (
                self.service.users()
                .messages()
                .get(
                    userId="me",
                    id=message_id,
                    format="metadata",
                    metadataHeaders=["Subject", "From", "Date"],
                )
                .execute()
            )

            # Extract headers
            headers = msg.get("payload", {}).get("headers", [])
            subject = ""
            sender = ""
            date = ""

            for header in headers:
                name = header.get("name", "")
                if name == "Subject":
                    subject = header.get("value", "")
                elif name == "From":
                    sender = header.get("value", "")
                elif name == "Date":
                    date = header.get("value", "")

            # Get label IDs and names
            label_ids = msg.get("labelIds", [])
            labels = self._get_label_names(label_ids)

            # Parse sender into name and email components
            sender_name, sender_email = parse_sender(sender)

            # Parse date into timestamp for sorting
            timestamp = parse_email_date(date)

            summary = {
                "id": msg.get("id", ""),
                "subject": subject or "(No Subject)",
                "sender": sender or "Unknown",
                "sender_name": sender_name,
                "sender_email": sender_email,
                "date": date,
                "timestamp": timestamp,
                "snippet": msg.get("snippet", ""),
                "labels": labels,
                "labelIds": label_ids,
                "is_unread": "UNREAD" in label_ids,
            }

            # Cache the result
            self._summary_cache.set(message_id, summary)

            return summary
        except Exception as e:
            self.logger.error(f"Error fetching summary for message {message_id}: {e}")
            # Return a placeholder entry so we don't skip messages
            return {
                "id": message_id,
                "subject": "(Error loading message)",
                "sender": "Unknown",
                "sender_name": "",
                "sender_email": "",
                "date": "",
                "timestamp": 0,
                "snippet": "",
                "labels": [],
                "labelIds": [],
                "is_unread": False,
            }

    # Bulk Operations
    def bulk_operation(
        self, message_ids: List[str], operation: Callable, *args
    ) -> Dict[str, bool]:
        """
        Generic bulk operation executor.

        Applies a given operation to multiple messages and returns the results.

        Args:
            message_ids: List of Gmail message IDs to process
            operation: Callable function to execute on each message
            *args: Additional arguments to pass to the operation function

        Returns:
            Dict mapping message IDs to operation success (True) or failure (False)

        Example:
            results = gmail_manager.bulk_operation(
                ['msg1', 'msg2'],
                gmail_manager.mark_as_read
            )
            # Returns: {'msg1': True, 'msg2': True}
        """
        results = {}
        for msg_id in message_ids:
            results[msg_id] = operation(msg_id, *args)
        return results
