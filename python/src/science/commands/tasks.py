"""List the selected project's standing tasks with their statuses."""
from science.commands._project_records import owned_listing, task_label
from science.report import Report

__all__ = ["handle"]


def handle(ctx) -> Report:
    return owned_listing(ctx, "task", "tasks", task_label)
