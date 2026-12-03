"""List the selected project's standing decisions."""
from science.commands._project_records import owned_listing
from science.report import Report

__all__ = ["handle"]


def handle(ctx) -> Report:
    return owned_listing(ctx, "decision", "decisions")
