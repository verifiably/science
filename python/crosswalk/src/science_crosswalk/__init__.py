"""Offline gene and protein crosswalks for workflows: build, load and resolve over held HGNC and UniProt releases."""
from __future__ import annotations

from science_crosswalk.approved import APPROVED_NAME, project_approved
from science_crosswalk.canonical import dataset_address
from science_crosswalk.deletions import EXPLAINED_NAME, eligible_misses, explain, explain_misses
from science_crosswalk.errors import CrosswalkError, Refusal
from science_crosswalk.hgnc_source import SourceEntry, read_source, write_source_manifest
from science_crosswalk.genes import GENE_FILES, GeneIndex, RULES_VERSION, build_genes, load_genes
from science_crosswalk.mapping import Column, Table, about_facet, map_rows, write_mapping
from science_crosswalk.parameters import string_parameters
from science_crosswalk.policy import Decision, Policy, decide
from science_crosswalk.proteins import PROTEIN_FILES, ProteinIndex, build_proteins, check_gene_endpoints, links, load_proteins
from science_crosswalk.resolve import resolve
from science_crosswalk.table import MAPPING_NAME, map_table
from science_crosswalk.uniprot import (
    DeletionSource,
    UniprotEntry,
    UniprotSource,
    read_deletions,
    read_uniprot,
    write_uniprot_manifest,
)

__all__ = [
    "APPROVED_NAME",
    "Column",
    "CrosswalkError",
    "Decision",
    "DeletionSource",
    "EXPLAINED_NAME",
    "GENE_FILES",
    "GeneIndex",
    "MAPPING_NAME",
    "PROTEIN_FILES",
    "Policy",
    "ProteinIndex",
    "RULES_VERSION",
    "Refusal",
    "SourceEntry",
    "Table",
    "UniprotEntry",
    "UniprotSource",
    "about_facet",
    "build_genes",
    "build_proteins",
    "check_gene_endpoints",
    "dataset_address",
    "decide",
    "eligible_misses",
    "explain",
    "explain_misses",
    "links",
    "load_genes",
    "load_proteins",
    "map_rows",
    "map_table",
    "project_approved",
    "read_deletions",
    "read_source",
    "read_uniprot",
    "resolve",
    "string_parameters",
    "write_mapping",
    "write_source_manifest",
    "write_uniprot_manifest",
]
