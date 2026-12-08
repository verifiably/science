"""Assemble host catalogs from established pins and attributed evidence."""
from science.catalog.aggregation import aggregate, distinct_rows, followed_catalogs
from science.catalog.evidence import capture_evidence
from science.catalog.manifest import PinIdentity, read_manifest

__all__ = ["PinIdentity", "aggregate", "capture_evidence", "distinct_rows", "followed_catalogs", "read_manifest"]
