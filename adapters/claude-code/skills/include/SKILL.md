---
name: "include"
description: "Include a shared view with nothing in the world yet under the selected project, or withdraw it."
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

Run `include` only for a shared view whose query selects nothing in the world yet —
an empty query, or a term no record references — to list it under the selected
project. A view that has a subject is placed by its query alone: `include` refuses it
(`subject-not-empty`), and the way to bring it into a project is to edit a query. It
also refuses when the subject cannot be established (`subject-unknown`): the session
does not mount every admitted corpus, or the view's query is refused. With `withdraw`
it withdraws the project's inclusion; that needs only the inclusion, so it works after
the view has gone. Asking a question never includes it. Report the record written.
