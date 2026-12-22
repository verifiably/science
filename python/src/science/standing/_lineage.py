"""Dataset relations on the evaluation's frozen view."""

from collections import defaultdict

from beliefs import stored
from beliefs.corpus import lineage_snapshot, retraction_standing
from beliefs.lineage import LineageSnapshot, effective_routes, resolve_ancestor, retire
from beliefs.reservation import RecordUnit

from ._capture import Unavailable
from ._rows import _accepted


class Lineage:
    def __init__(self, snapshot: LineageSnapshot):
        self.snapshot = snapshot
        self._paths = {}
        self._uncertain = set()

    def path(self, root: str) -> tuple[str, ...]:
        if root not in self._paths:
            path = [root]
            while path[-1] in self.snapshot.bases:
                routes = effective_routes(self.snapshot, path[-1])
                if len(routes) != 1:
                    break
                route = routes[0]
                parent = route.resolved_ancestor
                if (not route.resolved_run or not parent or parent in path
                        or route.stored_ancestor not in route.transforms):
                    break
                path.append(parent)
            if resolve_ancestor(self.snapshot, root).terminal != path[-1] or path[-1] in self.snapshot.bases:
                self._uncertain.add(root)
            self._paths[root] = tuple(path)
        return self._paths[root]

    def uncertain(self, root):
        self.path(root)
        return root in self._uncertain

    def related(self, left, right):
        return left in self.path(right) or right in self.path(left)


def lineage(captured, datasets):
    view = captured.view
    facets = {n.id: n.facets[stored.RETRACTION_FACET] for n in view.iter_stored()
              if n.kind == "retraction" and _accepted(captured, n.id)}
    retired = defaultdict(set)
    for address, upheld in retraction_standing(view, facets).items():
        if address in facets and upheld:
            target = facets[address]["target"]
            if target["arm"] == "route":
                retired[target["resolved"]].add(target["route_identity"])
    snapshot = lineage_snapshot(view, sorted(datasets))
    return Lineage(retire(snapshot, retired))


def dataset_units(units):
    return {u.record for u in units if isinstance(u, RecordUnit) and u.record.startswith("dataset:")}


def dataset_references(event, paths, resolve):
    units = {resolve(ref) for ref in dataset_units(event.units)}
    subjects = {resolve(s) for s in event.subjects if s.startswith("dataset:")}
    return units | {s for s in subjects if not any(s in paths.path(u) for u in units)}


def required(view, ref):
    address = view.resolve(ref)
    if address is None or not view.holds(address):
        raise Unavailable(f"missing record {ref}")
    return address
