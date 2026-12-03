---
name: "fetch"
description: "Hold a mounted dataset's bytes from a local path or an https URL, after checking the declared digest."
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

Run `fetch` when a dataset record is mounted from another installation and this
machine needs to hold one of its resources. Give the dataset's address and a
`source`, either an absolute path or an HTTPS URL. Supply the exact declared
`resource` name for a multi-resource dataset. Fetch infers the name for a
single-resource declaration. It checks the source against the selected digest and requires
the `[fetch]` policy to allow it. It returns the holdings observation.

For a declared tree resource, use an attended session and supply an absolute
local directory. Fetch verifies the member names and bytes against the declared
tree digest before writing.
