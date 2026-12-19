"""Build the protein crosswalk P from a held UniProt package and a pinned gene crosswalk."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

import refs

from science_crosswalk.canonical import digest_of, encode_line
from science_crosswalk.errors import CrosswalkError
from science_crosswalk.genes.build import GENE_FILES, RULES_VERSION
from science_crosswalk.genes.build import MANIFEST_NAME as GENE_MANIFEST_NAME
from science_crosswalk.genes.index import load_genes
from science_crosswalk.genes.keys import TAXON, parses, scheme_records
from science_crosswalk.proteins.keys import PROTEIN_SCHEMES, ensembl_protein, refseq_protein, source_gene
from science_crosswalk.provenance import builder_record
from science_crosswalk.staged import refuse_unlisted
from science_crosswalk.uniprot.accession_lists import secondary_pairs
from science_crosswalk.uniprot.idmapping import idmapping_records
from science_crosswalk.uniprot.package import read_uniprot

__all__ = [
    "EXCLUSIONS_NAME",
    "LINKS_NAME",
    "MANIFEST_NAME",
    "PROTEINS_SCHEMA",
    "PROTEIN_FILES",
    "ROWS_NAME",
    "build_proteins",
]

PROTEINS_SCHEMA = "science-crosswalk/proteins/1"
MANIFEST_NAME = "proteins/manifest.json"
ROWS_NAME = "proteins/rows.jsonl"
LINKS_NAME = "proteins/links.jsonl"
EXCLUSIONS_NAME = "proteins/exclusions.jsonl"
# The four resources of P, as a job declares its targets.
PROTEIN_FILES = (MANIFEST_NAME, ROWS_NAME, LINKS_NAME, EXCLUSIONS_NAME)

# The identifier types of the idmapping file that P reads. Every other type is counted and left out.
ENTRY_NAME, TAXON_TYPE = "UniProtKB-ID", "NCBI_TaxID"
CROSS_REFERENCES = {"Ensembl_PRO": ("ensembl", ensembl_protein), "RefSeq": ("refseq", refseq_protein)}
GENE_TYPE = "HGNC"


class _Tally:
    """Counts of one source field. Every parsed value is indexed, a repeat of an indexed value, valid
    but of a class this tier leaves out, or excluded."""

    def __init__(self) -> None:
        self.parsed = self.indexed = self.duplicate = self.out_of_tier = self.excluded = 0

    def record(self) -> dict[str, int]:
        return {"parsed": self.parsed, "indexed": self.indexed, "duplicate": self.duplicate,
                "out_of_tier": self.out_of_tier, "excluded": self.excluded}

    @property
    def balanced(self) -> bool:
        return self.parsed == self.indexed + self.duplicate + self.out_of_tier + self.excluded


class _Entity:
    """Everything the idmapping file says under one accession in column one."""

    __slots__ = ("first", "names", "taxa", "values")

    def __init__(self, first: int) -> None:
        self.first = first
        self.names: list[tuple[int, str]] = []
        self.taxa: list[tuple[int, str]] = []
        self.values: dict[str, dict[str, list[int]]] = {}


def _stop(code: str, detail: str, role: str, key: str, *records: int) -> CrosswalkError:
    return CrosswalkError(code, detail, table=role, key=key,
                          positions=[{"role": role, "record": record} for record in records])


def _read_entities(path: Path) -> tuple[dict[str, _Entity], int, Counter[str]]:
    """Group the idmapping records by the accession in column one. Returns the groups, the number of
    records and the count of each identifier type P does not read."""
    entities: dict[str, _Entity] = {}
    unindexed: Counter[str] = Counter()
    records = 0
    for records, accession, kind, value in idmapping_records(path):
        entity = entities.get(accession)
        if entity is None:
            entity = entities[accession] = _Entity(records)
        if kind == ENTRY_NAME:
            entity.names.append((records, value))
        elif kind == TAXON_TYPE:
            entity.taxa.append((records, value))
        elif kind in CROSS_REFERENCES or kind == GENE_TYPE:
            entity.values.setdefault(kind, {}).setdefault(value, []).append(records)
        else:
            unindexed[kind] += 1
    return entities, records, unindexed


def _identify(accession: str, entity: _Entity, entities: dict[str, _Entity], registry: refs.Registry) -> dict[str, Any]:
    """The row an accession's records establish: a primary entry of the human index, or an isoform the
    file lists explicitly under a primary that is there. Anything else stops the build."""
    role = "idmapping"
    base, dash, _ = accession.partition("-")
    if not dash:
        if not parses(registry, "uniprot", accession):
            raise _stop("malformed-id", f"{accession!r} is not a UniProt accession", role, accession, entity.first)
        if len(entity.names) != 1:
            raise _stop("entry-name", f"an entry has one {ENTRY_NAME} record, not {len(entity.names)}", role,
                        accession, entity.first)
        if [value for _, value in entity.taxa] != [str(TAXON)]:
            raise _stop("taxon", f"every entry of the human index states taxon {TAXON} once", role, accession,
                        *(record for record, _ in entity.taxa or [(entity.first, "")]))
        identity, kind, name, parent, record = f"uniprot:{accession}", "primary", entity.names[0][1], None, \
            entity.names[0][0]
    else:
        if not parses(registry, "uniprot.isoform", accession):
            raise _stop("malformed-id", f"{accession!r} is not a UniProt isoform accession", role, accession,
                        entity.first)
        if base not in entities:
            raise _stop("missing-parent", f"the isoform's entry {base} is not in the human index", role, accession,
                        entity.first)
        if entity.names or entity.taxa:
            raise _stop("conflicting-state", "an isoform carries no entry name and no taxon of its own", role,
                        accession, entity.first)
        identity, kind, name, parent, record = f"uniprot.isoform:{accession}", "isoform", None, f"uniprot:{base}", \
            entity.first
    return {"taxon": TAXON, "id": identity, "kind": kind, "name": name, "parent": parent, "ensembl": [], "refseq": [],
            "targets": [], "source": {"role": role, "record": record}}


def _cross_references(row: dict[str, Any], entity: _Entity, registry: refs.Registry, tallies: dict[str, _Tally],
                      exclusions: list[dict[str, Any]]) -> None:
    """Index the entity's Ensembl protein and RefSeq protein values against exactly this entity."""
    for kind, (prefix, split) in CROSS_REFERENCES.items():
        tally = tallies[kind]
        for value, records in sorted(entity.values.get(kind, {}).items()):
            tally.parsed += len(records)
            if not parses(registry, prefix, value):
                tally.excluded += len(records)
                exclusions.extend({"role": "idmapping", "record": record, "owner": row["id"], "field": kind,
                                   "position": 0, "raw": value, "reason": "cross-reference-outside-grammar"}
                                  for record in records)
            elif split(value) is None:
                tally.out_of_tier += len(records)
            else:
                tally.indexed += 1
                tally.duplicate += len(records) - 1
                row[prefix].append({"key": f"{prefix}:{value}", "records": records})


