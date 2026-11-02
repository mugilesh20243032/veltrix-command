"""
VELTRIX P1.8 — Phase 7C Implementation Engine Exceptions
Typed domain exceptions for controlled implementation and validation lifecycle.
"""

class ImplementationError(Exception):
    """Base exception for implementation engine failures."""
    def __init__(self, message: str, details: dict = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ApprovalBindingError(ImplementationError):
    """Raised when proposal is unapproved, version mismatched, or approvals stale/revoked."""
    pass


class ScopeViolationError(ImplementationError):
    """Raised when an action or diff references files outside the approved target scope."""
    pass


class PreconditionFailureError(ImplementationError):
    """Raised when workspace, source revision, or environment preconditions fail."""
    pass


class UnsupportedChangeTypeError(ImplementationError):
    """Raised when an unapproved or blocked change type (e.g. CODE, MODEL) is attempted."""
    pass


class ExecutionFailureError(ImplementationError):
    """Raised when an action fails during bounded execution."""
    pass


class DiffVerificationError(ImplementationError):
    """Raised when actual diff does not match expected diff or contains unexpected files."""
    pass


class ValidationFailureError(ImplementationError):
    """Raised when validation suite, regression check, or metric replay fails."""
    pass


class RollbackRequiredError(ImplementationError):
    """Raised when an execution or validation failure triggers mandatory rollback."""
    pass


class ConcurrencyConflictError(ImplementationError):
    """Raised when another active implementation shares overlapping target scope."""
    pass


class ResourceLimitExceededError(ImplementationError):
    """Raised when timeout, max diff bytes, or max changed files limits are breached."""
    pass
