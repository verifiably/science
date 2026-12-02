"""Verify ordered expansions before journaling any missing children."""
from collections import defaultdict
from itertools import islice

from beliefs.identity import v1
from beliefs.errors import IdentityError
from science.acquisition.plan import MemberNames, parse_request
from science.refusal import Refusal, Refused

__all__ = ["Reconciliation", "batches", "wire"]


def batches(items):
    iterator = iter(items)
    while batch := list(islice(iterator, 128)):
        yield batch


def wire(seed):
    request = {"url": seed.url.url, "member": seed.name}
    if seed.expected is not None:
        request["expected"] = seed.expected
    return request


class Reconciliation:
    def __init__(self, journal, worker):
        self.journal = journal
        self.worker = worker
        self.children = defaultdict(list)
        self.names = MemberNames()
        for row in journal.requests:
            self.names.add(row.seed.name)
            if row.parent is not None:
                self.children[row.parent].append(wire(row.seed))

    def replay(self, members):
        rows = ((seq, members[r.seed.name]) for seq, r in enumerate(self.journal.requests, 1) if r.state == "fetched")
        return self.stage(rows)

    def stage(self, rows):
        j = self.journal
        total = len(j.requests)
        pending = []
        for batch in batches(rows):
            items = [dict(seq=seq, request=wire(j.requests[seq - 1].seed), path=str(path)) for seq, path in batch]
            known = {seq: (self.children[seq], j.requests[seq - 1].expanded, j.requests[seq - 1].digest)
                     for seq, _ in batch}
            results = self.worker.expand(items, total=total, known=known)
            for item, children in zip(items, results, strict=True):
                seq = item["seq"]
                prior = self.children[seq]
                state = j.requests[seq - 1]
                if children[:len(prior)] != prior or state.expanded and len(prior) != len(children):
                    identity = j.plan.source["traversal_identity"]
                    raise Refused(Refusal("traversal-drift", f"traversal drift at response {seq} ({state.digest}); "
                                          f"expected and observed identity {identity}, children differ"))
                if state.expanded:
                    continue
                suffix = children[len(prior):]
                total += len(suffix)
                if total > j.bounds.max_requests:
                    raise Refused(Refusal("expansion-refused", f"response {seq} proposes {total} requests, limit {j.bounds.max_requests}",
                                          {"seq": seq, "cause": "max_requests", "proposed": total, "limit": j.bounds.max_requests}))
                try:
                    for raw in suffix:
                        v1.encode(raw)
                        self.names.add(parse_request(raw, "member").name)
                except (IdentityError, ValueError, TypeError) as exc:
                    raise Refused(Refusal("expansion-refused", f"response {seq}: {exc}", {"seq": seq})) from exc
                pending.append((seq, suffix))
        return pending

    def commit(self, pending):
        j = self.journal
        for seq, suffix in pending:
            for row in suffix:
                j.append("planned", seq=len(j.requests) + 1, parent=seq, **row)
            j.append("expanded", seq=seq)
            self.children[seq].extend(suffix)