def _secondaries(pairs: list[tuple[str, str]], primaries: set[str], entities: dict[str, _Entity],
                 registry: refs.Registry) -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
    """Group every pair by its secondary accession before any human filter, then keep the groups with
    a target in the human index, each with every distinct primary it names."""
    role = "secondary"
    groups: dict[str, dict[str, list[int]]] = {}
    for record, (secondary, primary) in enumerate(pairs, start=1):
        groups.setdefault(secondary, {}).setdefault(primary, []).append(record)
    rows: dict[str, dict[str, Any]] = {}
    counts = {"pairs": len(pairs), "groups": len(groups), "retained_groups": 0, "retained_pairs": 0,
              "omitted_groups": 0, "omitted_pairs": 0, "repeated_pairs": 0, "groups_with_outside_target": 0}
    outside: set[str] = set()
    for secondary, targets in groups.items():
        size = sum(len(records) for records in targets.values())
        if not primaries.intersection(targets):
            counts["omitted_groups"] += 1
            counts["omitted_pairs"] += size
            continue
        first = min(records[0] for records in targets.values())
        if not parses(registry, "uniprot", secondary):
            raise _stop("malformed-id", f"{secondary!r} is not a UniProt accession", role, secondary, first)
        if secondary in entities or secondary in targets:
            raise _stop("conflicting-state", "a secondary accession is neither an entry of the human index nor "
                        "its own primary", role, secondary, first)
        listed = []
        for primary, records in sorted(targets.items()):
            if not parses(registry, "uniprot", primary):
                raise _stop("malformed-id", f"the primary {primary!r} is not a UniProt accession", role, secondary,
                            *records)
            scope = "human-index" if primary in primaries else "outside-human-index"
            if scope == "outside-human-index":
                outside.add(primary)
            listed.append({"id": f"uniprot:{primary}", "scope": scope, "records": records})
            counts["repeated_pairs"] += len(records) - 1
        counts["retained_groups"] += 1
        counts["retained_pairs"] += size
        counts["groups_with_outside_target"] += any(target["scope"] != "human-index" for target in listed)
        rows[f"uniprot:{secondary}"] = {
            "taxon": TAXON, "id": f"uniprot:{secondary}", "kind": "secondary", "name": None, "parent": None,
            "ensembl": [], "refseq": [], "targets": listed, "source": {"role": role, "record": first}}
    for identity, row in rows.items():
        for target in row["targets"]:
            if target["id"] in rows:
                raise _stop("conflicting-state", f"the primary {target['id']} is itself a kept secondary accession",
                            role, identity.removeprefix("uniprot:"), *target["records"])
    counts["outside_targets"] = len(outside)
    return rows, counts


