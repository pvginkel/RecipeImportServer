"""Base exceptions with user-ready messages.

These are template-provided base exceptions that all apps need. Add
app-specific exceptions below these base classes.
"""


class ConfigurationError(Exception):
    """Raised when application configuration is invalid."""

    pass


class BusinessLogicException(Exception):
    """Base exception class for business logic errors.

    All business logic exceptions include user-ready messages that can be
    displayed directly in the UI without client-side message construction.
    """

    def __init__(self, message: str, error_code: str) -> None:
        self.message = message
        self.error_code = error_code
        super().__init__(message)


class RecordNotFoundException(BusinessLogicException):
    """Exception raised when a requested record is not found."""

    def __init__(self, resource_type: str, identifier: str | int) -> None:
        message = f"{resource_type} {identifier} was not found"
        super().__init__(message, error_code="RECORD_NOT_FOUND")


class ResourceConflictException(BusinessLogicException):
    """Exception raised when attempting to create a resource that already exists."""

    def __init__(self, resource_type: str, identifier: str | int) -> None:
        message = f"A {resource_type.lower()} with {identifier} already exists"
        super().__init__(message, error_code="RESOURCE_CONFLICT")


class InvalidOperationException(BusinessLogicException):
    """Exception raised when an operation cannot be performed due to business rules."""

    def __init__(self, operation: str, cause: str) -> None:
        self.operation = operation
        self.cause = cause
        message = f"Cannot {operation} because {cause}"
        super().__init__(message, error_code="INVALID_OPERATION")


class RouteNotAvailableException(BusinessLogicException):
    """Exception raised when accessing endpoints that are not available in the current mode."""

    def __init__(
        self,
        message: str = "This endpoint is only available when the server is running in testing mode",
    ) -> None:
        super().__init__(message, error_code="ROUTE_NOT_AVAILABLE")


class AuthenticationException(BusinessLogicException):
    """Exception raised when authentication fails (missing, invalid, or expired token)."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="AUTHENTICATION_REQUIRED")


class AuthorizationException(BusinessLogicException):
    """Exception raised when the authenticated user lacks required permissions."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="AUTHORIZATION_FAILED")


class ValidationException(BusinessLogicException):
    """Exception raised for request validation failures (malformed input, invalid redirect, etc.)."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="VALIDATION_FAILED")


class NotConfiguredException(BusinessLogicException):
    """Exception raised when the service lacks the settings an operation needs."""

    def __init__(self, operation: str, missing: list[str]) -> None:
        self.operation = operation
        self.missing = missing
        message = f"Cannot {operation} because {describe_unset(missing)}"
        super().__init__(message, error_code="NOT_CONFIGURED")


class PayloadTooLargeException(BusinessLogicException):
    """Exception raised when a request carries more than the service takes."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="PAYLOAD_TOO_LARGE")


def describe_unset(settings: list[str]) -> str:
    """Say that the settings are not set: ``"A and B are not set"``."""
    if len(settings) == 1:
        return f"{settings[0]} is not set"
    return f"{', '.join(settings[:-1])} and {settings[-1]} are not set"
