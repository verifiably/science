"""Actor command admission in addition to the kernel's scoped act check."""
from science.refusal import Refusal, Refused

ORDINARY = frozenset({
    "assess", "belief", "claim", "decide", "decisions", "exposure-log", "heads", "hypothesis", "log", "next", "note", "notes",
    "project", "project-claim", "projects", "project-select", "project-show", "question", "recheck", "record",
    "reservation-head", "revise", "run-output", "source", "source-assertion", "source-coreference",
    "source-correct", "status", "task", "tasks", "topic", "views", "include",
})
CONFINED = frozenset({"dataset", "derive", "exposure-event", "fetch", "reservation-assignment", "run", "spec"})
REFUSED = frozenset({
    "acquire-seal", "acquire-import", "adopt", "dataset-declare", "provider-bind", "provider-inspect", "publish", "publish-preview",
    "reservation-statement", "show", "verify",
})


def admit(command, inputs):
    if command not in ORDINARY and command not in CONFINED:
        raise Refused(Refusal("permit-exceeded", "This command is unavailable through a run handle"))
    if command == "dataset" and inputs.get("tree"):
        raise Refused(Refusal("permit-exceeded", "Tree writes require an attended session"))
    if command == "heads" and inputs.get("resolve"):
        raise Refused(Refusal("permit-exceeded", "Resolving pending transactions requires the supervisor"))
    if command == "fetch" and str(inputs.get("source", "")).lower().startswith(("https:", "http:")):
        raise Refused(Refusal("permit-exceeded", "A run handle can fetch only from its scratch directory"))
    if "workflow_environment" in inputs:
        raise Refused(Refusal("permit-exceeded", "Selecting a workflow environment requires an attended session"))
