"""Seal fields determined by the acquisition evidence and its declaration."""

from beliefs.dataset import DatasetDeclaration, ResourceDeclaration, dataset_address
from beliefs.holdings.acquisition_log import log_summary

__all__ = ["seal_identity"]


def seal_identity(log, title, locator, *, tree_name="data"):
    summary = log_summary(log)
    declaration = DatasetDeclaration((ResourceDeclaration(tree_name, summary.tree),))
    identity = dict(log=summary.log, tree=summary.tree, dataset=dataset_address(declaration),
                origin=log.header.origin, title=title, locator=locator)
    # Default bindings retain their existing representation for recovery.
    if tree_name != "data":
        identity["tree_name"] = tree_name
    return identity
