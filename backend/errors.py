"""Typed HTTP / domain exceptions for unified error envelopes."""
from __future__ import annotations


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details or {}

    def to_dict(self) -> dict:
        payload = {"code": self.code, "message": self.message}
        if self.details:
            payload["details"] = self.details
        return {"error": payload}


class ValidationError(AppError):
    def __init__(self, message: str, field: str | None = None, details: dict | None = None):
        d = dict(details or {})
        if field:
            d["field"] = field
        super().__init__(400, "VALIDATION_ERROR", message, d)


class UnauthorizedError(AppError):
    def __init__(self, message: str = "Authentication required."):
        super().__init__(401, "UNAUTHORIZED", message)


class ForbiddenError(AppError):
    def __init__(self, message: str = "You do not have permission to perform this action."):
        super().__init__(403, "FORBIDDEN", message)


class NotFoundError(AppError):
    def __init__(self, message: str = "Resource not found."):
        super().__init__(404, "NOT_FOUND", message)


class ConflictError(AppError):
    def __init__(self, message: str = "Resource conflict."):
        super().__init__(409, "CONFLICT", message)


class RateLimitError(AppError):
    def __init__(self, message: str = "Too many requests. Please wait and try again."):
        super().__init__(429, "RATE_LIMITED", message)
