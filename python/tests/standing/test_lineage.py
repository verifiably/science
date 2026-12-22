from types import SimpleNamespace

import pytest
from beliefs.lineage import Basis, LineageSnapshot, Route, retire
from beliefs.reservation import RecordUnit

from science.standing._lineage import Lineage, dataset_references


def route(child, parent, run="run:a"):
    return Route(child, run, run, parent, parent, (parent,), run)


def test_ordered_paths_and_narrowing():
    snap = LineageSnapshot((), {child: Basis("single", (route(child, parent),)) for child, parent in (
        ("dataset:a", "dataset:p"), ("dataset:b", "dataset:p"), ("dataset:c", "dataset:a"))}, {})
    paths = Lineage(snap)
    assert paths.path("dataset:c") == ("dataset:c", "dataset:a", "dataset:p")
    assert paths.related("dataset:c", "dataset:p") and paths.related("dataset:a", "dataset:c")
    assert not paths.related("dataset:a", "dataset:b")
    event = SimpleNamespace(subjects=("dataset:p", "dataset:b", "source:z"),
                            units=(RecordUnit("dataset:a"), RecordUnit("source:z")))
    assert dataset_references(event, paths, str) == {"dataset:a", "dataset:b"}
    event.subjects = ()
    assert dataset_references(event, paths, str) == {"dataset:a"}


@pytest.mark.parametrize("basis", [
    Basis("single", (Route("x", "r", "r", "y", None, ("y",)),)),
    Basis("single", (Route("x", "r", "r", "y", "y", ()),)),  # only reads
    Basis("single", (route("x", "x"),)),
    Basis("conflict", (route("x", "y"), route("x", "z", "run:b"))),
])
def test_broken_or_conflicting_route(basis):
    paths = Lineage(LineageSnapshot(("x",), {"x": basis}, {}))
    assert paths.path("x") == ("x",) and paths.uncertain("x")


def test_retirement():
    snapshot = LineageSnapshot(("x",), {"x": Basis("conflict", (route("x", "y"), route("x", "z", "run:b")))}, {})
    one = retire(snapshot, {"x": {"run:b"}})
    assert Lineage(one).path("x") == ("x", "y")
    none = Lineage(retire(snapshot, {"x": {"run:a", "run:b"}}))
    assert none.uncertain("x") and none.path("x") == ("x",)
