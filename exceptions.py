"""
Custom exceptions for the Gmail Read Later application.

This module defines application-specific exceptions for better error handling
and more informative error messages.
"""


# Standardized error messages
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
    API_ERROR = "Gmail API error occurred"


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

    def __init__(self, message: str, original_error: Exception = None):
        self.original_error = original_error
        super().__init__(message, status_code=502)
