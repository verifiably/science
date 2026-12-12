"""The structured refusal envelope  and protocol identifier bounds."""
from __future__ import annotations

import re
import secrets
from collections.abc import Mapping
from dataclasses import dataclass, field

from beliefs.errors import (ClaimError, CoordinationHistoryMalformed, DecodeError, EstimandError, IdentityError,
                            InclusionTargetRefused, MalformedRecord, MalformedSpec, MeasurementError,
                            ProjectNotResolvable, PublicationArrivalRefused, PublicationReadingRefused,
                            PublicationRefused, ResolutionError, ResolutionRefused, RuleNotHeld, RuleUnbound,
                            SelectionRefused, SharingEvidenceDisagrees, StandingRefused, SubclassRefused,
                            UnfreezableSpec, WithdrawnFromAuthoring, WorldIdMismatch, WorldReadUnavailable,
                            WorldUninitialized)
from beliefs.permit import PermitExceeded
from beliefs.session import KernelRefusalValue

CODES = frozenset({
    "set-busy", "retrieval-busy", "traversal-drift", "expansion-refused", "checker-unavailable",
    "allowance-scope", "allowance-exhausted", "allowance-expired", "allowance-closed", "allowance-unavailable",
    "path-confinement-unavailable", "path-outside-run", "capture-exists",
    "bad-peer", "bad-token", "handle-incomplete", "handle-mode", "confinement-unavailable", "run-sealed",
    "corpus-claimed", "tip-unknown", "read-unavailable", "chain-unknown",
    "unknown-command", "invalid-input", "permit-exceeded", "outcome-unknown", "writer-mismatch",
    "unknown-cursor", "stale-cursor", "input-mismatch", "kernel-refused",
    "no-current-project", "unknown-project", "ambiguous-project",
    "no-epoch", "epoch-stale", "multiple-assessed-propositions",
    "pin-unsourced", "world-mismatch", "adopt-conflict", "corpus-retired", "divergent-publication", "config-stale",
    "chain-absent", "statement-stale", "events-unconsidered",
})
WORLD_READ_ERRORS = (WorldReadUnavailable, WorldUninitialized, WorldIdMismatch)
# Reads the kernel cannot answer when the world, coordination history, duplicate
# carriers or held rule needed by a command cannot be resolved.
READ_REFUSALS = (*WORLD_READ_ERRORS, CoordinationHistoryMalformed, ResolutionRefused, RuleNotHeld)
INVOCATION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
SESSION_ACTOR_RE = re.compile(r"session:[0-9a-f]{32}")

# Scientific input validation is distinct from unavailable capture/rule state
# and authority failures. Unlisted kernel errors retain kernel_refusal's code
# and structured data instead of being mislabeled as invalid scientific input.
AUTHORING_INPUT_ERRORS = (ClaimError, DecodeError, EstimandError, IdentityError,
                         MalformedRecord, MalformedSpec, MeasurementError,
                         ResolutionError, RuleUnbound, StandingRefused,
                         SubclassRefused, UnfreezableSpec, WithdrawnFromAuthoring)


@dataclass(frozen=True)
class Refusal:
    code: str
    message: str
    data: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.code not in CODES:
            raise ValueError(f"unknown refusal code {self.code!r}")


class Refused(Exception):
    """Carries the structured envelope and an optional invocation id."""

    def __init__(self, refusal: Refusal, invocation_id: str | None = None) -> None:
        self.refusal = refusal
        self.invocation_id = invocation_id
        super().__init__(f"{refusal.code}: {refusal.message}")


def envelope(refusal: Refusal) -> dict:
    """The one wire form of a refusal: exactly the  triple."""
    return {"code": refusal.code, "message": refusal.message, "data": dict(refusal.data)}


def mint_token() -> str:
    return secrets.token_hex(16)


def kernel_refusal(error: Exception, *, root: str | None = None, message: str | None = None) -> Refusal:
    """The one normalization path for every kernel refusal shape. `message`
    replaces the error's own text when a caller explains it further; `data` is
    the kernel's either way."""
    code = "kernel-refused"
    override = message
    message = str(error)
    if isinstance(error, PermitExceeded):
        code = "permit-exceeded"
        data = {"requirement": str(error.requirement), "capability": str(error.capability)}
    elif isinstance(error, KernelRefusalValue):
        value = error.value
        data = {"kind": type(value).__name__, "reason": str(value.reason)}
        message = str(value.reason)
        # RunRefused carries the refusing error's message separately from its reason.
        detail = str(getattr(value, "detail", ""))
        if detail:
            data["detail"] = detail
            message = f"{message}: {detail}"
    else:
        data = {"kind": type(error).__name__}
        if isinstance(error, (ProjectNotResolvable, InclusionTargetRefused)) and error.tips:
            data["tips"] = list(error.tips)
        if isinstance(error, CoordinationHistoryMalformed):
            data["holder"] = str(error.holder)
            data["record"] = error.record
        if isinstance(error, (SelectionRefused, PublicationRefused, PublicationArrivalRefused,
                              PublicationReadingRefused)):
            data["reason"] = error.reason
        if isinstance(error, SelectionRefused):
            data["refs"] = list(error.refs)
        if isinstance(error, SharingEvidenceDisagrees):
            data["field"] = error.field
    if override is not None:
        message = override
    if root is not None:
        data["root"] = root
        message = f"{root}: {message}"
    return Refusal(code, message, data)
