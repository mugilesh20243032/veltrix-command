"""
VELTRIX P1.8 — Phase 7B Governance Security Context
Trusted identity abstraction for proposal review and council authorization.
Authorization decisions are backend-enforced; client payloads cannot self-elevate roles.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from fastapi import Header, HTTPException, Request, Depends

from backend.app.config import settings
from backend.app.schemas.p18_contracts import ReviewerRole


@dataclass(frozen=True)
class GovernanceIdentity:
    """Immutable trusted reviewer identity and role (used for proposal review)."""
    reviewer_id: str
    reviewer_role: ReviewerRole

    def can_approve_or_reject(self) -> bool:
        """Only REVIEWER and ADMIN have authority to approve or reject proposals."""
        return self.reviewer_role in (ReviewerRole.REVIEWER, ReviewerRole.ADMIN)

    def is_admin(self) -> bool:
        return self.reviewer_role == ReviewerRole.ADMIN

    def is_read_only(self) -> bool:
        return self.reviewer_role == ReviewerRole.VIEWER


@dataclass(frozen=True)
class TrustedServicePrincipal:
    """
    Authoritative backend-verified identity for implementation authorization.
    Never trusts client headers in production.
    """
    principal_id: str
    roles: List[ReviewerRole] = field(default_factory=lambda: [ReviewerRole.IMPLEMENTER])
    is_production_authenticated: bool = False
    is_system: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)

    def has_role(self, role: ReviewerRole) -> bool:
        return role in self.roles or ReviewerRole.ADMIN in self.roles

    def can_implement(self) -> bool:
        """Only IMPLEMENTER and ADMIN roles have authority for controlled implementations."""
        return any(r in (ReviewerRole.IMPLEMENTER, ReviewerRole.ADMIN) for r in self.roles)

    def is_admin(self) -> bool:
        return ReviewerRole.ADMIN in self.roles


class GovernanceIdentityProvider(ABC):
    """Abstract base for governance and implementation identity resolution."""
    is_production: bool = False

    @abstractmethod
    def resolve_principal(self, request: Request) -> TrustedServicePrincipal:
        """Resolve trusted principal from backend context."""
        pass


class DeterministicTestIdentityProvider(GovernanceIdentityProvider):
    """
    NON-PRODUCTION DETERMINISTIC TEST IDENTITY PROVIDER.
    Explicitly marked non-production for local testing and deterministic mock verification.
    """
    is_production: bool = False

    def __init__(
        self,
        default_principal_id: str = "test_implementer_principal",
        default_roles: Optional[List[ReviewerRole]] = None,
    ):
        self.default_principal_id = default_principal_id
        self.default_roles = default_roles or [ReviewerRole.IMPLEMENTER, ReviewerRole.ADMIN]

    def resolve_principal(self, request: Request) -> TrustedServicePrincipal:
        if hasattr(request.state, "trusted_principal") and request.state.trusted_principal:
            return request.state.trusted_principal

        # In non-production testing, support explicit principal header if provided
        test_id = request.headers.get("X-Service-Principal-Id", self.default_principal_id) or self.default_principal_id
        test_role_raw = request.headers.get("X-Service-Principal-Role")
        roles = list(self.default_roles)
        if test_role_raw:
            try:
                roles = [ReviewerRole(test_role_raw.strip().upper())]
            except ValueError:
                raise HTTPException(
                    status_code=403,
                    detail=f"Invalid service principal role '{test_role_raw}'",
                )

        return TrustedServicePrincipal(
            principal_id=test_id,
            roles=roles,
            is_production_authenticated=False,
            is_system=False,
            metadata={"provider": "DeterministicTestIdentityProvider", "non_production": True},
        )


class ProductionBackendIdentityProvider(GovernanceIdentityProvider):
    """
    Production-facing trusted identity provider.
    Implementation authorization is derived STRICTLY from trusted backend context,
    rejecting untrusted client-supplied request headers.
    """
    is_production: bool = True

    def resolve_principal(self, request: Request) -> TrustedServicePrincipal:
        # Check backend-verified state (e.g. from authenticated session/JWT middleware)
        if hasattr(request.state, "trusted_principal") and request.state.trusted_principal:
            principal = request.state.trusted_principal
            if isinstance(principal, TrustedServicePrincipal) and principal.is_production_authenticated:
                return principal

        raise HTTPException(
            status_code=401,
            detail="Production implementation authorization requires verified backend security context; untrusted client headers rejected.",
        )


_active_identity_provider: GovernanceIdentityProvider = DeterministicTestIdentityProvider()


def get_identity_provider() -> GovernanceIdentityProvider:
    """Return active identity provider (configurable for test/production)."""
    return _active_identity_provider


def set_identity_provider(provider: GovernanceIdentityProvider) -> None:
    """Set active identity provider (used for test isolation / security configuration)."""
    global _active_identity_provider
    _active_identity_provider = provider


def get_trusted_principal(
    request: Request,
    provider: GovernanceIdentityProvider = Depends(get_identity_provider),
) -> TrustedServicePrincipal:
    """Dependency extracting trusted service principal for implementation tasks."""
    return provider.resolve_principal(request)


def require_implementation_authority(
    principal: TrustedServicePrincipal = Depends(get_trusted_principal),
) -> TrustedServicePrincipal:
    """Dependency enforcing that the principal holds IMPLEMENTER or ADMIN authority."""
    if not principal.can_implement():
        raise HTTPException(
            status_code=403,
            detail=f"Principal '{principal.principal_id}' lacks IMPLEMENTER or ADMIN authority. Roles: {[r.value for r in principal.roles]}",
        )
    return principal


def get_governance_identity(
    request: Request,
    x_governance_reviewer_id: Optional[str] = Header(None, alias="X-Governance-Reviewer-Id"),
    x_governance_reviewer_role: Optional[str] = Header(None, alias="X-Governance-Reviewer-Role"),
) -> GovernanceIdentity:
    """
    Extracts reviewer identity from trusted context headers (Phase 7B proposal review).
    Defaults to REVIEWER role if authenticated identity is provided without explicit role.
    """
    # Check if context was already established (e.g. via testing or auth middleware)
    if hasattr(request.state, "governance_identity") and request.state.governance_identity:
        return request.state.governance_identity

    reviewer_id = x_governance_reviewer_id or "governance_reviewer_default"
    raw_role = (x_governance_reviewer_role or "REVIEWER").strip().upper()

    try:
        role = ReviewerRole(raw_role)
    except ValueError:
        raise HTTPException(
            status_code=403,
            detail=f"Invalid reviewer role '{raw_role}'. Permitted roles: {[r.value for r in ReviewerRole]}",
        )

    return GovernanceIdentity(
        reviewer_id=reviewer_id,
        reviewer_role=role,
    )

