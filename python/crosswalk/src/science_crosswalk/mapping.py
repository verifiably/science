"""The mapping record: one line per source occurrence, with every part, result and disposition inline."""
from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import refs

from science_crosswalk.canonical import digest_of, encode_line
from science_crosswalk.errors import CrosswalkError, Refusal
from science_crosswalk.genes.index import GeneIndex
from science_crosswalk.genes.keys import TAXON
from science_crosswalk.policy import Policy, decide
from science_crosswalk.proteins.index import ProteinIndex
from science_crosswalk.resolve import KEY_RULES, resolve

__all__ = ["Column", "Table", "about_facet", "map_rows", "write_mapping"]

DELIMITER = "///"
_DATASET_RE = re.compile(r"dataset:sha256:[0-9a-f]{64}")
# A symbol's direct hits on approved entries; successors and retired hits corroborate nothing.
_DIRECT = ("exact", "previous", "alias")


def _plan(detail: str) -> CrosswalkError:
    return CrosswalkError("mapping-plan", detail, table="mapping")


@dataclass(frozen=True)
class Column:
    """One declared source column: its name, the scheme its values are keys of, and how they are read.

    The class of a column is declared, never guessed from its values. `compound` splits each value
    on the literal `///`; `trim` additionally strips the spaces around that delimiter.
    """

    name: str
    prefix: str
    version_rule: str = "literal"
    compound: bool = False
    trim: bool = False

    def __post_init__(self) -> None:
        if not self.name:
            raise _plan("a column has a name")
        rules = sorted({tier[self.prefix] for tier in KEY_RULES.values() if self.prefix in tier})
        if not rules:
            raise _plan(f"{self.prefix!r} is not a key scheme of any tier; declare one of "
                        f"{sorted(set().union(*KEY_RULES.values()))}")
        if self.version_rule not in rules:
            raise _plan(f"{self.prefix} keys are looked up under the {' or '.join(rules)} rule, not "
                        f"{self.version_rule!r}")
        if self.trim and not self.compound:
            raise _plan("trimming applies to the spaces around the delimiter of a compound column")


@dataclass(frozen=True)
class Table:
    """What a mapping job declares up front: the held source, its key column, the tier the keys are
    looked up in and, optionally in the gene tier, a symbol column that must corroborate an NCBI
    Gene ID key. A job keyed by symbol alone declares the symbol column as its key. A protein-tier
    table has one key column, read whole."""

    dataset: str
    resource: str
    key: Column
    corroboration: Column | None = None
    tier: str = "gene"

    def __post_init__(self) -> None:
        if self.tier not in KEY_RULES:
            raise _plan(f"the tier is one of {list(KEY_RULES)}, not {self.tier!r}")
        if KEY_RULES[self.tier].get(self.key.prefix) != self.key.version_rule:
            raise _plan(f"{self.key.prefix} under the {self.key.version_rule} rule is not a {self.tier}-tier key; "
                        f"that tier's schemes and rules are {KEY_RULES[self.tier]}")
        if self.tier == "protein" and (self.corroboration is not None or self.key.compound):
            raise _plan("a protein-tier table has one key column, read whole: no corroborating column, no split")
        if not _DATASET_RE.fullmatch(self.dataset):
            raise _plan(f"the source is named by its dataset address, not {self.dataset!r}")
        if not self.resource:
            raise _plan("the source resource has a name")
        if self.corroboration is not None:
            if (self.key.prefix, self.corroboration.prefix) != ("ncbigene", "hgnc.symbol"):
                raise _plan("only an ncbigene key takes a corroborating column, and that column is hgnc.symbol")
            if self.corroboration.name == self.key.name:
                raise _plan("the key and its corroboration are different columns")


