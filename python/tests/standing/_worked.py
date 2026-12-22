"""Build and reopen disposable evidence trails using production commands."""

import random
import re
from contextlib import contextmanager

import pytest
from beliefs import stored
from beliefs.admission import AdmissionRefused, admit
from beliefs.confinement import host_prerequisites
from beliefs.recipe import MINIMAL_POLICY
from fixtures.analysis.demo import create
from helpers.reservation import assignment_facet, event_facet, write_payload
from helpers.snapshot import Derived, Root, copy_value, materialize
from helpers.world import open_rig

from science import closure
from science.commands import belief, derive, run
from science.config import ReadContext, load_config


CHAIN = "worked-case"
PRIOR = "after recorded exposure"
NONE = "no exposure recorded before"
UNKNOWN = "order not established"
POSSIBLE = "overlap not established"
COMMANDS = ("dataset", "claim", "spec", "derive", "run", "assess", "verify", "exposure-event",
            "reservation-assignment", "belief", "record", "source")


@contextmanager
def session(world, *, portable=False):
    with pytest.MonkeyPatch.context() as patch:
        if portable or host_prerequisites() is not None:
            for module in (derive, run):
                patch.setattr(module, "POLICY", MINIMAL_POLICY)
                patch.setattr(module, "host_prerequisites", lambda: None)
        with open_rig(world["cfg"], COMMANDS) as (dispatcher, ctx):
            yield Trail(world, dispatcher, ctx)


def group(role, *datasets):
    return {"role": role, "units": [{"record": ref} for ref in sorted(datasets)]}


class Trail:
    def __init__(self, world, dispatcher, ctx):
        self.w, self.d, self.ctx = world, dispatcher, ctx
        self.work = world["work"]

    def mint(self, command, **args):
        text = self.d.invoke(command, args).text
        kind = {"claim": "proposition", "spec": "analysis-spec", "derive": "run",
                "assess": "assessment"}.get(command, command)
        return next(token for token in text.split() if token.startswith(kind + ":"))

    def dataset(self, name, contents, declared=True):
        path = self.work / f"{name}.tsv"
        path.write_text(contents)
        args = {"locator": f"accession:FIX-{name}"} if declared else {}
        self.w[name] = self.mint("dataset", path=str(path), title=name, **args)

    def split(self, source, name, expression):
        code = self.work / "split"
        code.mkdir(exist_ok=True)
        target = f"{name}.tsv"
        (code / "Snakefile").write_text(f"""rule cut:
    input: "inputs/{source}.tsv"
    output: "{target}"
    run:
        from pathlib import Path
        rows = Path(input[0]).read_text().splitlines(keepends=True)
        Path(output[0]).write_text({expression})
""")
        ref = self.mint("derive", code=str(code), dataset=self.w[source], title=name,
                        entrypoint="split/Snakefile", targets=[target])
        self.w[name], = [n.id for n in self.ctx.write_view().iter_stored()
                         if n.kind == "dataset" and n.title == name]
        return ref

    def event(self, *subjects, units=(), runs=(), **changes):
        if runs:
            changes["evidence"] = sorted(runs)
        facet = event_facet(channel="read" if subjects else "knowledge", subjects=sorted(subjects),
                            units=list(units), **changes)
        return self.mint("exposure-event", payload=write_payload(self.work, facet))

    def assign(self, *groups, **kwargs):
        def first(group):
            unit = group["units"][0]
            return unit["record"] if "record" in unit else unit["term"]

        facet = assignment_facet(chain=CHAIN, groups=sorted(groups, key=first), **kwargs)
        return self.mint("reservation-assignment", payload=write_payload(self.work, facet))

    def root(self, *groups):
        self.w["root"] = self.assign(*groups, events=[self.w["cut"]])

    def characterize_event(self):
        data = self.w["discovery"]
        self.w["e3"] = self.event(data, units=[{"record": data}], runs=[self.w["characterize"]])

    def claim(self):
        self.w["prop"] = self.mint("claim", **self.w["args"]["claim"])

    def spec(self, name, *, reads=False, **kwargs):
        options = self.w["args"]["spec"] | kwargs
        if reads:
            options.update(reads=[self.w["labels"] + "=annotation", self.w["summary"] + "=derivation"],
                           assumptions="Classes from the synthetic labels file group units by parity.")
        return self.mint("spec", dataset=self.w[name], target=self.w["prop"], **options)

    def execute(self, name, spec, *, changed=False):
        code = self.work / "analysis/workflow/Snakefile"
        text = self.w["workflow"].replace("inputs/data.txt", f"inputs/{name}.tsv")
        if changed:
            text = text.replace("n\\t1", "n\\t2")
            assert text != code.read_text()
        code.write_text(text)
        return self.mint("run", spec=spec, dataset=self.w[name], **self.w["args"]["run"])

    def assess(self, label, name, *, spec=None, verify=False, changed=False, **options):
        spec = spec or self.spec(name, **options)
        run_id = self.execute(name, spec, changed=changed)
        ref = self.mint("assess", run=run_id)
        if verify:
            self.d.invoke("verify", {"assessment": ref, **self.w["args"]["verify"]})
        self.w[label] = ref
        return spec, run_id


