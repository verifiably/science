---
name: "derive"
description: "Execute a dataset-production workflow under confinement, hold its outputs, and mint the run and derived dataset records."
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

Execute the dataset-production workflow at `entrypoint` under `code` for `targets` over `dataset` (and any `reads` datasets), hold its outputs in the store, and mint the run and derived dataset records under `title`.

The derived dataset inherits the empirical standing of `dataset`, whatever the workflow computes. A model's numerical output (fitted values, predictions, imputed values, embeddings, estimated parameters, characterization summaries) is therefore cited in a later `spec` under `reads`, with mode `derivation`, or `simulation` when no data went into it, and never as the observes dataset. Only values that are still measurements of the same unit, re-expressed without reference to the outcome or labels under test (a subset, a unit conversion, a normalization, aggregated replicates), are observed as `observation`.
To separate measured values from labels held in one dataset, run `derive` once for each half. Both halves inherit the container's standing; the split is what lets a spec observe the measurements and read the labels as `annotation`.
