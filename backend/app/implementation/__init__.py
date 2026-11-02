"""
VELTRIX P1.8 — Phase 7C Controlled Implementation & Validation Engine
"""

from backend.app.implementation.exceptions import (
    ApprovalBindingError,
    ConcurrencyConflictError,
    DiffVerificationError,
    ExecutionFailureError,
    ImplementationError,
    PreconditionFailureError,
    ResourceLimitExceededError,
    RollbackRequiredError,
    ScopeViolationError,
    UnsupportedChangeTypeError,
    ValidationFailureError,
)

__all__ = [
    "ImplementationError",
    "ApprovalBindingError",
    "ScopeViolationError",
    "PreconditionFailureError",
    "UnsupportedChangeTypeError",
    "ExecutionFailureError",
    "DiffVerificationError",
    "ValidationFailureError",
    "RollbackRequiredError",
    "ConcurrencyConflictError",
    "ResourceLimitExceededError",
]
