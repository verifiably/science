import pytest
from beliefs.confinement import host_prerequisites

from science.commands import record
from science.config import ReadContext
from science.refusal import Refused
from ._worked import FULL, NONE, PRIOR, START, check, read, restore, session


def test_five_assessments(certified_worker_work):
    w = restore(certified_worker_work, FULL)
    names = ("a1", "a2", "a2b", "a3", "a4")
    plain = read(w, *names, chain=None)
    held = read(w, *names)
    for name, spec, run, role, assignment in (
        ("a1", (PRIOR, w["e3"]), None, "open", "root"),
        ("a2", (NONE,), None, "reserved", "root"),
        ("a2b", (NONE,), (PRIOR, w["e5"]), "reserved", "root"),
        ("a3", (PRIOR, w["e5"]), None, "open", "next"),
        ("a4", (NONE,), None, "not covered", "next"),
    ):
        row = held[w[name]]
        check(plain[w[name]], spec, run)
        assert row.startswith(f"{plain[w[name]]} | reservation: {role} under {w[assignment]}")
        assert ("flagged by " + w["next"] in row) == (name == "a2")
        assert ("not admitted" in row) == (name == "a4" or host_prerequisites() is not None)
    fields = dict(record.handle(ReadContext.open(w["cfg"]), address=w["a2b"])[0].pairs)
    assert fields["note"] == held["note"] and "reservation" not in fields
    assert plain[w["a2b"]].endswith(f"spec: {fields['spec']} | run: {fields['run']}")


@pytest.mark.parametrize("name,mode", [("labels", "observation"), ("labels", "annotation"),
                                       ("declared", "annotation"), ("summary", "derivation")])
def test_invalid_observation(certified_worker_work, name, mode):
    w = restore(certified_worker_work, START)
    with session(w) as t:
        t.claim()
        run = t.execute(name, t.spec(name, evidence_mode=mode))
        with pytest.raises(Refused) as caught:
            t.mint("assess", run=run)
        error = caught.value.refusal
        assert error.code == "kernel-refused" and error.data["kind"] == "EligibilityUnmet"
        reason = "no-empirical-observation-facet" if name == "labels" else "standing-route-mismatch"
        assert reason in error.message
