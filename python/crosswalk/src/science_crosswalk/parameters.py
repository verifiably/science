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
    binding here is either. A UniProtKB release is the one pin this catches: `2026_04` is the integer
    202604 to Python and so to Snakemake.

    A value that arrives as a string is returned as it arrived, which is not always as it was bound:
    Snakemake first strips quotation marks from both ends, then reads the rest as YAML, which drops
    edge spaces and everything from a ` #` on, among other things. Nothing here can see that. A
    dataset address, a date, a scheme, a rule or a policy value never has such a spelling. Bind any
    other one-line text in single quotes with a space outside each, an inner single quote doubled:
    the spaces keep the quotes from being stripped, and YAML then returns the text between them.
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
                                 "spelling is lost. Bind the text in single quotes with a space outside each",
                                 table="parameters", key=key)
    return bindings
