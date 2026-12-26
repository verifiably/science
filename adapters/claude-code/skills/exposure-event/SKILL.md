---
name: "exposure-event"
description: "Record one look at data, or one piece of prior knowledge, as an exposure event."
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

Record what someone saw or already knew, as soon as it happens: one look at data (`channel` `read`, naming its `dataset:` or `source:` subjects) or one piece of prior knowledge (`channel` `knowledge`, with no subjects).
Record every look at a spec's own data, the datasets it observes or reads, before minting that `spec`: the event's place on the corpus chain, ahead of the spec, is the evidence of order. Keep one event on one side of a spec: looks made before a spec was minted and looks made after it are two events, since an event that mixes them can be placed neither before the spec nor after it.
An event for a readout cites the `run:` it read in `evidence` and names only what that run covers: datasets the run used and, where looks are recorded by term or interval, units the run's spec names.
No selected project is required. Write the JSON payload first and pass its path: `schema_version` 1, a one-line `title`, and the `facet`; `docs/commands.md` has a complete example.
Omit `recorded_by`, which the session supplies, and omit an optional field instead of giving it null or an empty value. `observer`, `observed_at` and the external `evidence` tokens are yours to state. `observed_at` is a whole UTC second (`2026-11-06T09:15:00Z`), or a bare date (`2026-11-06`) when the evidence establishes only the UTC day of the look: the look happened sometime that UTC day. A date is not midnight; a day and its midnight are two different events. Never write a local date whose UTC day the evidence does not establish.
Every list you give, `subjects`, `units`, `propositions` and `evidence`, must be sorted and distinct, or the payload is refused: strings in code-point order, units in the order `docs/commands.md` gives. Sort them before showing the payload to anyone for approval.
Every subject, proposition and `run:`, `act-report:` or `holdings-observation:` evidence token must resolve in the session's live corpora, and every term unit's sort must be one the configuration declares.
On a world several programs share, recording the event is half the step: claim it for its program next. Until a project's query names it in a clause holding one `addresses` predicate and nothing else, the event is unattributed, and every program whose gate passes `--block-on unattributed` stops on it until that program's assignment considers it. Check the grant, world and project. Read the complete query and its uid together. If the claim is missing, run `project-claim --target <unpinned project address> --address <event address> --expected-revision <uid>` within that grant. Verify the complete query, including all earlier clauses, and `exposure-log --claimed` for that project at the same revision. Read every page of both. Never mint the event again to repair a claim.
An event changes no assignment: the current `reservation-head` stays current and lists the new event as not considered.
When a refusal carries `data.existing`, the identical event is already recorded and is safe to cite when the session mounts its holder; `data.occupied` means another kind of record holds that address.
