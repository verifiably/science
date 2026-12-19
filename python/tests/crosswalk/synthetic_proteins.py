"""A small synthetic UniProtKB release for the crosswalk tests, in the formats UniProt publishes.

The accessions reuse real ones where a design example names them (P69905, O00633, P31946-1,
V9HWD6, A6NFY7-2, A0A024RBG1-2); the cross-references, the secondary accessions `Q9ZZZ*` and
every deleted accession are invented. Nothing here is a held release.
"""
from __future__ import annotations

import gzip
import hashlib
from collections.abc import Sequence

from synthetic_release import APPROVED

RELEASE = "2026_04"
DATE = "04-Nov-2026"
IDMAPPING_NAME = "HUMAN_9606_idmapping.dat.gz"

# The approved HGNC rows of the gene tests, plus two that cite proteins UniProt does not link back.
APPROVED_WITH_PROTEINS = (
    *APPROVED,
    ("HGNC:400", "YWHAB", "an entry only HGNC links to its protein", "Approved", "", "", "", "", "P31946"),
    ("HGNC:401", "MIXD", "an entry citing proteins the crosswalk cannot link", "Approved", "", "", "", "",
     '"Q9ZZZ1|Q9ZZZ8|P6990|P22314"'),
)

# accession, identifier type, value: one record per line, numbered from 1.
IDMAPPING = (
    ("P69905", "UniProtKB-ID", "HBA_HUMAN"),            # 1
    ("P69905", "NCBI_TaxID", "9606"),
    ("P69905", "GeneID", "3039"),
    ("P69905", "GeneID", "3040"),
    ("P69905", "RefSeq", "NP_000508.1"),                # 5
    ("P69905", "RefSeq", "NP_000549.1"),
    ("P69905", "HGNC", "HGNC:4823"),
    ("P69905", "HGNC", "HGNC:4824"),
    ("O96028", "UniProtKB-ID", "NSD2_HUMAN"),
    ("O96028", "NCBI_TaxID", "9606"),                   # 10
    ("O96028", "HGNC", "HGNC:12766"),
    ("O96028", "Ensembl_PRO", "ENSP00000372347.4"),
    ("O96028-2", "Ensembl_PRO", "ENSP00000372347.4"),   # an isoform beside its own parent
    ("P31946", "UniProtKB-ID", "1433B_HUMAN"),
    ("P31946", "NCBI_TaxID", "9606"),                   # 15
    ("P31946-1", "Ensembl_PRO", "ENSP00000361930.3"),   # an Ensembl protein that names only an isoform
    ("P31946-1", "RefSeq", "NP_003395.1"),
    ("V9HWD6", "UniProtKB-ID", "V9HWD6_HUMAN"),
    ("V9HWD6", "NCBI_TaxID", "9606"),
    ("V9HWD6", "RefSeq", "NP_003395.1"),                # 20
    ("V9HWD6", "RefSeq", "XP_011527000.1"),             # valid, but a class this tier leaves out
    ("V9HWD6", "HGNC", "HGNC:303"),                     # a link only UniProt states
    ("A6NFY7", "UniProtKB-ID", "SDHF1_HUMAN"),
    ("A6NFY7", "NCBI_TaxID", "9606"),
    ("A6NFY7", "Ensembl_PRO", "ENSP00000368165.2"),     # 25
    ("A6NFY7-2", "Ensembl_PRO", "ENSP00000400000.1"),
    ("A0A024RBG1", "UniProtKB-ID", "NUD4B_HUMAN"),
    ("A0A024RBG1", "NCBI_TaxID", "9606"),
    ("A0A024RBG1", "HGNC", "HGNC:99999"),               # no such entry in the gene crosswalk
    ("A0A024RBG1", "HGNC", "12766"),                    # 30: not an HGNC identifier as UniProt spells one
    ("A0A024RBG1", "Ensembl_PRO", "ensp-not-an-id"),
    ("A0A024RBG1-2", "RefSeq", "NP_001342309.1"),
    ("P22314", "UniProtKB-ID", "UBA1_HUMAN"),
    ("P22314", "NCBI_TaxID", "9606"),
    ("P22314", "HGNC", "HGNC:12469"),                   # 35
    ("P22314", "Ensembl_PRO", "ENSP00000000001.1"),     # one Ensembl protein on two entries
    ("P17861", "UniProtKB-ID", "XBP1_HUMAN"),
    ("P17861", "NCBI_TaxID", "9606"),
    ("P17861", "HGNC", "HGNC:12801"),
    ("P17861", "Ensembl_PRO", "ENSP00000000001.1"),     # 40
    ("P17861", "RefSeq", "NP_005071.2"),
    ("P17861", "RefSeq", "NP_005071.2"),                # the same fact, stated twice
    ("P60484", "UniProtKB-ID", "PTEN_HUMAN"),
    ("P60484", "NCBI_TaxID", "9606"),
    ("P60484", "HGNC", "HGNC:121"),                     # 45: a withdrawn entry
    ("P69905", "Ensembl_PRO", "ENSP00000251595.6"),     # an accession's records need not be contiguous
)

