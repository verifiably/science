"""Discover entries in active followed catalogs."""
import json

from science.refusal import Refusal, Refused
from science.report import KeyVals, Report
from science.sharing import SharingReplayRefused, active_followed_artifacts

__all__ = ["handle"]


def handle(ctx, *, world=None, dataset=None, proposition=None, term=None) -> Report:
    try:
        active = active_followed_artifacts(ctx.config.operations_root, "catalog")
    except (OSError, SharingReplayRefused) as error:
        raise Refused(Refusal("read-unavailable", str(error))) from error

    results = []
    for receipt, catalog in active:
        matches = []
        for entry in catalog.entries:
            if ((world is not None and world != entry["world"])
                    or (dataset is not None and not any(row["identity"] == dataset for row in entry["datasets"]))
                    or (proposition is not None and proposition not in entry["propositions"])
                    or (term is not None and term not in entry["terms"])):
                continue
            matches.append(KeyVals("Catalog entry", (
                ("source digest", receipt.sha256), ("source location", receipt.location),
                ("publisher claim", catalog.author), ("world", entry["world"]), ("corpus id", entry["corpus_id"]),
                ("marker", entry["marker"]), ("artifact", entry["artifact"]),
                ("inclusions", json.dumps(entry["inclusions"])),
                ("publication observations", json.dumps(entry["locations"])),
                ("datasets", json.dumps(entry["datasets"])),
                ("propositions", json.dumps(entry["propositions"])), ("terms", json.dumps(entry["terms"])),
            )))
        if matches:
            results.extend(matches)
            results.append(KeyVals("Catalog evidence summary", (
                ("source digest", receipt.sha256), ("reproducibility", json.dumps(catalog.reproducibility)),
            )))
    return tuple(results) or (KeyVals("Catalog results", (("matches", "0"),)),)