def build_proteins(
    inputs: Path,
    out: Path,
    *,
    uniprot_dataset: str,
    uniprot_release: str,
    gene_crosswalk: str,
    registry: refs.Registry | None = None,
) -> dict[str, Any]:
    """Build P from the U package and the gene crosswalk G staged under `inputs`, and write it under
    `out/proteins/`.

    The three pins are explicit: `uniprot_dataset` is U's dataset address, `uniprot_release` the
    UniProtKB release of every file in it, and `gene_crosswalk` the address of the G whose entries
    the protein-gene links end at. `inputs` holds U, the three files of G and nothing else.

    The human idmapping file is the positive population: each accession in its first column becomes a
    primary row, or an isoform row under a primary that is there. Secondary accessions are kept when
    the global list gives them a primary in that population, with every primary the list names. A
    link joins a protein and an HGNC entry of G that either authority states. Every check runs before
    the first byte is written. Returns the manifest.
    """
    registry = registry or refs.Registry.default()
    source = read_uniprot(inputs)
    if source.address != uniprot_dataset:
        raise CrosswalkError("input-identity", f"the staged package is {source.address}, not the pinned "
                             f"{uniprot_dataset}", table="source")
    refuse_unlisted(inputs, [*source.resources, *GENE_FILES])
    if source.release != uniprot_release:
        raise CrosswalkError("release-mismatch", f"the staged package is release {source.release}, not "
                             f"{uniprot_release}", table="source")
    genes = load_genes(inputs, expected=gene_crosswalk, registry=registry)
    gene_manifest_bytes = (inputs / GENE_MANIFEST_NAME).read_bytes()

    entities, records, unindexed = _read_entities(source.idmapping)
    tallies = {kind: _Tally() for kind in (*CROSS_REFERENCES, GENE_TYPE, "uniprot_ids")}
    exclusions: list[dict[str, Any]] = []
    rows: dict[str, dict[str, Any]] = {}
    # (protein, gene) -> what each authority states: idmapping record numbers, HGNC cell positions.
    links: dict[tuple[str, str], dict[str, list[Any]]] = {}
    for accession, entity in entities.items():
        row = _identify(accession, entity, entities, registry)
        _cross_references(row, entity, registry, tallies, exclusions)
        rows[row["id"]] = row
        tally = tallies[GENE_TYPE]
        for value, stated in sorted(entity.values.get(GENE_TYPE, {}).items()):
            tally.parsed += len(stated)
            gene = source_gene(value, registry)
            if gene is None or gene not in genes.rows:
                tally.excluded += len(stated)
                reason = "gene-endpoint-outside-grammar" if gene is None else "gene-endpoint-unknown"
                exclusions.extend({"role": "idmapping", "record": record, "owner": row["id"], "field": GENE_TYPE,
                                   "position": 0, "raw": value, "reason": reason} for record in stated)
            else:
                tally.indexed += 1
                tally.duplicate += len(stated) - 1
                links[(row["id"], gene)] = {"uniprot": stated, "hgnc": []}
    primaries = {accession for accession in entities if "-" not in accession}

    pairs = secondary_pairs(source.secondary.read_bytes(), release_date=source.release_date)
    secondary_rows, secondary_counts = _secondaries(pairs, primaries, entities, registry)
    rows.update(secondary_rows)

    tally = tallies["uniprot_ids"]
    for gene, gene_row in genes.rows.items():
        if gene_row["uniprot_raw"] is None:
            continue
        seen: set[str] = set()
        for position, item in enumerate(gene_row["uniprot_raw"].split("|")):
            tally.parsed += 1
            protein = f"uniprot:{item}"
            if not parses(registry, "uniprot", item):
                reason = "protein-endpoint-outside-grammar"
            elif item in primaries:
                reason = None
            else:
                reason = "protein-endpoint-secondary" if protein in rows else "protein-endpoint-unknown"
            if reason is not None:
                tally.excluded += 1
                exclusions.append({"role": "complete", "record": gene_row["source"]["record"], "owner": gene,
                                   "field": "uniprot_ids", "position": position, "raw": item, "reason": reason})
                continue
            tally.indexed += item not in seen
            tally.duplicate += item in seen
            seen.add(item)
            links.setdefault((protein, gene), {"uniprot": [], "hgnc": []})["hgnc"].append(
                {"record": gene_row["source"]["record"], "position": position})

    kinds = Counter(row["kind"] for row in rows.values())
    accounted = 2 * kinds["primary"] + sum(tallies[kind].parsed for kind in (*CROSS_REFERENCES, GENE_TYPE)) + sum(
        unindexed.values())
    if records != accounted or not all(tally.balanced for tally in tallies.values()) or secondary_counts["pairs"] != (
            secondary_counts["retained_pairs"] + secondary_counts["omitted_pairs"]):
        raise CrosswalkError("unexplained-loss", "the source records are not all accounted for", table="counts")

    link_rows = [
        {"protein": protein, "gene": gene, "status": genes.rows[gene]["status"], "symbol": genes.rows[gene]["symbol"],
         "gene_source": dict(genes.rows[gene]["source"]), "uniprot": stated["uniprot"], "hgnc": stated["hgnc"]}
        for (protein, gene), stated in sorted(links.items())
    ]
    exclusions.sort(key=lambda e: (e["role"], e["record"], e["field"], e["position"]))
    data = {
        EXCLUSIONS_NAME: b"".join(encode_line(exclusion) for exclusion in exclusions),
        LINKS_NAME: b"".join(encode_line(link) for link in link_rows),
        ROWS_NAME: b"".join(encode_line(rows[identity]) for identity in sorted(rows)),
    }
    gene_release = genes.releases["hgnc"]
    manifest = {
        "schema": PROTEINS_SCHEMA,
        "rules": RULES_VERSION,
        "taxon": TAXON,
        "inputs": {"uniprot_dataset": uniprot_dataset, "gene_crosswalk": gene_crosswalk},
        "source": {"manifest_sha256": source.manifest_sha256, "files": list(source.files)},
        "genes": {"address": genes.address, "manifest_sha256": digest_of(gene_manifest_bytes),
                  "releases": dict(genes.releases), "registry_fingerprint": genes.registry_fingerprints[0]},
        "releases": {"uniprot": uniprot_release, "uniprot_date": source.release_date},
        "coverage": {"population": "human-idmapping", "isoforms": "listed-in-idmapping",
                     "secondaries": "groups-with-a-human-primary"},
        "registry": {"version": registry.version, "fingerprint": registry.fingerprint,
                     "schemes": scheme_records(registry, PROTEIN_SCHEMES)},
        "vocabularies": {"hgnc": {"issuer": "external", "release": gene_release},
                         "uniprot": {"issuer": "external", "release": uniprot_release},
                         "uniprot.isoform": {"issuer": "external", "release": uniprot_release}},
        "builder": builder_record(),
        "counts": {
            "idmapping": {
                "records": records, "identity": 2 * kinds["primary"],
                **{kind: tallies[kind].record() for kind in (*CROSS_REFERENCES, GENE_TYPE)},
                "unindexed": dict(sorted(unindexed.items())),
            },
            "secondary": secondary_counts,
            "hgnc": {"uniprot_ids": tallies["uniprot_ids"].record()},
            "rows": len(rows),
            "by_kind": {kind: kinds[kind] for kind in ("isoform", "primary", "secondary")},
            "links": len(link_rows),
            "exclusions": len(exclusions),
        },
        "files": [{"name": name, "bytes": len(content), "sha256": digest_of(content), "records": content.count(b"\n")}
                  for name, content in data.items()],
    }
    refs.parse_vocabularies(manifest["vocabularies"], registry)
    data[MANIFEST_NAME] = encode_line(manifest)
    (out / "proteins").mkdir(parents=True, exist_ok=True)
    for name, content in data.items():
        (out / name).write_bytes(content)
    return manifest
