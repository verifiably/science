"""The mapping job a workflow rule calls: check the staged inputs, map one held table, write `mapping.jsonl`."""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import refs

from science_crosswalk.canonical import dataset_address, digest_of
from science_crosswalk.errors import CrosswalkError
from science_crosswalk.genes.build import EXCLUSIONS_NAME, MANIFEST_NAME, ROWS_NAME
from science_crosswalk.genes.index import load_genes
from science_crosswalk.mapping import Column, Table, map_rows, write_mapping
from science_crosswalk.policy import MATCH_PARAMETERS, Policy

__all__ = ["MAPPING_NAME", "map_table"]

MAPPING_NAME = "mapping.jsonl"
_REQUIRED = ("input_dataset", "input_resource", "gene_crosswalk", "key_column", "key_scheme")
_OPTIONAL = ("key_version_rule", "key_split", "row_column", "symbol_column", "symbol_split", *MATCH_PARAMETERS)
# How a column's values are split: not at all, on the literal `///`, or on it with the spaces around it trimmed.
_SPLITS = {"none": (False, False), "delimiter": (True, False), "delimiter-trimmed": (True, True)}


def _configuration(detail: str) -> CrosswalkError:
    return CrosswalkError("parameters", detail, table="mapping")


def _column(parameters: Mapping[str, str], role: str, scheme: str, rule: str) -> Column:
    split = parameters.get(f"{role}_split", "none")
    if split not in _SPLITS:
        raise _configuration(f"{role}_split is one of {sorted(_SPLITS)}, not {split!r}")
    compound, trim = _SPLITS[split]
    return Column(parameters[f"{role}_column"], scheme, rule, compound, trim)


def _records(data: bytes, resource: str) -> tuple[list[str], list[list[str]]]:
    """Read a plain tab-separated table: UTF-8, a header line, LF line ends, no quoting."""
    def refuse(detail: str, number: int) -> CrosswalkError:
        return CrosswalkError("malformed-table", detail, table=resource, positions=(number,))

    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise CrosswalkError("not-utf8", f"the table is not UTF-8: {error}", table=resource) from error
    if not text.endswith("\n"):
        raise refuse("the table does not end with a line feed", 0)
    if "\r" in text:
        raise refuse("the table has a carriage return; hold it with LF line ends", 0)
    header, *records = (line.split("\t") for line in text[:-1].split("\n"))
    if len(set(header)) != len(header) or "" in header:
        raise refuse("the header has an empty or repeated column name", 0)
    for number, record in enumerate(records, start=1):
        if len(record) != len(header):
            raise refuse(f"the record has {len(record)} fields and the header {len(header)}", number)
    return header, records


def map_table(inputs: Path, out: Path, parameters: Mapping[str, str], *,
              registry: refs.Registry | None = None) -> dict[str, Any]:
    """Map one staged table against the staged gene crosswalk and write `mapping.jsonl` under `out`.

    `inputs` holds the job's staged resources: the three files of G and every resource of the
    input dataset. `parameters` are the job's string bindings. Required: `input_dataset` and
    `gene_crosswalk` (the two pinned addresses), `input_resource` (the table's staged name),
    `key_column` and `key_scheme`. Optional: `key_version_rule`, `key_split`, `row_column` (a column
    of unique row keys; rows are numbered from one without it), `symbol_column` and `symbol_split`
    (a symbol column that must corroborate an ncbigene key), and the policy keys `allow`,
    `versions`, `allow_current_with_shadows` and `allow_single_secondary`.

    Both inventories are checked against their pins before the first lookup, and nothing is
    written unless every occurrence reconciles. Returns the counts, byte length and digest of
    the mapping.
    """
    unknown = sorted(set(parameters) - set(_REQUIRED) - set(_OPTIONAL))
    missing = [name for name in _REQUIRED if name not in parameters]
    if unknown or missing:
        raise _configuration(f"unknown parameters {unknown}; missing parameters {missing}")
    policy = Policy.from_parameters(parameters)
    key = _column(parameters, "key", parameters["key_scheme"], parameters.get("key_version_rule", "literal"))
    if "symbol_column" not in parameters and "symbol_split" in parameters:
        raise _configuration("symbol_split is given without a symbol_column")
    symbol = _column(parameters, "symbol", "hgnc.symbol", "literal") if "symbol_column" in parameters else None
    table = Table(parameters["input_dataset"], parameters["input_resource"], key, symbol)

    index = load_genes(inputs, expected=parameters["gene_crosswalk"], registry=registry)
    crosswalk = {MANIFEST_NAME, ROWS_NAME, EXCLUSIONS_NAME}
    staged = {path.relative_to(inputs).as_posix(): path for path in inputs.rglob("*") if path.is_file()}
    held = {name: path.read_bytes() for name, path in sorted(staged.items()) if name not in crosswalk}
    if not held or dataset_address(digest_of(data) for data in held.values()) != table.dataset:
        raise CrosswalkError("input-identity", f"the staged resources {sorted(held)} are not the inventory of "
                             f"{table.dataset}", table="mapping")
    if table.resource not in held:
        raise CrosswalkError("missing-resource", f"{table.resource!r} is not among the staged resources "
                             f"{sorted(held)}", table="mapping")

    header, records = _records(held[table.resource], table.resource)
    columns = [column.name for column in (key, symbol) if column is not None]
    row_column = parameters.get("row_column")
    for name in (*columns, *([row_column] if row_column is not None else [])):
        if name not in header:
            raise CrosswalkError("missing-column", f"the table has no {name!r} column", table=table.resource)
    rows = ((record[header.index(row_column)] if row_column is not None else number,
             {name: record[header.index(name)] for name in columns})
            for number, record in enumerate(records, start=1))
    return write_mapping(out / MAPPING_NAME, map_rows(index, table, rows, policy),
                         occurrences=len(records) * len(columns))
