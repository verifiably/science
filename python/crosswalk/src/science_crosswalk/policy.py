"""What a workflow may use: an explicit allowlist and two independent, default-off permissions."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from science_crosswalk.errors import CrosswalkError

__all__ = ["Decision", "MATCH_PARAMETERS", "Policy", "decide"]

MATCH_TYPES = ("alias", "exact", "isoform", "previous")
VERSION_OPERATIONS = ("gene-stable", "literal")
SHADOW_PERMISSION = "allow_current_with_shadows"
SECONDARY_PERMISSION = "allow_single_secondary"
# The string parameters a job binds its policy with.
MATCH_PARAMETERS = ("allow", "versions", SHADOW_PERMISSION, SECONDARY_PERMISSION)


def _refuse(detail: str) -> CrosswalkError:
    return CrosswalkError("policy", detail, table="policy")


@dataclass(frozen=True)
class Policy:
    """The acceptance policy a job pins. The default is strict: an unshadowed, active, exact match
    with no version collapse. `allow` and `versions` widen it one match type or version operation
    at a time. Each boolean covers exactly one further case and enables nothing else: a current
    symbol that other approved genes held before, and a secondary UniProt accession with one
    primary. The `secondary` match type has no `allow` entry, so `allow_single_secondary` is the
    only way to it.
    """

    allow: tuple[str, ...] = ("exact",)
    versions: tuple[str, ...] = ("literal",)
    allow_current_with_shadows: bool = False
    allow_single_secondary: bool = False

    def __post_init__(self) -> None:
        for name, values, known in (("allow", self.allow, MATCH_TYPES), ("versions", self.versions,
                                                                         VERSION_OPERATIONS)):
            if not values or len(set(values)) != len(values) or any(value not in known for value in values):
                raise _refuse(f"{name} is a non-empty list of distinct values from {list(known)}, not {values!r}")
        for name in (SHADOW_PERMISSION, SECONDARY_PERMISSION):
            if type(getattr(self, name)) is not bool:
                raise _refuse(f"{name} is true or false")

    @classmethod
    def from_parameters(cls, parameters: Mapping[str, str]) -> Policy:
        """Read the policy from a job's string parameters. A key that is absent keeps its strict default."""
        def listed(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
            return tuple(parameters[name].split(",")) if name in parameters else default

        def flag(name: str) -> bool:
            value = parameters.get(name, "false")
            if value not in ("true", "false"):
                raise _refuse(f"{name} is the string true or false, not {value!r}")
            return value == "true"

        return cls(listed("allow", ("exact",)), listed("versions", ("literal",)), flag(SHADOW_PERMISSION),
                   flag(SECONDARY_PERMISSION))

    def record(self) -> dict[str, Any]:
        """The policy as a mapping record states it."""
        return {"allow": sorted(self.allow), "versions": sorted(self.versions),
                SHADOW_PERMISSION: self.allow_current_with_shadows,
                SECONDARY_PERMISSION: self.allow_single_secondary}


@dataclass(frozen=True)
class Decision:
    """Whether a workflow may use one lookup result. `override` names the permission that changed
    the answer, and only when it did."""

    accepted: bool
    reasons: tuple[str, ...]
    override: dict[str, str] | None


def decide(part: Mapping[str, Any], policy: Policy) -> Decision:
    """Apply the policy to one lookup result. Only a resolved result can be accepted; the lookup
    evidence is never changed."""
    if part["outcome"] != "resolved":
        return Decision(False, tuple(part["reasons"]), None)
    reasons = []
    secondary = part["match"] == "secondary"
    if not secondary and part["match"] not in policy.allow:
        reasons.append(f"{part['match']}-not-allowed")
    if part["operation"] not in policy.versions:
        reasons.append("version-collapse-not-allowed")
    if part["shadowed"]:
        if not reasons and policy.allow_current_with_shadows:
            return Decision(True, (), {"permission": SHADOW_PERMISSION, "strict_reason": "current-symbol-shadowed"})
        reasons.insert(0, "current-symbol-shadowed")
    if secondary:
        if not reasons and policy.allow_single_secondary:
            return Decision(True, (), {"permission": SECONDARY_PERMISSION, "strict_reason": "secondary-accession"})
        reasons.insert(0, "secondary-accession")
    return Decision(not reasons, tuple(reasons), None)
