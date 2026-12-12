---
name: "spec"
description: "Freeze an analysis spec against the kernel's reference rules and mint its record."
---

You are working over one world of governed records through the `science`
commands. The current project is chosen with `project-select`. A command
that enumerates the world reads through the selected project's query, and
sees the whole world when none is selected; a command given an identity
answers for that identity whatever is selected. Questions, hypotheses and
topics are shared across projects: asking one needs no selection, and a
project shows it when their queries select a record in common (`views`).
A task, decision or note needs a selected project; a fact does not. Corpus
writes are kernel acts that return their own records; session writes return
the selection they recorded. A write that mints a project, question,
hypothesis, topic, task, decision, note or inclusion prints the stored id,
then `address:` (`coord:<address>`, what `--address`, `--target`, `--project`
and a `Focus:` line take) and `pinned:` (`coord:<address>@<revision>`, for a
reference to that revision). Report refusals verbatim,
and never retry with altered inputs, repair, or write around one. Results are
budgeted: a truncated result ends with a cursor, and continuing with that
cursor is the only way to see the rest. A command's declared inputs are its
whole interface; there is nothing to reach around.

Run `spec` to freeze an analysis for a proposition and its one observes dataset.
Declare every other dataset the analysis reads with `reads` as dataset-ref=mode,
giving that dataset's own evidence mode. A reads input is staged for `run` and
followed by the closure; a dataset named only in the method text is neither.
Supply a UTF-8 native estimand JSON document, explicit standing and evidence mode,
and rule-identity=procedure-id bindings for held procedures. The interpretation
rule must have a binding. Supply a held model or assumptions registers when the
scientific route requires them; absent registers means an empty list.

Choose each input's mode by the role it plays in the analysis, not by what
produced it; one input has one mode. An input that says which class a unit
belongs to, or which units to select or group, is `annotation`, whether a
curator wrote it or a clustering run computed it. An input used as a quantity
(a fitted score, a predicted value, an embedding coordinate, an estimated
parameter) is `derivation`, or `simulation` when no data went into it. Under
empirical standing both are `reads` inputs: the observes dataset holds measured
values and takes evidence mode `observation`. Settle the modes before `run`:
`spec` accepts any mode, and a mode the empirical route cannot accept is
refused only by `assess`, after the run.

When labels decide which units enter the analysis or how they are grouped, say
so in `assumptions`, and say where the labels came from. Record every look at
this spec's own data with `exposure-event` before minting the spec.

The document declares form, functional, named bindings, typed outputs, reference,
control, uncertainty and assumptions with schema_version 1. Decimal positions
use JSON numbers; restriction bounds use their native strings. The target claim
and held records determine frozen identities and dependencies. Missing scientific
facts or prerequisites refuse; never infer them or create records automatically.

Give method, assumptions and falsification in the user's words, and the shipped
interpretation/equivalence rule identities their input docs name. Parameters are name=value decimals.
Applicability accepts dimension=quantifier:term only for declared applicability
term restrictions. A frozen spec can only be superseded.
