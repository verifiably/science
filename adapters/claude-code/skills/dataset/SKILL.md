---
name: "dataset"
description: "Hold a local file or directory in the store and mint the dataset record under its content address."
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

Run `dataset` when the user has a data file or directory of files on this
machine that an analysis will observe, or the vocabulary list a contract
binds. Give the file or directory path and a title; add `resources` to select
relative POSIX file paths within a directory (absent, all regular files under
the directory are held), `locator` for an accession the record should cite,
and `facets` for domain facets the contract declares. The output is the minted
record only; if it refuses, report the refusal and change nothing.

Use `--tree` to hold a directory as one resource named `data`. Its identity
includes each relative member path. Use `--resources` to select specific files.

Give `locator` only for measured values: it declares the bytes an empirical
observation, and no command inspects them. Hold a file of labels (annotations,
class assignments, predictions) with no `locator`. Split a file that mixes
measured values and labels into two datasets before a spec cites either: a
dataset carries the declaration for all of its bytes or for none.
