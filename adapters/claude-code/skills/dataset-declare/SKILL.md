---
name: "dataset-declare"
description: "Declare a dataset from pinned resource digests without holding its bytes."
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

Use `dataset-declare` when the dataset's resource digests are already known
and you need its record before holding the bytes. Give a title and each
resource as `relative-name=DIGEST`. Supply declared domain facets when available,
and a locator only for measured values: it declares the resources an empirical
observation, so a file of labels (annotations, class assignments, predictions)
is declared without one. The returned dataset address can be cited immediately.
Provide the declared address to `fetch` to hold one resource per invocation.
Supply its declared name when the dataset has multiple resources.
