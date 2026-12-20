---
name: "exposure-log"
description: "List recorded exposure events, narrowed by subject, proposition or the events a project's query claims."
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

List the exposure events recorded in every configured live corpus, oldest observation first, then by address.
`observed at` prints the time exactly as recorded: a whole UTC second, or a bare date for a look known only to its UTC day. A UTC day lists ahead of that day's timed looks; that order does not show it came first. A day look definitely preceded an instant only if the day's last second is earlier, and possibly preceded it if the day's first second is.
`subject` (a `dataset:` or `source:` address) and `proposition` (a `proposition:` address) narrow the list and intersect. Both filters match current and former addresses through redirects in configured live corpora. An unheld address matches only its exact spelling. Each event shows the subject address it recorded.
`claimed` narrows it further to the events the selected project's query claims, a clause holding one `addresses` predicate that names the event; it needs a selected project (or `project` for the call) and refuses `no-current-project` without one. A selected project alone does not narrow the list. The `claimed by` row names the project at the revision read, or `any`.
Each subject prints beside its title; a subject no configured corpus holds reads `(not held)`.
A well-formed filter nothing matches is an empty list, not an error. Copies that differ between corpora refuse, naming their holders.
Use `record` with an event's address for its whole facet: the account, the bound digests and the evidence.
