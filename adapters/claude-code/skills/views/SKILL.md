---
name: "views"
description: "List the shared views the selected project shows and why, every one with none selected, or the projects that show one."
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

Run `views` to see which shared questions, hypotheses, topics and themes a project
shows. Under a selected project (or one named with `project` for this call), a view
shows when the records its query selects and the records the project's query selects
share at least one record; each row gives the shared records' count and the first few
addresses, or says the project includes a view whose query selects nothing yet. It
also names views whose query the kernel refused (`unevaluated`), inclusions whose
effect an incomplete capture cannot settle, and inclusions that have lapsed. Every row
was read at the one capture the `selection` block stamps. With nothing selected it
says so and lists every standing view, without reasons. With `of` it reads the other way: every
standing project that shows that one view, and why, and how many it examined. Report
the rows as given; a row's reason is the rule's, not a judgement of relevance.
