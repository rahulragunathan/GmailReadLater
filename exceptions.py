"""
Custom Exceptions and Error Messages Module

This module defines application-specific exceptions and centralized error
messages for Gmail Read Later. It provides a hierarchy of
exception classes that map to HTTP status codes for consistent API responses.

Exception Hierarchy:
    GmailAppError (base)
    ├── ValidationError (400 Bad Request)
    ├── AuthenticationError (401 Unauthorized)
    ├── NotFoundError (404 Not Found)
    └── GmailAPIError (502 Bad Gateway; 429 for a Gmail rate limit)

Usage:
    from exceptions import ValidationError, ErrorMessages

    if not message_ids:
        raise ValidationError(ErrorMessages.NO_MESSAGE_IDS)

API Error Handling:
    All exceptions in this module include:
    - message: Human-readable error description
    - status_code: HTTP status code for API responses

    The Flask app catches these exceptions and returns standardized
    JSON error responses with the appropriate HTTP status code.

Example:
    >>> from exceptions import GmailAppError, ValidationError
    >>> try:
    ...     raise ValidationError("Invalid input")
    ... except GmailAppError as e:
    ...     print(f"Error {e.status_code}: {e.message}")
    Error 400: Invalid input
"""


class ErrorMessages:
    """Centralized error messages for consistent user-facing errors."""

    # Validation errors
    REQUEST_BODY_REQUIRED = "Request body is required"
    NO_MESSAGE_IDS = "No message IDs provided"
    MESSAGE_IDS_MUST_BE_ARRAY = "message_ids must be an array"
    MAX_BULK_EXCEEDED = "Maximum 100 messages per bulk operation"
    LABEL_REQUIRED = "Label name is required"
    LABEL_MUST_BE_STRING = "Label must be a string"

    # Authentication errors
    AUTH_FAILED = "Authentication failed"
    CREDENTIALS_NOT_FOUND = "Credentials file not found"

    # API errors
    LABEL_NOT_FOUND = "Label not found"
    MESSAGE_NOT_FOUND = "Message not found"
    # Gmail failures, as the owner sees them. A fixed set: Gmail's own error
    # text stays in the log.
    RATE_LIMITED = "Rate limit quota exceeded. Wait a minute and try again."
    GMAIL_UNAVAILABLE = "Gmail is not responding. Try again in a few minutes."
    GMAIL_UNREACHABLE = "Could not reach Gmail. Check your connection and try again."
    GMAIL_REFUSED = "Gmail refused the request (HTTP {status})."
    # Anything else: its text may hold paths or library internals.
    UNEXPECTED = "Something went wrong."


class GmailAppError(Exception):
    """Base exception for all application errors."""

    def __init__(self, message: str, status_code: int = 500):
        self.message = message
        self.status_code = status_code
        super().__init__(self.message)


class ValidationError(GmailAppError):
    """Raised when input validation fails."""

    def __init__(self, message: str):
        super().__init__(message, status_code=400)


class NotFoundError(GmailAppError):
    """Raised when a requested resource is not found."""

    def __init__(self, message: str):
        super().__init__(message, status_code=404)


class AuthenticationError(GmailAppError):
    """Raised when authentication fails."""

    def __init__(self, message: str = "Authentication failed"):
        super().__init__(message, status_code=401)


class GmailAPIError(GmailAppError):
    """Raised when Gmail API calls fail."""

    def __init__(
        self, message: str, original_error: Exception = None, status_code: int = 502
    ):
        self.original_error = original_error
        super().__init__(message, status_code=status_code)
