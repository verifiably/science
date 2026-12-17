---
name: "project-claim"
description: "Add existing world records to a project's explicit address claims"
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

Run `project-claim` only with authority for the project and each addition.
Use only the project's unpinned `coord:<root>` address as `target`. Resolve a
name with `project-show --full` and check the address, world and selection.
Read the complete query and pass its revision as `expected_revision` when
the grant or verification depends on that read. Repeat `--address` for a batch
of existing world records. This neither creates nor selects a project.

One new clause claims just the missing addresses. Empty success means all
were already claimed at the read. It supplies no revision. Read every page
of the project again and check the claims and each earlier clause, including
duplicates. For events, verify `exposure-log --claimed` for this project at
that same revision. Stop on disagreement or conflict. Reconcile uncertain
writes in the original session before considering a fresh invocation.
Never remint an event to repair its claim or substitute a redirect without
authority. Use `revise` for separately authorized general edits.