@dataclass(frozen=True)
class _Field:
    """One value of one column, read: its parts and what the field as a whole amounts to."""

    parts: list[dict[str, Any]]
    outcome: str | None
    candidates: list[dict[str, Any]] | None
    reasons: list[str]
    several: bool
    incomplete: bool

    @property
    def absent(self) -> bool:
        return not self.parts


def _unique(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _read_field(index: GeneIndex | ProteinIndex, tier: str, column: Column, raw: str) -> _Field:
    """Split and look up one value. The structure of the field is settled here, before any policy."""
    pad = " " if column.trim else ""
    if not raw.strip(pad):
        return _Field([], None, None, [], False, False)
    parts: list[dict[str, Any]] = []
    for position, token in enumerate(raw.split(DELIMITER) if column.compound else [raw]):
        text = token.strip(pad)
        part: dict[str, Any] = {"position": position, "raw": token}
        if not text:
            part["refusal"] = {"code": "empty-part", "detail": "the field has an empty part"}
        else:
            part["key"] = f"{column.prefix}:{text}"
            try:
                part.update(resolve(index, TAXON, tier, column.prefix, text, column.version_rule))
            except Refusal as refusal:
                part["refusal"] = {"code": refusal.code, "detail": refusal.detail}
        parts.append(part)
    refused = _unique(part["refusal"]["code"] for part in parts if "refusal" in part)
    reasons = ((["incomplete-field"] if column.compound else []) + refused) if refused else []
    if len({part["key"] for part in parts if "key" in part}) >= 2:
        return _Field(parts, "ambiguous", _union(parts), ["multi-gene-probe", *reasons], True, bool(refused))
    if refused:
        return _Field(parts, None, None, reasons, False, True)
    return _Field(parts, parts[0]["outcome"], None, [], False, False)


def _union(parts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every identity any part proposes, once each, with the parts and evidence that propose it. The
    entries a current symbol shadows count: the probe names them too."""
    union: dict[str, dict[str, Any]] = {}
    for part in parts:
        if "refusal" in part:
            continue
        proposed = [*part["candidates"], *part["shadowed"]]
        if part["selected"] is not None:
            proposed.append({"reference": part["selected"], "match": part["match"], "status": part["status"],
                             "evidence": part["evidence"]})
        for entry in proposed:
            candidate = union.setdefault(entry["reference"]["id"], {
                "reference": entry["reference"], "status": entry["status"], "sources": []})
            candidate["sources"].append({"position": part["position"], "match": entry["match"],
                                         "evidence": entry["evidence"]})
    return [union[gene] for gene in sorted(union)]


def _approved_hits(field: _Field) -> set[str]:
    """The approved entries a symbol field names directly."""
    hits: set[str] = set()
    for part in field.parts:
        if part["selected"] is not None and part["status"] == "approved":
            hits.add(part["selected"]["id"])
        hits.update(entry["reference"]["id"] for entry in (*part["candidates"], *part["shadowed"])
                    if entry["status"] == "approved" and entry["match"] in _DIRECT)
    return hits


def _corroborate(key: _Field, symbol: _Field) -> tuple[str, list[str]]:
    """Judge a Gene ID key against its symbol field. Returns the finding and the reasons that reject
    the whole probe. Structure comes first: no finding rescues a compound or incomplete field."""
    structure = [reason for reason, found in (("multi-gene-probe", key.several or symbol.several),
                                              ("incomplete-field", key.incomplete or symbol.incomplete)) if found]
    if structure:
        return "not-evaluated", structure
    if key.absent:
        return "not-evaluated", ["missing-gene-id"]
    if key.outcome != "resolved":
        return "not-evaluated", ["unresolved-gene-id"]
    if symbol.absent:
        return "symbol-absent", []
    hits = _approved_hits(symbol)
    if key.parts[0]["selected"]["id"] in hits:
        return "gene-id-corroborated", []
    return ("disagreement", ["gene-id-symbol-disagreement"]) if hits else ("uncorroborated",
                                                                           ["symbol-not-corroborated"])


def _provenance(index: GeneIndex | ProteinIndex) -> dict[str, Any]:
    """The crosswalk a line was read from and its releases. A protein line also carries the gene
    crosswalk P was built against, as P records it."""
    if isinstance(index, ProteinIndex):
        return {"crosswalks": {"protein": index.address}, "releases": {"uniprot": index.releases["uniprot"]},
                "genes": {"crosswalk": index.genes["address"], "releases": dict(index.genes["releases"])}}
    return {"crosswalks": {"gene": index.address}, "releases": dict(index.releases)}


def _line(index: GeneIndex | ProteinIndex, table: Table, row: str | int, column: Column, raw: str, field: _Field,
          policy: Policy, *, missing: str, probe: tuple[str, str, list[str]] | None) -> dict[str, Any]:
    line: dict[str, Any] = {
        "source": {"dataset": table.dataset, "resource": table.resource, "row": row, "column": column.name},
        "original": raw,
        "taxon": TAXON, "tier": table.tier, "prefix": column.prefix, "version_rule": column.version_rule,
        **_provenance(index),
        "rules": index.rules,
        "policy": policy.record(),
        "parts": field.parts,
    }
    if column.compound:
        line["split"] = {"delimiter": DELIMITER, "trim": column.trim}
    if field.outcome is not None:
        line["outcome"] = field.outcome
    if field.candidates is not None:
        line["candidates"] = field.candidates
    reasons, overrides = list(field.reasons), []
    if field.absent:
        reasons.append(missing)
    elif not reasons:
        for part in field.parts:
            decision = decide(part, policy)
            reasons += decision.reasons
            if decision.override is not None:
                overrides.append({"position": part["position"], **decision.override})
    if probe is not None:
        role, finding, rejections = probe
        line["probe"] = {"key": table.key.name, "role": role, "corroboration": finding}
        reasons += rejections
    reasons = _unique(reasons)
    line.update(accepted=not reasons, reasons=reasons, overrides=[] if reasons else overrides)
    return line


def map_rows(index: GeneIndex | ProteinIndex, table: Table, rows: Iterable[tuple[str | int, Mapping[str, str]]],
             policy: Policy) -> Iterator[dict[str, Any]]:
    """Map every occurrence of the declared columns, in source order.

    `index` is the crosswalk of the table's tier: G for `gene`, P for `protein`.

    `rows` gives each source row's key and its raw text by column name. Yields one line per row
    and declared column, the key column first. Only a line with `accepted` true permits use of its
    selected reference, and in a corroborated table only the key column's line is the probe's
    answer: the symbol line keeps its own result and disposition as evidence.
    """
    if isinstance(index, ProteinIndex) != (table.tier == "protein"):
        raise _plan(f"a {table.tier}-tier table is mapped against the {table.tier} crosswalk")
    columns = [table.key] + ([table.corroboration] if table.corroboration else [])
    seen: set[str | int] = set()
    for row, values in rows:
        if type(row) not in (str, int):
            raise CrosswalkError("mapping-input", f"a row key is a string or an integer, not {row!r}", table="mapping")
        if row in seen:
            raise CrosswalkError("duplicate-row", "a source row appears twice", table="mapping", key=str(row))
        seen.add(row)
        fields = []
        for column in columns:
            if column.name not in values:
                raise CrosswalkError("missing-column", f"the row has no {column.name!r} column", table="mapping",
                                     key=str(row))
            raw = values[column.name]
            if not isinstance(raw, str):
                raise CrosswalkError("mapping-input", f"the {column.name!r} value is text, not {raw!r}",
                                     table="mapping", key=str(row))
            fields.append((column, raw, _read_field(index, table.tier, column, raw)))
        if table.corroboration is None:
            (column, raw, field), = fields
            yield _line(index, table, row, column, raw, field, policy, missing="missing-key", probe=None)
            continue
        finding, rejections = _corroborate(fields[0][2], fields[1][2])
        for (column, raw, field), role, missing in zip(fields, ("key", "corroboration"), ("missing-key", "absent"),
                                                       strict=True):
            yield _line(index, table, row, column, raw, field, policy, missing=missing,
                        probe=(role, finding, rejections))


def _reconcile(line: Mapping[str, Any], number: int) -> None:
    """Check that a line accounts for every token of its original and states a consistent disposition."""
    def refuse(detail: str) -> CrosswalkError:
        return CrosswalkError("reconciliation", detail, table="mapping", positions=(number,))

    parts = line.get("parts")
    if not isinstance(parts, list) or [part.get("position") for part in parts] != list(range(len(parts))):
        raise refuse("the parts are not numbered in order from zero")
    split = line.get("split")
    pad = " " if split and split["trim"] else ""
    rebuilt = (DELIMITER if split else "").join(part["raw"] for part in parts)
    original = line.get("original")
    if not isinstance(original, str) or (rebuilt != original if parts else original.strip(pad) != ""):
        raise refuse("the parts do not rebuild the original text")
    if len(parts) > 1 and not split:
        raise refuse("a column that is not compound has one part")
    accepted, reasons = line.get("accepted"), line.get("reasons")
    if type(accepted) is not bool or not isinstance(reasons, list) or accepted == bool(reasons):
        raise refuse("a line is accepted with no reasons or rejected with at least one")
    if accepted and (line.get("outcome") != "resolved" or any(part.get("outcome") != "resolved" for part in parts)):
        raise refuse("only a resolved line can be accepted")


def write_mapping(path: Path, lines: Iterable[Mapping[str, Any]], *, occurrences: int) -> dict[str, Any]:
    """Write the mapping as canonical JSON lines and reconcile it against the source.

    `occurrences` is the number of source occurrences the caller counted independently: every
    declared column of every row. Each one must appear as exactly one accepted or rejected line
    whose parts rebuild its original text. Nothing is written unless everything reconciles.
    Returns the counts, byte length and digest of the file.
    """
    encoded, accepted, parts = [], 0, 0
    for number, line in enumerate(lines):
        _reconcile(line, number)
        accepted += line["accepted"]
        parts += len(line["parts"])
        encoded.append(encode_line(line))
    if len(encoded) != occurrences:
        raise CrosswalkError("reconciliation", f"the source has {occurrences} occurrences and the mapping "
                             f"{len(encoded)} lines", table="mapping")
    data = b"".join(encoded)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return {"occurrences": occurrences, "accepted": accepted, "rejected": occurrences - accepted, "parts": parts,
            "bytes": len(data), "sha256": digest_of(data)}


def about_facet(index: GeneIndex | ProteinIndex, lines: Iterable[Mapping[str, Any]]) -> list[dict[str, str]]:
    """The released references a mapping's accepted answers name, for a `refs/about` facet.

    Takes the selected reference of every accepted line, leaving out a corroborating symbol line,
    whose probe is answered by its key. Each entry is checked against the pinned registry and must
    carry the crosswalk's own release. Sorted by id then release, each once. An empty facet is
    refused: a mapping that accepted nothing exports no references.
    """
    entries: set[tuple[str, str]] = set()
    for line in lines:
        if not line["accepted"] or line.get("probe", {}).get("role") == "corroboration":
            continue
        for part in line["parts"]:
            identity, release = part["selected"]["id"], part["selected"]["release"]
            try:
                refs.check_reference(identity, release, index.registry, index.vocabularies)
            except refs.RefsError as error:
                raise CrosswalkError("reference-release", f"{identity} at {release}: {error.detail}",
                                     table="mapping", key=identity) from error
            entries.add((identity, release))
    if not entries:
        raise CrosswalkError("empty-facet", "the mapping accepted no reference", table="mapping")
    return [{"id": identity, "release": release} for identity, release in sorted(entries)]
