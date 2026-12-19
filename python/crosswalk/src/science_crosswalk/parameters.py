"""Job bindings as a workflow engine hands them over: strings restored, anything else refused."""
from __future__ import annotations

from collections.abc import Mapping

from science_crosswalk.errors import CrosswalkError

__all__ = ["string_parameters"]


def string_parameters(config: Mapping[object, object]) -> dict[str, str]:
    """Return a job's `KEY=VALUE` bindings as strings, refusing a value that did not arrive as one.

    Snakemake reads each `--config` value as a scalar. `True`, `False` and an empty value arrive as
    a boolean or `None` and go back to those spellings. A number or a collection is refused: its
    original spelling (a leading zero, a trailing `.0`, the spacing of a list) is lost, and no
    binding here is either.

    A value that arrives as a string is returned as it arrived, which is not always as it was bound:
    Snakemake first strips quotation marks from both ends, then reads the rest as YAML, which strips
    edge spaces, drops everything from a ` #` on, joins lines and consumes a leading `!` tag or `&`
    anchor. Nothing here can see that, and quoting does not prevent it. A dataset address, a date, a
    scheme, a rule or a policy value never has such a spelling; a column or resource name that does
    cannot be bound.
    """
    bindings: dict[str, str] = {}
    for key, value in config.items():
        if not isinstance(key, str):
            raise CrosswalkError("parameters", f"a binding is named by text, not {key!r}", table="parameters")
        if value is None:
            bindings[key] = ""
        elif isinstance(value, bool):
            bindings[key] = "True" if value else "False"
        elif isinstance(value, str):
            bindings[key] = value
        else:
            raise CrosswalkError("parameters", f"the binding arrived as {type(value).__name__} {value!r}; its bound "
                                 "spelling is lost", table="parameters", key=key)
    return bindings
