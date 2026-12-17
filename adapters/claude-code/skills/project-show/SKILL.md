---
name: "project-show"
description: "Show one project: its query, the questions, hypotheses, topics and themes it shows, and its tasks, decisions and notes."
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

Run `project-show` to see one project: the selected one, or the one named
with `project` for this call only, which leaves the session's selection
where it was. It shows the project's address, standing revision, name and
canonical query, then its records — open tasks first, then the questions,
hypotheses, topics and themes it shows, plus decisions, notes and closed tasks —
each with its address. With
nothing selected and no project named it refuses; select one with
`project-select` or name one.

With `full` false it prints the overview instead: the project's body, its address,
when it was last revised and a one-line summary of its query; open tasks; the views
it shows; the five newest record changes, newest first, with their UTC time; and
counts of decisions, notes and closed tasks in place of their rows. A query summary
that starts `any of:` lists alternatives: a record any one of them selects is in the
project. When the views could not be evaluated, `recent` says it covers the project's
own records only. The overview omits the canonical query and the standing revision.
The summary counts each distinct explicitly claimed address once across all
claim clauses. Check the full query for membership. For the exposure events the query claims, run `exposure-log` with `claimed`.
