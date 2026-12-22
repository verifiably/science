"""Strict registration order at a captured tip."""

from beliefs.creation import CorpusOrder, OrderUnavailable
from beliefs.world.view import WorldReadView


class Order:
    def __init__(self, view, history):
        self.view = view
        self.refused = tuple(c for c in history.corpora if isinstance(c, OrderUnavailable))
        self.read = tuple(c.corpus_id for c in history.corpora if isinstance(c, CorpusOrder))
        self._records = {(c.corpus_id, r.record_id): (c.genesis, r)
                         for c in history.corpora if isinstance(c, CorpusOrder) for r in c.records}
        self._holders = view.holders_of if isinstance(view, WorldReadView) else lambda ref: (view.corpus_id,)

    def _creation(self, ref):
        address = self.view.resolve(ref)
        if address is None:
            return None
        holders = self._holders(address)
        position = None
        for holder in holders:
            entry = self._records.get((holder, address))
            if entry is None:
                return None
            genesis, row = entry
            if row.origin != "ordinary" or row.registration is None or row.settlement is None:
                return None
            if row.uid != self.view.get(address).uid:
                return None
            current = genesis, row.registration, row.settlement
            if position is not None and current != position:
                return None
            position = current
        if position is not None:
            return frozenset(holders), position[2]
        return None

    def before(self, first: str, second: str) -> bool:
        a, b = self._creation(first), self._creation(second)
        return bool(a and b and a[0] & b[0] and a[1] < b[1])