def bootstrap(work):
    root = work / "case"
    demo = create(root)
    return dict(cfg=load_config(demo.config), work=root, args=demo.authoring_inputs(),
                workflow=(demo.code / "workflow/Snakefile").read_text())


def tables(work, *, portable=False):
    w = bootstrap(work)
    rng = random.Random(71)
    def table():
        return "".join(f"{i}\t{rng.randrange(1000)}\n" for i in range(12))
    with session(w, portable=portable) as t:
        t.dataset("measurements", table())
        labels = "".join(f"{i}\t{i % 2}\n" for i in range(12))
        t.dataset("labels", labels, declared=False)
        t.dataset("declared", "".join(reversed(labels.splitlines(keepends=True))))
        t.dataset("third", table())
        runs = [t.split("measurements", name, f"''.join(r for r in rows if int(r.split()[0]) % 4 {op} 2)")
                for name, op in (("discovery", "<"), ("held", ">="))]
        w["cut"] = t.event(w["measurements"], runs=runs, effect="non-exposing")
    return w


def start(work, w, *, portable=False):
    with session(w, portable=portable) as t:
        t.root(group("open", w["discovery"]), group("reserved", w["held"]))
        w["characterize"] = t.split("discovery", "summary", "str(len(rows))")
    return w


def finish(work, w, *, portable=False):
    with session(w, portable=portable) as t:
        t.characterize_event()
        t.claim()
        _, r1 = t.assess("a1", "discovery", reads=True, verify=True)
        w["first"] = t.event(w["discovery"], runs=[r1])
        s2, r2 = t.assess("a2", "held", reads=True, verify=True)
        w["e5"] = t.event(w["held"], runs=[r2])
        w["next"] = t.assign(group("open", w["discovery"], w["held"]), predecessor=w["root"],
                             events=sorted([w["cut"], w["e3"], w["first"], w["e5"]]),
                             evidence=[w["e5"]], flagged=[w["a2"]])
        t.assess("a3", "held", reads=True, parameters=["alpha=0.1"], verify=True)
        t.assess("a2b", "held", spec=s2, changed=True, verify=True)
        t.assess("a4", "third")
    return w


TABLES = Root("evidence-tables", tables)
START = Derived("evidence-start", TABLES, start)
FULL = Derived("evidence-full", START, finish)


def restore(base, stage):
    image = materialize(base, stage)
    image.restore()
    return copy_value(image.value)


def read(w, *names, chain=CHAIN, key=None):
    ctx = ReadContext.open(w["cfg"])
    prop = w["prop"]
    report = belief.handle(ctx, proposition=prop, key=key, chain=chain)
    selected, answer = closure.select_answer(ctx.claim_view(prop), key)
    assert report[1].title == "answer" and report[-1].title == "evidence standing"
    actual = dict(report[1].pairs)
    assert actual.get("key") == selected and actual["kind"] == type(answer).__name__
    if hasattr(answer, "belief_input_digest"):
        assert actual["belief_input_digest"] == answer.belief_input_digest
        assert actual["value"] == str(answer.value)
        assert actual["policy_binding"] == f"{answer.policy_binding.rule} {answer.policy_binding.implementation}"
    else:
        assert actual["reason"] == answer.reason and "belief_input_digest" not in actual
        if hasattr(answer, "detail"):
            assert actual["detail"] == answer.detail
    block = dict(report[-1].pairs)
    assert block["note"] == "Exposure records are optional; no recorded exposure is not evidence that none happened."
    assert [k for k, _ in report[-1].pairs if k.startswith("assessment:")] == sorted(w[n] for n in names), block
    if names:
        inputs = ctx.gather_inputs(prop, key=selected)
        observations = ctx.evaluation_observations(prop)
        for ref in (w[n] for n in names):
            a = stored.assessment_value(ctx.mount_holding(ref).view.get(ref), profile=ctx.config.profile)
            result = admit(a, inputs.runs[a.run], observations,
                           inputs.verifications, inputs.dependencies)
            label = f"not admitted ({result.reason})" if isinstance(result, AdmissionRefused) else "admitted"
            assert block[ref].startswith(f"{a.outcome} | {label}"), block[ref]
    return block


def check(row, spec, run=None):
    for label, (expected, *events) in (("spec", spec), ("run", run or spec)):
        field = row.split(f" | {label}: ")[1].split(" | run: ")[0].split(" | reservation: ")[0]
        assert field.startswith(f"{expected} | {len(events)} events"), field
        assert re.findall(r"exposure-event:[0-9a-f]{64}", field) == sorted(events), field
