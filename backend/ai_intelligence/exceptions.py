"""Typed, safe exceptions for AEGIS AI intelligence operations (never leak secrets)."""


class AegisAIError(Exception):
    """Base exception for AI integration failures."""

    code: str = "AI_ERROR"
    http_status: int = 502

    def __init__(self, message: str, *, code: str | None = None, http_status: int | None = None):
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if http_status is not None:
            self.http_status = http_status


class MissingApiKeyError(AegisAIError):
    code = "AI_NOT_CONFIGURED"
    http_status = 503


class AIQuotaExceededError(AegisAIError):
    code = "AI_QUOTA_EXCEEDED"
    http_status = 429


class AITimeoutError(AegisAIError):
    code = "AI_TIMEOUT"
    http_status = 504


class AINetworkError(AegisAIError):
    code = "AI_NETWORK_ERROR"
    http_status = 502


class AIModelError(AegisAIError):
    code = "AI_MODEL_ERROR"
    http_status = 502


class InvalidAIOutputError(AegisAIError):
    code = "INVALID_AI_OUTPUT"
    http_status = 502
