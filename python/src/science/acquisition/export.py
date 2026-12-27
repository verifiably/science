"""Copy a set's verified files to a new directory outside every managed root.

The set stays as it was: nothing here appends to its journal, and it can be
resumed, sealed or exported again afterwards."""

from __future__ import annotations

from collections import Counter

from science.acquisition.file_rows import file_rows
from science.acquisition.journal import Journal, locked_directory, set_directory, validate_root
from science.local_export import ExportTarget, external_destination, install, require_target_paths
from science.refusal import Refusal, Refused

__all__ = ["export_set"]


def _refuse(message, **data):
    raise Refused(Refusal("invalid-input", message, data))


def _open_retrievable(operations, path):
    if (path / "import.json").exists():
        _refuse("an imported set has no retrieved files to export")
    journal = Journal.open(operations, path.name)
    if journal.receipt:
        _refuse(f"this set is sealed as {journal.receipt['dataset']}; use science export-dataset")
    if journal.partial or journal.binding:
        _refuse("acceptance has started; finish it with acquire seal, then use science export-dataset")
    return journal


def _refuse_incomplete(token, states, unexpanded):
    counts = {state: states[state] for state in ("fetched", "failed", "pending")}
    lacking = [f"{counts['failed']} failed and {counts['pending']} pending"]
    if unexpanded:
        lacking.append(f"{unexpanded} fetched responses still awaiting expansion, which may name more files")
    _refuse(f"the set is incomplete: {counts['fetched']} fetched, {', '.join(lacking)}. "
            f"`science acquire status --set {token} --files` names each file; "
            "--allow-missing exports the fetched ones", **counts, unexpanded=unexpanded)


def export_set(config, token, destination, *, allow_missing: bool) -> dict:
    """Install every fetched file at `destination`; an incomplete set needs `allow_missing`."""
    operations, protected = config.acquisition_roots()
    validate_root(operations, protected)
    destination = external_destination(config, destination)
    path = set_directory(operations, token)
    with locked_directory(path, "set-busy"):
        journal = _open_retrievable(operations, path)
        states = Counter(request.state for request in journal.requests)
        traversal = "traversal" in journal.plan.source
        unexpanded = sum(r.state == "fetched" and not r.expanded for r in journal.requests) if traversal else 0
        complete = states["fetched"] == len(journal.requests) and not unexpanded
        if not states["fetched"]:
            _refuse("the set has no fetched file to export")
        if not complete and not allow_missing:
            _refuse_incomplete(token, states, unexpanded)
        targets = {
            request.seed.name: ExportTarget(path / "objects" / request.digest.removeprefix("sha256:"),
                                            request.digest, "member", request.size)
            for request in journal.requests if request.state == "fetched"
        }
        require_target_paths(targets)
        install(destination, targets)
        rows = file_rows(journal)
    return {"set": token, "destination": str(destination), "complete": complete,
            **({"unexpanded": unexpanded} if traversal else {}),
            "files": [row for row in rows if row["state"] == "fetched"],
            "missing": [row for row in rows if row["state"] != "fetched"]}
