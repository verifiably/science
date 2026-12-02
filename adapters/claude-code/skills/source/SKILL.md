---
name: "source"
description: "Record a published work as a source, addressed by its identifier."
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

Record a published work with its publisher title and every confirmed identifier.
Look the work up with `record` first, using all its confirmed identifiers together.
A refusal naming an existing record is the answer, not an obstacle: use that record.
Never retry with fewer identifiers. A provider identifier (`--provider
<registry>:<local>`) names a standing product or series only after you have
established from the provider's own evidence that the name denotes the smallest
standing product actually read, not one image, file, event or aggregate query. Follow a `source-correct` suggestion only when
adding an identifier to a source held exclusively in this write root. A source
held by another corpus is used as it stands.
