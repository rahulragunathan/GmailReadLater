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
        - Rate limit handling (HTTP 429, and Gmail's rate-limit 403)

    Security:
        - HTML sanitization using bleach library
        - <script> tag/handler removal; <style> blocks and inline CSS are
          preserved verbatim (the body renders in a sandboxed iframe, which
          isolates their CSS from the app)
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
        Single-message modifications (mark read/unread, add/remove label,
        delete) use the `_modify_message()` wrapper, which executes the API
        call and invalidates caches. It does NOT swallow errors: a failure
        propagates so `@retry_with_backoff` can retry a transient one and the
        route can report a persistent one as 502 rather than reporting
        success for a write Gmail refused. On the failure path it always
        drops this message's cache entries, and drops the shared label counts
        too unless the status was a definitive rejection
        (DEFINITIVE_REJECTION_STATUSES) — anything else may have been applied
        before the response was lost. Bulk modifications use `bulk_modify()`
        (batchModify) and `bulk_delete_messages()` (trash via the batch
        endpoint), which report per-message outcomes and invalidate caches
        once per operation via `_invalidate_bulk()`.

    Reads That Can Fail:
        `get_label_messages()`, `_get_message_labels()`,
        `get_message_status()` and `get_message_details()` raise instead of
        returning an empty result, because an empty result is a legitimate
        answer that a caller cannot tell apart from a failure.
        `get_label_messages()` still returns [] for a label holding no
        messages, and for one that does not exist (`get_label_id()`
        establishes that separately) — what it no longer does is return []
        because the API call failed.

    Batched Reads:
        Multi-item reads (summaries, label counts) collect cache misses and
        fetch them through `_batched_fetch()` -> `_execute_batch()` — up to
        BATCH_CHUNK_SIZE requests per HTTP round-trip against the Gmail
        batch endpoint. Failures degrade per item (placeholder / omitted),
        never failing the whole page.

    Body Parsing Pipeline:
        `_get_message_body()` delegates to helper methods:
        - `_decode_body_data()` - Base64 decoding with error handling
        - `_extract_body_parts()` - Recursive multipart extraction
        - `_format_body_content()` - HTML/plain text formatting
"""

import base64
import json
import os
import re
import threading
import time
from email.utils import parsedate_to_datetime
from typing import List, Dict, Optional, Callable, Any, Tuple
from functools import wraps
from logger import AppLogger
from exceptions import ErrorMessages, NotFoundError
from googleapiclient.errors import HttpError
import ssl
import socket
from datetime import datetime
from bleach.css_sanitizer import CSSSanitizer
from bleach.html5lib_shim import Filter
from bleach.sanitizer import Cleaner

# Module-level logger for retry decorator
_module_logger = AppLogger("gmail_manager").get_logger()

# API and retry configuration constants
DEFAULT_REQUEST_TIMEOUT = 30
DEFAULT_MAX_RETRIES = 3
DEFAULT_CACHE_TTL = 300  # 5 minutes
DEFAULT_RETRY_DELAY = 1.0
DEFAULT_BACKOFF_FACTOR = 2.0
MAX_PAGE_SIZE = 500  # Gmail API max per request
# Requests per call to the Gmail batch HTTP endpoint. Gmail executes a
# batch's requests CONCURRENTLY and enforces a per-user concurrency cap
# (~10-15): 40-wide batches produced per-item 429 "Too many concurrent
# requests for user" errors in production, so stay at 10.
BATCH_CHUNK_SIZE = 10
# Statuses that mean Gmail definitively rejected a write, so no message and no
# label count changed. Used to decide whether a failed single-message write
# has to evict the shared label counts. 408 is deliberately absent: a timed-out
# request may still have been applied.
DEFINITIVE_REJECTION_STATUSES = frozenset({400, 401, 403, 404})
# Gmail reports an exhausted per-user quota as a 403 with one of these
# reasons, not as a 429. Google's guidance is to back off and retry it. The
# first two come in the body's `errors` list; RATE_LIMIT_EXCEEDED is the
# google.rpc ErrorInfo reason in its `details` list.
# Gmail applies nothing on a rate-limited request, so retrying a write is safe,
# and 403 stays in DEFINITIVE_REJECTION_STATUSES for cache eviction.
RATE_LIMIT_REASONS = frozenset(
    {"rateLimitExceeded", "userRateLimitExceeded", "RATE_LIMIT_EXCEEDED"}
)


def _error_reasons(error: HttpError) -> set:
    """
    Every `reason` in the error body's `errors` and `details` lists.

    Read from the raw body, not `error.error_details`: googleapiclient keeps
    only the first of those lists it finds, so a `details` list with no
    reason in it (a Help link) would hide the `errors` reason.
    """
    try:
        body = json.loads(error.content)
    except (TypeError, ValueError):
        return set()
    err = body.get("error") if isinstance(body, dict) else None
    if not isinstance(err, dict):
        return set()
    entries = []
    for key in ("errors", "details"):
        if isinstance(err.get(key), list):
            entries.extend(err[key])
    return {
        e["reason"]
        for e in entries
        if isinstance(e, dict) and isinstance(e.get("reason"), str)
    }


def is_rate_limit_error(error: HttpError) -> bool:
    """True for a 429, or a 403 whose reason is a rate limit."""
    status = error.resp.status
    if status == 429:
        return True
    return status == 403 and bool(_error_reasons(error) & RATE_LIMIT_REASONS)


def is_transient_http_error(error: HttpError) -> bool:
    """True for HTTP errors worth retrying: 5xx or a rate limit."""
    return error.resp.status >= 500 or is_rate_limit_error(error)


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
    "style",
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


# Attributes allowed on every element. Named so `_img_attribute_allowed` can
# re-admit them: bleach skips the "*" fallback for any element that supplies a
# callable.
GLOBAL_ATTRIBUTES = ["class", "id", "style", "title", "dir", "lang"]


def _img_attribute_allowed(tag, name, value):
    """Allow an <img> attribute, requiring src to be an absolute http(s) URL.

    The body renders in a srcdoc iframe, which resolves relative URLs against
    the PARENT document and, carrying allow-same-origin, sends the app's session
    cookie with them. So `<img src="/authorize">` in an email fires an
    authenticated request at the app the moment the message is opened — see
    KI-06. Requiring a scheme also rejects protocol-relative `//host/path`.

    This does not close KI-06: an absolute URL naming the app's own origin still
    reaches it, as does `url()` inside CSS, which this sanitizer passes through
    unparsed by design.
    """
    if name == "src":
        # Schemes are case-insensitive (RFC 3986), and browsers strip
        # whitespace around URL attributes before fetching, so normalise the
        # same way rather than dropping images over presentation.
        return value.strip().lower().startswith(("http://", "https://"))
    # bleach stops at an element-specific callable and never consults the "*"
    # list, so this has to re-admit the global attributes itself. Without it an
    # <img> silently loses class/style, which is exactly the newsletter
    # fidelity this feature exists to preserve.
    return name in GLOBAL_ATTRIBUTES or name in ("alt", "width", "height")


ALLOWED_ATTRIBUTES = {
    "*": GLOBAL_ATTRIBUTES,
    "a": ["href", "target", "rel"],
    "img": _img_attribute_allowed,
    # media carries the condition: without it a print-only or width-conditional
    # block becomes unconditional screen CSS.
    "style": GLOBAL_ATTRIBUTES + ["media"],
    "table": ["border", "cellpadding", "cellspacing", "width", "align"],
    "td": ["colspan", "rowspan", "width", "height", "align", "valign"],
    "th": ["colspan", "rowspan", "width", "height", "align", "valign"],
    "col": ["width", "span"],
    "colgroup": ["span"],
    "font": ["color", "face", "size"],
}


class _PassthroughCSSSanitizer(CSSSanitizer):
    """Pass inline ``style`` declarations through unchanged.

    Email bodies render inside a sandboxed iframe (see templates/message.html),
    so CSS declarations are contained — a rogue ``position: fixed`` cannot escape
    the frame to cover the app. We therefore keep inline styles verbatim for
    maximum newsletter fidelity instead of filtering them to bleach's property
    allowlist. bleach still requires a ``css_sanitizer`` object here, or it
    strips the ``style`` attribute wholesale.
    """

    def sanitize_css(self, style):
        return style


# Module-level so tinycss2 parsing setup happens once.
_CSS_SANITIZER = _PassthroughCSSSanitizer()


# Only numeric character references survive bleach's serializer unchanged, so
# only they can still mean "#" by the time the browser parses the srcdoc. A
# named entity such as `&num;` comes back as `&amp;num;`, which the browser
# reads as the literal relative URL `&num;…`. Decoding those too would misfile
# a real link as a fragment and strip its target.
# Digit counts are bounded: the largest valid code point is 0x10FFFF, so six
# hex or seven decimal digits. Leaving them unbounded let an email carrying
# `&#` + 5000 digits reach int(), which raises ValueError past Python's 4300
# digit limit and made the whole message fail to sanitize.
_NUMERIC_ENTITY = re.compile(r"&#(?:[xX]([0-9a-fA-F]{1,64})|(\d{1,64}));")

# The characters a browser's URL parser strips, per WHATWG: C0 controls and
# space. Python's str.strip() also removes Unicode whitespace such as U+00A0,
# which a browser keeps — so `&#160;#x` would look like a fragment here while
# really being a relative URL.
_URL_WHITESPACE = "".join(chr(c) for c in range(0x21))


def _browser_effective_href(value: str) -> str:
    """The href as the browser will see it after parsing the srcdoc."""

    def decode(match):
        hex_digits, dec_digits = match.groups()
        # Leading zeros are legal and bleach preserves them, so `&#000000035;`
        # really does reach the browser as '#'. Strip them before converting
        # rather than refusing to decode.
        raw = (hex_digits or dec_digits).lstrip("0") or "0"
        if len(raw) > (6 if hex_digits else 7):
            return match.group(0)
        code = int(raw, 16 if hex_digits else 10)
        # Mirror bleach's own validity condition. It rejects anything outside
        # this range and escapes the ampersand instead, so the browser sees a
        # literal string — decoding it here would disagree with what renders.
        if not 0 < code < 0x110000:
            return match.group(0)
        return chr(code)

    # Tab and newline are removed anywhere in a URL, not just at the ends.
    decoded = _NUMERIC_ENTITY.sub(decode, value)
    decoded = decoded.replace("\t", "").replace("\n", "").replace("\r", "")
    return decoded.strip(_URL_WHITESPACE)


class _LinkTargetFilter(Filter):
    """Force every email link into a new, disowned tab.

    The body renders in an iframe whose sandbox carries
    allow-popups-to-escape-sandbox, so a link opens an un-sandboxed tab. That
    tab would keep a window.opener handle on a frame that is same-origin with
    the app, which is enough to set window.opener.top.location and navigate the
    app's own tab to a phishing page.

    This overwrites whatever the email asked for rather than supplying a
    default: an element's own target beats a <base>, so `target="_self"` would
    otherwise navigate the iframe in place and `rel="opener"` would explicitly
    re-acquire the handle.
    """

    def __iter__(self):
        for token in Filter.__iter__(self):
            if token.get("type") in ("StartTag", "EmptyTag") and (
                token.get("name") == "a"
            ):
                data = token.setdefault("data", {})
                # Classify on the href as the browser will resolve it, not on
                # the raw attribute text: `&#x23;x` is the fragment `#x`.
                href = _browser_effective_href(data.get((None, "href")) or "")
                if href and not href.startswith("#"):
                    data[(None, "target")] = "_blank"
                    data[(None, "rel")] = "noopener noreferrer"
                else:
                    # An <a> with no href, or a fragment-only href, is
                    # in-document navigation — a newsletter's table of
                    # contents. Leave it to scroll, but drop whatever
                    # target/rel the email set: `<a href="#x" target="_blank">`
                    # would otherwise open a second copy of this page.
                    data.pop((None, "target"), None)
                    data.pop((None, "rel"), None)
            yield token


# A bleach Cleaner owns a stateful html5lib parser and is NOT thread-safe.
# Production runs one gunicorn worker with eight threads, and sharing a single
# Cleaner across them corrupts the parse ("Tried to process start tag p in
# RCDATA/RAWTEXT mode") and can hand one message's body to another request.
# Building one per call is the simplest thing that cannot go wrong: measured at
# ~0.1 ms, against a call path that has already waited on the Gmail API.
# test_sanitize_html_is_thread_safe reproduces the shared-instance failure.
def _build_cleaner() -> Cleaner:
    """A Cleaner for this call. Never share one between threads."""
    cleaner = Cleaner(
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        css_sanitizer=_CSS_SANITIZER,
        filters=[_LinkTargetFilter],
        strip=True,
    )
    # bleach's default serializer entity-escapes `<`/`>`/`&` inside <style>
    # text, corrupting CSS (`a > span` -> `a &gt; span`, a selector the browser
    # drops). escape_rcdata=False emits rawtext (<style>) content verbatim;
    # regular text nodes are still escaped. Boundary-safe by construction:
    # html5lib ends a rawtext element at the first literal `</style>`, so its
    # text can never contain one and verbatim emission cannot break out.
    # Entities already in the source stay escaped — matching browsers, which
    # also don't decode entities inside <style>.
    #
    # NOTE: `escape_rcdata` is an html5lib serializer attribute, not part of
    # bleach's documented public API, so a bleach/html5lib upgrade could rename
    # or drop it. The failure mode is benign (CSS reverts to being escaped —
    # cosmetic, not a security hole) and
    # test_style_block_child_combinator_preserved fails loudly if it happens.
    cleaner.serializer.escape_rcdata = False
    return cleaner


# bleach's own convert_entity() calls int() on a numeric character reference
# with no length guard, so `&#` followed by thousands of digits raises
# ValueError (Python refuses int() past 4300 digits) before bleach's range
# check runs — and the whole message fails to render. Any reference that long
# is invalid anyway, so defang the ampersand and let it show as literal text,
# which is roughly what a browser does with an unparseable reference.
_OVERLONG_ENTITY = re.compile(r"&(#(?:[xX][0-9a-fA-F]+|[0-9]+);)")


# No legitimate reference needs anywhere near this many characters, padded or
# not. Bounding the RAW run matters as well as the significant one: leading
# zeros keep the value small while still handing bleach a digit string long
# enough to trip int(). Comfortably under Python's 4300-digit limit.
_MAX_ENTITY_CHARS = 64


def _defang_overlong_entities(html_content: str) -> str:
    def replace(match):
        body = match.group(1)
        is_hex = body[1] in "xX"
        digits = body[2:-1] if is_hex else body[1:-1]
        limit = 6 if is_hex else 7
        if len(digits) > _MAX_ENTITY_CHARS or len(digits.lstrip("0")) > limit:
            return "&amp;" + body
        return match.group(0)

    return _OVERLONG_ENTITY.sub(replace, html_content)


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

    # Remove <script> tags and their contents entirely (bleach.clean with
    # strip=True removes the tag but leaves its text content behind).
    html_content = re.sub(
        r"<script[^>]*>.*?</script>", "", html_content, flags=re.IGNORECASE | re.DOTALL
    )
    html_content = _defang_overlong_entities(html_content)

    return _build_cleaner().clean(html_content)


class CacheStore:
    """
    Generic cache store with TTL support and automatic cleanup.

    Features:
        - Time-based expiration (TTL) for all cached entries
        - Automatic cleanup of expired entries every N set operations
        - Thread-safe: all operations guarded by an RLock (the Flask dev
          server runs threaded, so requests may touch caches concurrently)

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
        self._lock = threading.RLock()

    def get(self, key: str) -> Optional[Any]:
        """Get item from cache if valid."""
        with self._lock:
            if key not in self._data:
                return None
            if not self._is_valid(key):
                self.remove(key)
                return None
            return self._data[key]

    def set(self, key: str, value: Any):
        """Set item in cache with automatic periodic cleanup."""
        with self._lock:
            self._data[key] = value
            self._timestamps[key] = datetime.now()

            # Periodically clean expired entries
            self._operation_count += 1
            if self._operation_count >= self._CLEANUP_FREQUENCY:
                self._operation_count = 0
                self._clean_expired()

    def remove(self, key: str):
        """Remove item from cache."""
        with self._lock:
            self._data.pop(key, None)
            self._timestamps.pop(key, None)

    def _is_valid(self, key: str) -> bool:
        """Check if cached item is still valid."""
        with self._lock:
            if key not in self._timestamps:
                return False
            age = (datetime.now() - self._timestamps[key]).total_seconds()
            return age < self.ttl

    def _clean_expired(self) -> int:
        """Remove expired items and return count of removed items."""
        with self._lock:
            expired = [
                k for k in list(self._timestamps.keys()) if not self._is_valid(k)
            ]
            for key in expired:
                self.remove(key)
            return len(expired)

    def contains(self, key: str) -> bool:
        """Check if key exists and is valid."""
        with self._lock:
            return key in self._data and self._is_valid(key)

    def clear(self):
        """Clear all items from cache."""
        with self._lock:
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
        - Rate limiting: HTTP 429, or a 403 whose reason is a rate limit

    Non-Retryable Errors:
        - Other client errors: HTTP 4xx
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
                    if is_transient_http_error(e):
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
        _labels_cache: All labels (no TTL, and nothing clears it — see KI-08)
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
    def _execute_batch(self, keyed_requests) -> Dict[str, Tuple[Any, Any]]:
        """
        Execute multiple API requests in one round-trip via the Gmail batch
        HTTP endpoint.

        Args:
            keyed_requests: List of (key, HttpRequest) pairs. Keys must be
                unique strings (message IDs / label IDs).

        Returns:
            Dict mapping each key to (response, exception); exactly one of
            the pair is None. A failed item does not fail the batch.

        Raises:
            HttpError: If the batch request itself fails (after retries).
        """
        results: Dict[str, Tuple[Any, Any]] = {}

        def _collect(request_id, response, exception):
            results[request_id] = (response, exception)

        batch = self.service.new_batch_http_request(callback=_collect)
        for key, request in keyed_requests:
            batch.add(request, request_id=key)
        batch.execute()
        return results

    def _batched_fetch(
        self, keys: List[str], build_request: Callable
    ) -> Dict[str, Any]:
        """
        Fetch many items through the batch endpoint, degrading per item.

        Deduplicates keys (batch.add rejects duplicate request IDs), issues
        up to BATCH_CHUNK_SIZE requests per HTTP round-trip, and treats
        failures — a failed batch call or a failed item within one — as
        missing entries in the result rather than raised exceptions, so a
        partial outage degrades the page instead of killing it.

        Items that fail with a retryable error (429 — notably Gmail's
        per-user concurrency cap — or 5xx) are re-batched with exponential
        backoff up to self.max_retries additional rounds before being
        dropped from the result.

        Args:
            keys: Item keys (message or label IDs); duplicates collapsed
            build_request: Callable mapping a key to an HttpRequest

        Returns:
            Dict mapping each successfully fetched key to its response.
            Failed keys are absent.
        """
        responses: Dict[str, Any] = {}
        pending = list(dict.fromkeys(keys))
        delay = DEFAULT_RETRY_DELAY

        for attempt in range(self.max_retries + 1):
            if attempt > 0:
                self.logger.info(
                    f"Retrying {len(pending)} rate-limited batch items "
                    f"(attempt {attempt + 1}/{self.max_retries + 1})"
                )
                time.sleep(delay)
                delay *= DEFAULT_BACKOFF_FACTOR

            retryable: List[str] = []
            for start in range(0, len(pending), BATCH_CHUNK_SIZE):
                chunk = pending[start : start + BATCH_CHUNK_SIZE]
                keyed_requests = [(key, build_request(key)) for key in chunk]
                try:
                    results = self._execute_batch(keyed_requests)
                except Exception as e:
                    self.logger.error(
                        f"Batch request failed for {len(chunk)} items: {e}"
                    )
                    continue

                for key in chunk:
                    response, exception = results.get(key, (None, None))
                    if response is not None and exception is None:
                        responses[key] = response
                    elif isinstance(exception, HttpError) and is_transient_http_error(
                        exception
                    ):
                        retryable.append(key)
                    else:
                        self.logger.error(f"Batch item {key} failed: {exception}")

            pending = retryable
            if not pending:
                break

        for key in pending:
            self.logger.error(f"Batch item {key} still rate-limited after retries")

        return responses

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
        self, label_name: str, max_results: int = None
    ) -> List[Dict]:
        """
        Get messages from one label, walking nextPageToken to the end.

        Args:
            label_name: Name of the label to fetch messages from
            max_results: Maximum number of messages to return (None for all messages)

        Returns:
            List of message objects (contains 'id' and 'threadId'). Empty only
            when the label itself does not exist.

        Raises:
            Whatever the Gmail call raises. Returning [] on error made a failed
            listing look exactly like an empty label, and hid the failure from
            @retry_with_backoff so nothing was retried. (KI-02)
        """
        label_id = self.get_label_id(label_name)
        if not label_id:
            return []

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

        # No local try/except here: transient failures (SSL/timeout/5xx/429)
        # must propagate to @retry_with_backoff so they get retried, and a
        # persistent failure must raise so the caller renders an error page
        # instead of a silently-empty message shell. (A previous catch-all
        # returned {} on any error, which both defeated the retry decorator
        # and produced broken pages with an empty message id.)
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

    def _require_label_id(self, label_name: str) -> str:
        """
        Resolve a label name to its id, raising if there is no such label.

        Returning None here used to make add_label/remove_label answer False
        without raising, which the routes then reported as success — the
        message never got the label and nothing said so. (KI-01)
        """
        label_id = self.get_label_id(label_name)
        if not label_id:
            self.logger.error(f"No such label: {label_name}")
            raise NotFoundError(ErrorMessages.LABEL_NOT_FOUND)
        return label_id

    def _modify_message(
        self, message_id: str, operation_name: str, api_call: Callable
    ) -> None:
        """
        Generic wrapper for message modification operations.

        Args:
            message_id: The Gmail message ID to modify
            operation_name: Human-readable name for logging (e.g., "mark as read")
            api_call: Callable that performs the Gmail API operation

        Raises:
            Whatever the Gmail call raises. There is deliberately no
            catch-all: a transient failure must reach @retry_with_backoff on
            the calling method, and a persistent one must reach the route so
            it answers 502 instead of {"success": true} for a write Gmail
            refused. (KI-01)
        """
        try:
            api_call()
        except HttpError as e:
            # Either way this message's cached copy is untrustworthy. Whether
            # the SHARED label counts are still good depends on why the call
            # failed, and only a definitive rejection lets us keep them.
            #
            # The set is a whitelist, not "any 4xx": 408 is a client-error
            # status for a request that timed out, so the write may well have
            # landed, and an unfamiliar 4xx (409, 412, 423, ...) says nothing
            # either way. Anything not listed falls through to the ambiguous
            # branch, which costs one refetch rather than serving a stale
            # count.
            definitive = e.resp.status in DEFINITIVE_REJECTION_STATUSES
            self._invalidate_caches(message_id, clear_label_counts=not definitive)
            raise
        except Exception:
            # A timeout or connection error says nothing about whether Gmail
            # applied the change, so treat it as ambiguous too.
            self._invalidate_caches(message_id)
            raise
        self._invalidate_caches(message_id)
        self.logger.debug(f"Successfully {operation_name} for message {message_id}")

    @retry_with_backoff()
    def remove_label(self, message_id: str, label_name: str) -> None:
        label_id = self._require_label_id(label_name)

        self._modify_message(
            message_id,
            f"removing label '{label_name}'",
            lambda: self.service.users()
            .messages()
            .modify(userId="me", id=message_id, body={"removeLabelIds": [label_id]})
            .execute(),
        )

    @retry_with_backoff()
    def mark_as_read(self, message_id: str) -> None:
        self._modify_message(
            message_id,
            "marking as read",
            lambda: self.service.users()
            .messages()
            .modify(userId="me", id=message_id, body={"removeLabelIds": ["UNREAD"]})
            .execute(),
        )

    @retry_with_backoff()
    def delete_message(self, message_id: str) -> None:
        self._modify_message(
            message_id,
            "deleting",
            lambda: self.service.users()
            .messages()
            .trash(userId="me", id=message_id)
            .execute(),
        )

    def _get_label_details_many(self, label_ids: List[str]) -> Dict[str, Dict]:
        """
        Get message counts for multiple labels, batching cache misses into
        one API round-trip per BATCH_CHUNK_SIZE labels.

        Args:
            label_ids: Label IDs to fetch details for

        Returns:
            Dict mapping label ID to the label resource. Labels that fail to
            fetch are omitted (callers default their counts to zero).
        """
        self._label_details_cache.clean_expired()

        details: Dict[str, Dict] = {}
        misses: List[str] = []
        for label_id in label_ids:
            cached = self._label_details_cache.get(label_id)
            if cached is not None:
                details[label_id] = cached
            else:
                misses.append(label_id)

        fetched = self._batched_fetch(
            misses,
            lambda label_id: self.service.users()
            .labels()
            .get(userId="me", id=label_id),
        )
        for label_id, response in fetched.items():
            self._label_details_cache.set(label_id, response)
            details[label_id] = response

        return details

    def get_label_counts(self, label_name: str) -> Optional[Dict]:
        """
        Exact message counts for a single label (cached, batched fetch).

        Returns:
            Label resource with messagesTotal / messagesUnread, or None if
            the label doesn't exist or the fetch failed.
        """
        label_id = self.get_label_id(label_name)
        if not label_id:
            return None
        return self._get_label_details_many([label_id]).get(label_id)

    def get_immediate_children(self, parent_label: str) -> List[Dict]:
        """Get only direct children of a label (not all descendants)"""
        all_labels = self.get_labels()
        parent_depth = parent_label.count("/")

        # First pass: collect immediate children (depth = parent_depth + 1)
        child_labels = [
            label
            for label in all_labels
            if label["type"] == "user"
            and label["name"].startswith(parent_label + "/")
            and label["name"].count("/") == parent_depth + 1
        ]

        # Fetch counts for all children in one batched round-trip
        details = self._get_label_details_many([label["id"] for label in child_labels])

        children = []
        for label in child_labels:
            name = label["name"]
            result = details.get(label["id"], {})
            children.append(
                {
                    "id": label["id"],
                    "name": name,
                    "short_name": name.replace(parent_label + "/", ""),
                    "message_count": result.get("messagesTotal", 0),
                    "unread_count": result.get("messagesUnread", 0),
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
    def mark_as_unread(self, message_id: str) -> None:
        """Mark a message as unread"""
        self._modify_message(
            message_id,
            "marking as unread",
            lambda: self.service.users()
            .messages()
            .modify(userId="me", id=message_id, body={"addLabelIds": ["UNREAD"]})
            .execute(),
        )

    @retry_with_backoff()
    def add_label(self, message_id: str, label_name: str) -> None:
        """Add a label to a message"""
        label_id = self._require_label_id(label_name)

        self._modify_message(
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
            List of label IDs

        Raises:
            Whatever the Gmail call raises. Returning [] on error used to make
            a failed lookup indistinguishable from "read, and not saved to
            Read Later". (KI-04)
        """
        message = (
            self.service.users()
            .messages()
            .get(userId="me", id=message_id, format="minimal")
            .execute()
        )
        return message.get("labelIds", [])

    def get_message_status(self, message_id: str, label_name: str) -> Dict[str, bool]:
        """
        Read status and label presence for a message, from ONE fetch.

        Both fields come from the same label list so they cannot describe
        different snapshots — the route used to ask twice, once per field.

        Args:
            message_id: The Gmail message ID
            label_name: Label whose presence to report (e.g. "Read Later")

        Returns:
            {"is_read": bool, "has_read_later": bool}

        Raises:
            Whatever the Gmail call raises.
        """
        label_ids = self._get_message_labels(message_id)
        # A label that does not exist is a true "no", not a swallowed failure:
        # the message cannot carry a label Gmail does not have.
        wanted_id = self.get_label_id(label_name)
        return {
            "is_read": "UNREAD" not in label_ids,
            "has_read_later": wanted_id in label_ids,
        }

    def get_message_summaries(self, messages: List[Dict]) -> List[Dict]:
        """
        Get lightweight message summaries for list views (metadata only, no body).

        This method fetches only the essential information needed for email lists:
        subject, sender, date, snippet, and labels. It does NOT fetch the full
        message body, making it much faster for displaying large lists.

        Args:
            messages: Gmail message resources as returned by messages.list —
                dicts carrying 'id' and 'threadId', not bare id strings

        Returns:
            List of message summary dicts with id, subject, sender, date, snippet,
            labels, labelIds, and is_unread fields, in the order given
        """
        self._summary_cache.clean_expired()

        summaries_by_id: Dict[str, Dict] = {}
        misses: List[str] = []
        for msg in messages:
            message_id = msg["id"]
            cached = self._summary_cache.get(message_id)
            if cached is not None:
                summaries_by_id[message_id] = cached
            else:
                misses.append(message_id)

        fetched = self._batched_fetch(
            misses,
            lambda message_id: self.service.users()
            .messages()
            .get(
                userId="me",
                id=message_id,
                format="metadata",
                metadataHeaders=["Subject", "From", "Date"],
            ),
        )

        for message_id in dict.fromkeys(misses):
            response = fetched.get(message_id)
            if response is None:
                summaries_by_id[message_id] = self._summary_placeholder(message_id)
            else:
                summary = self._build_summary(response)
                self._summary_cache.set(message_id, summary)
                summaries_by_id[message_id] = summary

        return [summaries_by_id[msg["id"]] for msg in messages]

    def _build_summary(self, msg: Dict) -> Dict:
        """
        Build a summary dict from a messages.get(format='metadata') response.

        Args:
            msg: Raw Gmail API message resource with metadata headers

        Returns:
            Message summary dict (see get_message_summaries)
        """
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

        label_ids = msg.get("labelIds", [])
        sender_name, sender_email = parse_sender(sender)

        return {
            "id": msg.get("id", ""),
            "subject": subject or "(No Subject)",
            "sender": sender or "Unknown",
            "sender_name": sender_name,
            "sender_email": sender_email,
            "date": date,
            "timestamp": parse_email_date(date),
            "snippet": msg.get("snippet", ""),
            "labels": self._get_label_names(label_ids),
            "labelIds": label_ids,
            "is_unread": "UNREAD" in label_ids,
        }

    @staticmethod
    def _summary_placeholder(message_id: str) -> Dict:
        """Placeholder summary for a message that failed to load."""
        return {
            "id": message_id,
            "subject": "Message not loaded — refresh to try again",
            "sender": "—",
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
    @retry_with_backoff()
    def _batch_modify_call(self, body: Dict):
        """Execute a batchModify API call (retried on transient failures)."""
        return (
            self.service.users()
            .messages()
            .batchModify(userId="me", body=body)
            .execute()
        )

    def bulk_modify(
        self,
        message_ids: List[str],
        add_label_ids: List[str] = None,
        remove_label_ids: List[str] = None,
    ) -> Dict[str, bool]:
        """
        Add/remove labels on multiple messages with a single batchModify call.

        Gmail's batchModify accepts up to 1000 message IDs per call and is
        atomic from our perspective: it either succeeds for all messages or
        the call fails.

        Args:
            message_ids: Gmail message IDs to modify
            add_label_ids: Label IDs to add (e.g. ["UNREAD"])
            remove_label_ids: Label IDs to remove

        Returns:
            Dict mapping message IDs to success (True) or failure (False)
        """
        if not message_ids:
            return {}

        body: Dict[str, Any] = {"ids": list(message_ids)}
        if add_label_ids:
            body["addLabelIds"] = add_label_ids
        if remove_label_ids:
            body["removeLabelIds"] = remove_label_ids

        try:
            self._batch_modify_call(body)
            results = {msg_id: True for msg_id in dict.fromkeys(message_ids)}
            self.logger.debug(f"Bulk modified {len(message_ids)} messages")
        except HttpError as e:
            if e.resp.status == 400:
                # A single stale/invalid id (e.g. deleted from another device
                # since the page loaded) makes batchModify reject the whole
                # batch with 400. Retry per-message through the batch endpoint
                # so the valid ids still apply and only the bad id(s) fail.
                self.logger.warning(
                    f"batchModify rejected the batch (400); falling back to "
                    f"per-message modify for {len(message_ids)} ids: {e}"
                )
                results = self._per_message_modify(
                    message_ids, add_label_ids, remove_label_ids
                )
            else:
                self.logger.error(
                    f"Bulk modify failed for {len(message_ids)} messages: {e}"
                )
                results = {msg_id: False for msg_id in dict.fromkeys(message_ids)}
        except Exception as e:
            self.logger.error(
                f"Bulk modify failed for {len(message_ids)} messages: {e}"
            )
            results = {msg_id: False for msg_id in dict.fromkeys(message_ids)}

        # batchModify is not guaranteed atomic server-side: even after a
        # failed call, drop cached state that may reflect a partial apply.
        self._invalidate_bulk(message_ids)
        return results

    def _per_message_modify(
        self,
        message_ids: List[str],
        add_label_ids: List[str] = None,
        remove_label_ids: List[str] = None,
    ) -> Dict[str, bool]:
        """Apply the same label change one message at a time via the batch
        endpoint, so one invalid id doesn't fail the others. Returns per-id
        success/failure (failed ids are absent from the batch result)."""
        modify_body: Dict[str, Any] = {}
        if add_label_ids:
            modify_body["addLabelIds"] = add_label_ids
        if remove_label_ids:
            modify_body["removeLabelIds"] = remove_label_ids
        fetched = self._batched_fetch(
            message_ids,
            lambda msg_id: self.service.users()
            .messages()
            .modify(userId="me", id=msg_id, body=modify_body),
        )
        return {msg_id: msg_id in fetched for msg_id in dict.fromkeys(message_ids)}

    def _invalidate_bulk(self, message_ids: List[str]):
        """Invalidate per-message caches, then clear label counts once."""
        for msg_id in message_ids:
            self._invalidate_caches(msg_id, clear_label_counts=False)
        self._label_details_cache.clear()

    def _bulk_label_operation(
        self, message_ids: List[str], label_name: str, add: bool
    ) -> Dict[str, bool]:
        """Resolve a label name and bulk add/remove it."""
        label_id = self.get_label_id(label_name)
        if not label_id:
            self.logger.error(f"Label not found for bulk operation: {label_name}")
            return {msg_id: False for msg_id in message_ids}
        if add:
            return self.bulk_modify(message_ids, add_label_ids=[label_id])
        return self.bulk_modify(message_ids, remove_label_ids=[label_id])

    def bulk_add_label(
        self, message_ids: List[str], label_name: str
    ) -> Dict[str, bool]:
        """Add a label (by name) to multiple messages in one API call."""
        return self._bulk_label_operation(message_ids, label_name, add=True)

    def bulk_remove_label(
        self, message_ids: List[str], label_name: str
    ) -> Dict[str, bool]:
        """Remove a label (by name) from multiple messages in one API call."""
        return self._bulk_label_operation(message_ids, label_name, add=False)

    def bulk_delete_messages(self, message_ids: List[str]) -> Dict[str, bool]:
        """
        Move multiple messages to Trash via the batch HTTP endpoint.

        Gmail has no bulk trash API (batchDelete is permanent deletion, which
        this app deliberately never uses), so individual trash calls are sent
        through the batch endpoint: one HTTP round-trip per BATCH_CHUNK_SIZE
        messages, with per-message success/failure.

        Args:
            message_ids: Gmail message IDs to trash

        Returns:
            Dict mapping message IDs to success (True) or failure (False).
            Duplicate input IDs are collapsed.
        """
        fetched = self._batched_fetch(
            message_ids,
            lambda msg_id: self.service.users()
            .messages()
            .trash(userId="me", id=msg_id),
        )
        results = {msg_id: msg_id in fetched for msg_id in dict.fromkeys(message_ids)}
        self._invalidate_bulk([msg_id for msg_id, ok in results.items() if ok])
        return results
