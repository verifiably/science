"""Merge named catalog snapshots while preserving each claim's original source."""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
import json

from science.refusal import Refusal, Refused
from science.sharing import Follow
from science.side_artifacts import ArtifactInvalid, Envelope, decode


@dataclass(frozen=True)
class FollowedCatalog:
    digest: str
    receipts: tuple[Follow, ...]
    envelope: Envelope


def followed_catalogs(registry, store, selected: tuple[str, ...]) -> tuple[FollowedCatalog, ...]:
    found = defaultdict(list)
    for receipt in registry.follows():
        if receipt.kind == "catalog" and receipt.sha256 in selected:
            found[receipt.sha256].append(receipt)

    catalogs = []
    for digest in selected:
        receipts = tuple(found[digest])
        if not receipts:
            raise Refused(Refusal("invalid-input", f"no followed catalog with digest {digest}"))
        try:
            first = receipts[0]
            envelope = decode(store.read(digest, first.size), kind="catalog")
            if any(receipt.predecessor != envelope.predecessor or receipt.size != first.size for receipt in receipts):
                raise ArtifactInvalid("followed receipt disagrees with canonical bytes")
        except (OSError, ValueError) as error:
            raise Refused(Refusal("invalid-input", f"followed catalog {digest}: {error}")) from error
        catalogs.append(FollowedCatalog(digest, receipts, envelope))
    return tuple(catalogs)


def _key(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def distinct_rows(rows) -> list:
    by_key = {_key(row): row for row in rows}
    return [by_key[key] for key in sorted(by_key)]


def _attributed(rows, digest: str) -> list[dict]:
    return [row | {"from": row["from"] if row["from"] is not None else digest} for row in rows]


_STATEMENTS = ("locations", "pin_sources", "execution", "inclusions")
_IMMUTABLE = ("world", "marker", "artifact", "view", "supersedes", "kinds", "propositions", "terms")


def _copied(entry: dict, digest: str) -> dict:
    copied = entry | {key: _attributed(entry[key], digest) for key in _STATEMENTS}
    copied["datasets"] = _merge_datasets(
        dataset | {key: _attributed(dataset[key], digest) for key in ("locations", "redistribution")}
        for dataset in entry["datasets"]
    )
    copied["contributed_by"] = [digest]
    return copied


def _merge_datasets(rows) -> list:
    merged = {}
    for row in rows:
        item = merged.setdefault(row["identity"], {"identity": row["identity"], "locations": [], "redistribution": []})
        for field in ("locations", "redistribution"):
            item[field].extend(row[field])
    return [item | {key: distinct_rows(item[key]) for key in ("locations", "redistribution")} for item in merged.values()]


def _compare(left: dict, right: dict, origin: str, contributor: str) -> None:
    def immutable(entry: dict) -> dict:
        facts = {key: entry[key] for key in _IMMUTABLE}
        facts.update(supersedes=distinct_rows(entry["supersedes"]),
                     datasets=sorted({dataset["identity"] for dataset in entry["datasets"]}))
        return facts

    a, b = immutable(left), immutable(right)
    for field in a:
        if _key(a[field]) != _key(b[field]):
            raise Refused(Refusal(
                "invalid-input",
                f"corpus {left['corpus_id']}: {origin} and {contributor} disagree on {field}: {a[field]!r} vs {b[field]!r}",
            ))


def aggregate(entries: tuple[dict, ...], sources: tuple[FollowedCatalog, ...],
              screening: tuple[dict, ...], summary: dict) -> tuple[dict[str, dict], tuple[dict, ...], tuple[dict, ...]]:
    merged = {entry["corpus_id"]: deepcopy(entry) for entry in entries}
    origins = {entry["corpus_id"]: f"local pin {entry['world']}:{entry['corpus_id']}:{entry['marker']}:{entry['artifact']}"
               for entry in entries}
    screening_rows = list(screening)
    summaries = [summary]
    for source in sources:
        screening_rows.extend(_attributed(source.envelope.screening, source.digest))
        summaries.extend(_attributed(source.envelope.reproducibility or (), source.digest))
        for entry in source.envelope.entries:
            cid = entry["corpus_id"]
            copied = _copied(entry, source.digest)
            if cid not in merged:
                merged[cid] = copied
                origins[cid] = source.digest
                continue
            current = merged[cid]
            _compare(current, copied, origins[cid], source.digest)
            for field in (*_STATEMENTS, "superseded_by", "contributed_by"):
                current[field] = distinct_rows([*current[field], *copied[field]])
            current["datasets"] = _merge_datasets([*current["datasets"], *copied["datasets"]])

    for entry in merged.values():
        for corpus, marker in entry["supersedes"]:
            predecessor = merged.get(corpus)
            if predecessor is not None and predecessor["marker"] == marker:
                predecessor["superseded_by"] = sorted(set(predecessor["superseded_by"]) | {entry["marker"]})
    return merged, tuple(distinct_rows(screening_rows)), tuple(distinct_rows(summaries))
