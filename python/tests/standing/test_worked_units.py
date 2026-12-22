"""Independent worlds for the unit trail in section 6."""

import pytest
import yaml
from beliefs import stored
from helpers import world
from helpers.reservation import COHORT, group

from science.config import ReadContext
from science.refusal import Refused
from ._worked import NONE, POSSIBLE, PRIOR, UNKNOWN, bootstrap, check, read, session


ADULT = "cohort:adults"
OTHER = "cohort:other"
ALL = "cohort:all"
SCOPE = f"testing/scope=generic:{ADULT}"


def _contract(monkeypatch, case):
    document = yaml.safe_load(world.TEST_CONTRACT)
    contract = document["contract"]
    if case == "no dimension":
        for dimension in ("scope", "setting"):
            del contract["dimensions"][dimension]
    else:
        contract["scope_relations"] = {
            "adult-subset": {"dimension": "scope", "relation": "narrower",
                             "left": {"sort": "cohort", "term": ADULT},
                             "right": {"sort": "cohort", "term": ALL}}}
    monkeypatch.setattr(world, "TEST_CONTRACT", yaml.safe_dump(document))


@pytest.mark.parametrize("case,label", [
    ("exact", PRIOR), ("other", POSSIBLE), ("broader", PRIOR), ("unrestricted", POSSIBLE),
    ("readout", NONE), ("unrelated", UNKNOWN), ("no dimension", POSSIBLE), ("interval", NONE),
    ("no key", None), ("uncited", UNKNOWN), ("two keys", NONE), ("partial", NONE),
    ("mixed", NONE), ("absent", NONE),
])
def test_unit_trail(certified_work, monkeypatch, case, label):
    if case in ("no dimension", "broader"):
        _contract(monkeypatch, case)
    w = bootstrap(certified_work)
    with session(w, portable=True) as t:
        t.dataset("table", "unit\tvalue\n1\t2\n")
        t.claim()
        scope = [] if case in ("unrestricted", "no dimension") else [SCOPE]
        term = {"other": OTHER, "broader": ALL}.get(case, ADULT)
        unit = {"sort": COHORT, "term": term}
        if case in ("exact", "other", "broader", "unrestricted", "no dimension"):
            event = t.event(units=[unit])
        elif case == "interval":
            t.event(units=[{"start": "open", "end": "2026-11-07T14:40:51Z"}])
        elif case in ("partial", "mixed"):
            scope.append(f"testing/setting=generic:{OTHER}")
            extra = [group(OTHER)] if case == "mixed" else []
            w["root"] = t.assign(group(ADULT, role="reserved"), *extra)
        if case != "no key":
            _, run = t.assess("a", "table", applicability=scope)
        if case in ("unrelated", "two keys"):
            t.dataset("other", "unit\tvalue\n2\t3\n")
            _, run = t.assess("b", "other", applicability=[f"testing/scope=generic:{OTHER}"])
        if case in ("readout", "unrelated", "uncited"):
            source = t.mint("source", title="Fixture", doi="10.1000/fixture")
            event = t.event(source, units=[unit], runs=[] if case == "uncited" else [run])
    if case == "no key":
        assert read(w)["standing unavailable"] == "no assessed key"
        return
    key = None
    if case in ("unrelated", "two keys"):
        with pytest.raises(Refused, match="multiple-assessed-propositions"):
            read(w)
        ctx = ReadContext.open(w["cfg"])
        key, second = [stored.assessment_value(ctx.write_view().get(w[n]), profile=ctx.config.profile).key()
                       for n in ("a", "b")]
        assert key != second
        if case == "two keys":
            check(read(w, "b", key=second)[w["b"]], (NONE,))
    fields = read(w, "a", key=key)
    row = fields[w["a"]]
    check(row, (label,) if label == NONE else (label, event))
    if case == "other":
        assert "scope: unknown" in row and f"setting: spec unrestricted on {COHORT}" in row
    if case == "unrestricted":
        assert f"spec unrestricted on {COHORT}" in row
    if case == "no dimension":
        assert f"contract has no {COHORT} dimension" in row
    if case == "interval":
        assert "1 of those with units outside the contract | intervals: 1" in fields["coverage"]
    if case == "partial":
        assert "partly covered (reserved, 1/2 covered) under " + w["root"] in row
    if case == "mixed":
        assert "mixed (open, reserved, 2/2 covered) under " + w["root"] in row
    if case == "absent":
        assert fields["reservation"] == "no chain worked-case in the view"
        assert "reservation:" not in row
