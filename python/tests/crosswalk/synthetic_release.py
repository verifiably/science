"""A small synthetic HGNC release pair for the crosswalk tests.

The rows reuse real identifiers where a design example names them (NSD2, HBA1, HBA2,
XBP1, UBA1) and invented ones elsewhere. Nothing here is a held release.
"""
from __future__ import annotations

from collections.abc import Sequence

COMPLETE_DATE = "2025-09-05"
WITHDRAWN_DATE = "2025-09-02"
COMPLETE_COLUMNS = (
    "hgnc_id", "symbol", "name", "status", "alias_symbol", "prev_symbol",
    "entrez_id", "ensembl_gene_id", "uniprot_ids",
)
WITHDRAWN_COLUMNS = ("HGNC_ID", "STATUS", "WITHDRAWN_SYMBOL", "MERGED_INTO_REPORT(S) (i.e HGNC_ID|SYMBOL|STATUS)")

# hgnc_id, symbol, name, status, alias_symbol, prev_symbol, entrez_id, ensembl_gene_id, uniprot_ids
APPROVED = (
    ("HGNC:12766", "NSD2", "nuclear receptor binding SET domain protein 2", "Approved",
     '"MMSET|TRX5"', "WHSC1", "7468", "ENSG00000109685", "O96028"),
    ("HGNC:4823", "HBA1", "hemoglobin subunit alpha 1", "Approved", "", "", "3039", "ENSG00000206172", "P69905"),
    ("HGNC:4824", "HBA2", "hemoglobin subunit alpha 2", "Approved", "", "", "3040", "ENSG00000188536", "P69905"),
    ("HGNC:12801", "XBP1", "X-box binding protein 1", "Approved", "", "", "7494", "ENSG00000100219", "P17861"),
    ("HGNC:12802", "XBP1P1", "X-box binding protein 1 pseudogene 1", "Approved", "", "XBP1", "", "", ""),
    ("HGNC:12469", "UBA1", "ubiquitin like modifier activating enzyme 1", "Approved",
     "", '"A1S9T|UBE1"', "7317", "ENSG00000130985", "P22314"),
    ("HGNC:200", "TERM", "terminal of a merge chain", "Approved", "", "CONV", "", "", ""),
    ("HGNC:300", "OTHER", "target of a divergent merge", "Approved", "", "", "", "", ""),
    ("HGNC:301", "DIVA", "approved alias holder", "Approved", "DIVG", "", "", "", ""),
    ("HGNC:302", "UNRA", "approved entry beside an unrelated retirement", "Approved", "", "UNREL", "", "", ""),
    ("HGNC:303", "OLDA", "first holder of a previous symbol", "Approved", '"H4/n|OLDY"', "OLDX", "", "ENSG00000000303", ""),
    ("HGNC:304", "OLDB", "second holder of a previous symbol", "Approved", "", "OLDX", "", "ENSG00000000303", ""),
)
# HGNC_ID, STATUS, WITHDRAWN_SYMBOL, successors
RETIRED = (
    ("HGNC:6", "Merged/Split", "A1S9T", "HGNC:12469|UBA1|Approved"),
    ("HGNC:101", "Merged/Split", "CONV", "HGNC:102|CONVB|Merged/Split"),
    ("HGNC:102", "Merged/Split", "CONVB", "HGNC:200|TERM|Approved"),
    ("HGNC:111", "Merged/Split", "DIVG", "HGNC:300|OTHER|Approved"),
    ("HGNC:121", "Entry Withdrawn", "UNREL", ""),
    ("HGNC:131", "Merged/Split", "SPLT", "HGNC:4823|HBA1|Approved, HGNC:4824|HBA2|Approved"),
    ("HGNC:141", "Merged/Split", "CHN", "HGNC:142|CHNB|Entry Withdrawn"),
    ("HGNC:142", "Entry Withdrawn", "CHNB", ""),
    ("HGNC:151", "Entry Withdrawn", "CCD#", ""),
)


def tsv(columns: Sequence[str], rows: Sequence[Sequence[str]]) -> bytes:
    return "".join("\t".join(line) + "\n" for line in (columns, *rows)).encode("utf-8")
