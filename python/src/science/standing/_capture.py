"""Bind creation history to evaluation without making ordinary claim readers acquire it."""

from dataclasses import dataclass, replace

from beliefs import creation
from beliefs.corpus import ReadView
from beliefs.errors import BuildContended, ResolutionRefused, WorldReadUnavailable
from beliefs.evaluation import ClaimView
from beliefs.world.view import WorldReadView

from science import closure, holdings, world_belief
from science.refusal import Refused, kernel_refusal
from ._order import Order


class Unavailable(Exception):
    """A standing failure that leaves the ordinary answer or record intact."""


@dataclass(frozen=True)
class Capture:
    view: ReadView | WorldReadView
    arguments: dict
    claim: ClaimView
    order: Order | None
    failure: str | None


def _prepare(ctx, proposition, for_record):
    mount = ctx.mount_holding(proposition)
    if ctx.has_read_mounts():
        epoch = world_belief.session_epoch(ctx.world, ctx.session_ids())
        try:
            pair = creation.capture_world(ctx.world, epoch)
        except ResolutionRefused as error:
            raise Refused(kernel_refusal(error, message=f"{error}; {world_belief.REMEDY}")) from error
        except (BuildContended, WorldReadUnavailable) as error:
            reason = f"{type(error).__name__}: {error}"
            if isinstance(error, WorldReadUnavailable):
                reason += f" (busy={error.busy})"
            if for_record:
                raise Unavailable(reason) from error
            # Ordinary evaluation only. Never combine a second view with old order.
            return *ctx._evaluation_context(proposition), None, reason
        current = world_belief.checked_current(epoch, pair.view)
        _, observations, context = ctx.world_inputs(current)
    else:
        pair = creation.capture_local(mount.view)
        mount = replace(mount, view=pair.view)
        observations = holdings.found_observations(((mount.corpus_id, pair.view),), ctx.world)
        context = ctx._context(mount, observations, proposition)
    arguments = ctx.evaluation_arguments(pair.view, mount, observations, context)
    return pair.view, arguments, pair.order, None


def capture(ctx, proposition: str, *, for_record=False) -> Capture:
    # Holdings takes its own capture hold after creation releases its hold.
    with ctx.capture_guard:
        view, arguments, history, failure = _prepare(ctx, proposition, for_record)
    claim = closure.claim_view(view, proposition, **arguments)
    return Capture(view, arguments, claim, Order(view, history) if history else None, failure)
