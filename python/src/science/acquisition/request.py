"""Fold one acquisition request's journal entries into its retry and log evidence."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace

from beliefs.holdings.acquisition_log import Attempt, RequestLine
from beliefs.holdings.acquire import ResourceRequest
from beliefs.holdings.transport import REFUSAL_CATEGORIES, PartialDownload

__all__ = ["PROGRESS_BYTES", "RequestState", "partial_row"]

PROGRESS_BYTES = 1024**2
_RECORDED_STOPS = ("refused", "retry-time")


def partial_row(partial: PartialDownload) -> dict:
    """The journal's form of a saved partial, which leaves out what the server did not tell."""
    return {name: value for name, value in asdict(partial).items() if value is not None}


def _saved(payload: dict) -> PartialDownload | None:
    if "partial" not in payload:
        return None
    value = payload["partial"]
    if not isinstance(value, dict):
        raise ValueError("partial must be an object")
    return PartialDownload(**{"total": None, "date": None, **value})


@dataclass(frozen=True)
class RequestState:
    seed: ResourceRequest
    parent: int | None = None
    state: str = "pending"
    attempts: tuple[Attempt, ...] = ()
    opened: str | None = None
    failures: int = 0
    digest: str | None = None
    size: int | None = None
    expanded: bool = False
    partial: PartialDownload | None = None  # bytes the next attempt can continue from
    mark: int = 0  # the size progress is measured from in this budget
    stop: str | None = None  # why a failed request stopped: "refused", "attempts" or "retry-time"

    def history(self) -> tuple[Attempt, ...]:
        if self.opened is None:
            return self.attempts
        return (*self.attempts, Attempt(self.opened, None, "interrupted", None, (), None))

    def line(self, seq: int) -> RequestLine:
        return RequestLine(seq, self.seed.url.url, self.parent, self.seed.expected, self.history(), self.state,
                           self.digest, self.size, self.seed.name if self.state == "fetched" else None, None)

    def gains(self, partial: PartialDownload | None) -> bool:
        """Whether a failed attempt that saved `partial` made progress."""
        return partial is not None and partial.size - self.mark >= PROGRESS_BYTES

    def transition(self, event: str, payload: dict, limit: int) -> RequestState:
        if event == "budget-renewed" and self.state == "failed" and not payload:
            return replace(self, state="pending", failures=0, stop=None, mark=self.partial.size if self.partial else 0)
        if event == "expanded" and self.state == "fetched" and not self.expanded and not payload:
            return replace(self, expanded=True)
        if self.state != "pending":
            raise ValueError(f"{event} is invalid while {self.state}")
        if event == "attempt-open" and payload.keys() == {"started_at"}:
            start = payload["started_at"]
            if not isinstance(start, str) or not start:
                raise ValueError("attempt-open needs a start time")
            return replace(self, attempts=self.history(), opened=start)
        if event == "abandoned" and not payload:
            return replace(self, state="abandoned", attempts=self.history(), opened=None, partial=None)
        if event != "attempt-close" or self.opened is None:
            raise ValueError(f"unexpected {event} or no matching attempt-open")
        outcome = payload["outcome"]
        if outcome == "interrupted":
            if payload.keys() - {"outcome", "partial"}:
                raise ValueError("an interrupted attempt closes with only its saved partial")
            return replace(self, attempts=self.history(), opened=None, partial=_saved(payload))
        required = {"completed_at", "outcome"} | ({"digest", "size"} if outcome == "fetched" else {"failure"})
        optional = {"headers", "status", "redirect_refusal"} | (set() if outcome == "fetched" else {"partial", "stop"})
        fields = payload.keys()
        if (not required <= fields or fields - required - optional
                or outcome not in {"fetched", "failed", "not-attempted"}):
            raise ValueError("invalid attempt-close fields")
        closed = payload["completed_at"]
        headers = payload.get("headers", {})
        if not isinstance(closed, str) or not closed or not isinstance(headers, dict):
            raise ValueError("invalid attempt close time or headers")
        failure = payload.get("failure")
        redirect = payload.get("redirect_refusal")
        if failure == "redirect-refused":
            if redirect not in REFUSAL_CATEGORIES:
                raise ValueError("missing redirect refusal category")
        elif "redirect_refusal" in payload:
            raise ValueError("unexpected redirect refusal")
        if "stop" in payload and payload["stop"] not in _RECORDED_STOPS:
            raise ValueError("unknown reason for stopping")
        attempt = Attempt(self.opened, closed, outcome, payload.get("status"), tuple(sorted(headers.items())), failure)
        result = replace(self, attempts=(*self.attempts, attempt), opened=None, partial=_saved(payload))
        if outcome == "fetched":
            result = replace(result, state="fetched", digest=payload["digest"], size=payload["size"])
            result.line((self.parent or 0) + 1)  # validate held fields using the kernel log contract
            if self.seed.expected and result.digest != self.seed.expected:
                raise ValueError("fetched digest differs from expected")
            return result
        deterministic = (outcome == "not-attempted" and failure != "unresolvable"
                         or failure == "redirect-refused" and redirect != "unresolvable")
        gained = self.gains(result.partial)
        failures = 1 if gained else self.failures + 1
        stop = payload.get("stop") or ("refused" if deterministic else "attempts" if failures >= limit else None)
        return replace(result, failures=failures, mark=result.partial.size if gained else self.mark,
                       state="failed" if stop else "pending", stop=stop)
