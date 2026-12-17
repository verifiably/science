"""Explicit project membership, independent of which records the query selects."""
from beliefs.view_query import Addresses, Clause, ViewQuery

__all__ = ["clause_addresses", "claimed_addresses"]


def clause_addresses(clause: Clause) -> tuple[str, ...]:
    """A conjunction can narrow an address list, even with another address list."""
    match clause.predicates:
        case (Addresses(values),):
            return values
        case _:
            return ()


def claimed_addresses(query: ViewQuery) -> frozenset[str]:
    return frozenset(address for clause in query.clauses
                     for address in clause_addresses(clause))