# secondary, primary: one pair per record of the secondary accession list, numbered from 1.
SECONDARY = (
    ("O00633", "P60483"),   # 1: a primary outside the human index
    ("O00633", "P60484"),
    ("Q9ZZZ1", "P69905"),   # one primary across the whole group
    ("Q9ZZZ2", "P17861"),
    ("Q9ZZZ2", "P22314"),   # 5: two primaries, both human
    ("Q9ZZZ3", "Q8N0N0"),   # no human primary: counted and left out
)
DELETED_SWISSPROT = ("A0AV18", "Q9ZZZ9")
DELETED_TREMBL = ("A0A008APQ8", "A0A008APQ9", "Q9ZZZ7", "Q9ZZZ7")

_BANNER = "-" * 76 + "\n        UniProt Protein Knowledgebase\n" + "-" * 76 + "\n\n"
_FOOTER = ("-" * 71 + "\nCopyrighted by the UniProt Consortium, see https://www.uniprot.org/terms\n"
           "Distributed under the Creative Commons Attribution (CC BY 4.0) License\n" + "-" * 71 + "\n\n")


def idmapping_bytes(rows: Sequence[Sequence[str]] = IDMAPPING) -> bytes:
    """The long-form idmapping file, compressed without a timestamp so that equal rows give equal bytes."""
    return gzip.compress("".join("\t".join(row) + "\n" for row in rows).encode("utf-8"), mtime=0)


def secondary_bytes(pairs: Sequence[Sequence[str]] = SECONDARY, *, date: str = DATE, name: str = "SEC_AC.TXT") -> bytes:
    body = "".join(f"{secondary:<30}{primary}\n" for secondary, primary in pairs)
    return (f"\n{_BANNER}Description: Secondary accession numbers: index\nName:        {name}\n"
            f"Release:     {date}\n\n{'-' * 76}\n\nThis file lists all secondary accession numbers.\n\n"
            f"Secondary AC                  Primary AC\n____________                  __________\n{body}").encode()


def deleted_bytes(name: str, accessions: Sequence[str], *, release: str = RELEASE, date: str = DATE,
                  footer: bool = True, compressed: bool = False) -> bytes:
    """One deletion list. The Swiss-Prot list ends with UniProt's notice; the TrEMBL list has none."""
    text = (f"{_BANNER}Description: Accession numbers deleted\nName:        {name}\n"
            f"Release:     {release} of {date}\n\n{'-' * 76}\n\nThis file lists deleted accession numbers.\n\n\n"
            f"Accession number\n________________\n" + "".join(f"{accession}\n" for accession in accessions)
            + (f"\n{_FOOTER}" if footer else ""))
    return gzip.compress(text.encode(), mtime=0) if compressed else text.encode()


def reldate_bytes(release: str = RELEASE, date: str = DATE) -> bytes:
    return (f"UniProt Knowledgebase Release {release} consists of:\nUniProtKB/Swiss-Prot Release {release} of {date}\n"
            f"UniProtKB/TrEMBL Release {release} of {date}\n").encode()


def metalink_bytes(idmapping: bytes, *, release: str = RELEASE, name: str = IDMAPPING_NAME) -> bytes:
    """A metalink that lists the idmapping file as it is, beside one other file."""
    md5 = hashlib.md5(idmapping, usedforsecurity=False).hexdigest()
    return (f'<metalink xmlns="http://www.metalinker.org/" version="3.0">\n  <version>{release}</version>\n  <files>\n'
            f'    <file name="YEAST_559292_idmapping.dat.gz">\n      <size>7</size>\n      <verification>\n'
            f'        <hash type="md5">{"0" * 32}</hash>\n      </verification>\n    </file>\n'
            f'    <file name="{name}">\n      <size>{len(idmapping)}</size>\n      <verification>\n'
            f'        <hash type="md5">{md5}</hash>\n      </verification>\n    </file>\n  </files>\n</metalink>\n'
            ).encode()
