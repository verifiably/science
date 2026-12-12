---
name: "assess"
description: "Derive the assessment a run's outputs support under its spec's rule, and mint it."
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

Run `assess` after `run`: name the run record, and the assessment the run's
outputs support under the spec's interpretation rule is derived and minted.
Nothing is judged here beyond the rule; admission to belief is what `verify`
enables and `belief` reports.

An assessment the kernel cannot admit is refused here, after the run, as
`kernel-refused` with `data.kind` `EligibilityUnmet`; the message carries the
reason, so read it before choosing a remedy. Two causes lie in how a spec under
empirical standing declared its observes dataset. With
`no-empirical-observation-facet`, that dataset carries no empirical-observation
declaration and inherits none, as when a label file held without a locator is
observed. With `standing-route-mismatch`, one cause among several is an
observes dataset that is declared, or inherits a declaration, and was given a
mode other than `observation`. For these two causes rerunning changes nothing:
the remedy is a spec whose observes dataset holds the measured values, with
labels and model outputs under `reads`, and a new run. Any other reason names
its own cause; report it as given.
