"""Job bindings as a workflow engine hands them over: strings restored, anything else refused."""
from __future__ import annotations

from collections.abc import Mapping

from science_crosswalk.errors import CrosswalkError

__all__ = ["string_parameters"]


def string_parameters(config: Mapping[object, object]) -> dict[str, str]:
    """Return a job's `KEY=VALUE` bindings as the strings they were bound with.

    Snakemake reads each `--config` value as a scalar: only the exact spellings `True` and `False`
    become booleans and only an empty value becomes `None`, so those three go back to the one
    spelling each came from. A number or a collection is refused: its original spelling (a leading
    zero, a trailing `.0`, the spacing of a list) is lost, and no binding here is either.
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
