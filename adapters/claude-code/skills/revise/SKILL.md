---
name: "revise"
description: "Revise a project, question, hypothesis, topic, theme, task or decision at its address."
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

Run `revise` to change a project, question, hypothesis, topic, theme, task or
decision by unpinned address; a shared view needs no selected project. An
inclusion is changed with `include`, not here. A topic must retain a non-empty body; a new query must
name at least one resolving address and have every closure anchor resolve.
Carried queries are not rechecked when renaming or editing prose. Fields not given carry over from the current revision; a
field the record's kind lacks refuses. Closing a task is `status` `done`
or `dropped`; `depends` replaces a task's dependencies and `clear_depends`
empties them. An address whose record has diverged into several standing
revisions refuses and names them; `repair` reconciles them into one, and
then every field must be given, since there is no single revision to
carry over from.

When editing from a prior read, supply `expected_revision` with the `uid` from
that same `record` result. A query replaces the entire field. Preserve every
clause outside the approved change. A stale revision refuses before writing.
Report the refusal. A new proposal requires a fresh read of the complete
record and authority for the change.
Never drop the guard or use `repair` to retry. Report the minted revision.
