---
name: research-handoffs
description: Use when a research task enters Explore, Probe or Confirm, when drafting a stage handoff or a bounded grant for one stage visit, when recording earlier looks before a pre-statement or spec, when an approved handoff must change, or when closing a stage visit with its receipt.
---

# Research handoffs

A research task does one of four kinds of work, its stage: Sketch maps a question,
Explore finds leads, Probe takes one descriptive look at unseen data, and Confirm
tests a prediction under an approved rule. Entering Explore, Probe or Confirm is a
handoff: a short written statement of what the next look may use. On a shared world
one bounded grant, a `decide` recording the owner's permission, covers one visit to
one stage on one task. This skill drafts the handoff and the grant, records them in
order, and closes the visit with a receipt.

Sketch begins with keeping the question, which the `discuss` skill's capture ending
does; this skill starts where Explore names its data.

## Boundaries and preconditions

Write world records only through the science commands named here, by their
declaration names. Edit no existing record except where a step says so: a
successor assignment, a spec superseded under an approved amendment, and the
narrow claim of an exposure event in the project's query.

Choose the route first, under "Which world" below. On a shared or disposable
world, check that science commands are reachable and that the destination
world's project is selected; on a shared world that is the project the grant
names. If either is missing, stop with a plain message; tell the person to run
`project-select` when needed, and never select a project yourself. Files only
needs no selected project: it identifies units by their local identity (file
path and digest, accession, or the program's unit names) in the task's batch
log. It still reads every world that governs those units, as the unit check
says, and stops on a hold it cannot resolve.

The skill departs from a science skill's usual boundaries in two ways. It writes
handoff drafts and batch accounts as files where the task keeps its analysis,
never in the science repository, and commits nothing. It records stage
declarations and owner decisions made off a shared world as notes on the task in
the workspace's tracker.

Before reading results, follow the workspace's exposure policy in its agent guide
or protocol. An approval is the owner's own words about an exact draft. Your own
judgment, a reviewer's message, an approval of different text and a stage
declaration are not approvals. A draft that changes after approval has a new
digest: ask again. With no owner present, write the draft and stop. Report a
refusal verbatim and stop that path.

## Which world

- **Shared world**: any world its operator has not declared disposable. Writes
  there need a grant (`grant.md`).
- **Disposable world**: one its operator has declared disposable. It needs no
  shared-world grant. Save its events and the evidence that identifies their
  inputs and order before it is discarded; a disposable Confirm also keeps the
  handoff, approvals, spec history, run and verification records in their
  original order. Preserve the only copy until its retention is checked.
- **Files only**: work outside any world. Keep each batch account with the task,
  abandoned work included, and enter it as exposure events when the work first
  writes to a world. Sketch and Explore can run entirely in files. Probe and
  Confirm cannot: a Probe's pre-statement is a project note minted before
  access, and a Confirm's chain lives on a world. On files only they stop at
  the approved draft until a disposable world, or a shared world once the
  interim restriction lifts, can take those records.

On every route the owner approves each Probe, each Confirm, each amendment and
each release of reserved units. Off a shared world, record that decision on the
task with the owner's words and the draft's digest.

## Interim restriction: unguarded query writes

A project's query is written whole by `revise`, so a clause another writer added
between the read and the write is lost. Until science ships a guarded query
write, and this section changes with it:

- On a shared world each batch's exposure event and its claim in the project's
  query need the owner present, approving that event and that query change
  together, at every stage, Sketch included. One Explore session typically costs
  one such approval.
- **Defer shared-world Probe and Confirm.** Draft the handoff, check the units
  and get the review, then stop before the first world write of the visit and
  say why. A deferred visit writes nothing to the world: it records its stop
  and its drafts on the task, with their digests, in place of the receipt.
  Disposable worlds may proceed under the same rules; files only stop at the
  approved draft of a Probe or Confirm, as "Which world" says.
- A guarded write would protect concurrent edits only. Permission would still
  come from the owner.

## Declare the stage on the task

The stage is a stamped note on the task of the exact form
`research stage: <name> — <reason>`, with `Sketch`, `Explore`, `Probe`,
`Confirm` or `none`; the last such note governs. If the task has none, resolve
it once, before stage work: the nearest ancestor's note (an explicit `none`
ends the search), then the line `Default research stage: <name>.` in the
workspace root's agent guide (AGENTS.md), then `none`. Write the result with
its source as the reason. A tool-only task in a research workspace writes
`research stage: none — tooling only`. Resume from the task's own note; a
moved task or a changed parent or default leaves it alone. A stage grants no
permission and satisfies no handoff, an inherited Confirm included. To change
stage, close the current visit, then append a new declaration with its reason.
A return to a stage is a new visit.

## Three rules at every stage

1. **Record looks.** Keep one account per batch: who looked and when, the
   question, the measured datasets and actual units, the search choices, how
   many candidates were considered and which were abandoned. On a world, write
   each batch as one `exposure-event`. Literature, discussion and model
   knowledge can suggest leads; none is evidence for `belief` by itself.
2. **Declare truthfully.** Hold a label file without the observation
   declaration; read class membership as `annotation` and a model's output as
   `derivation` or `simulation`; split a file mixing measurements and labels
   before a spec cites either; say in a spec's assumptions where labels that
   select or group units came from; record every look at a spec's data before
   minting it.
3. **Respect reservations.** Run the unit check below before authorizing a read
   and again just before access. A read list can narrow permission; it never
   overrides a hold.

## The unit check

For each dataset or unit a visit will read:

1. `record --address <dataset or source>` for its identity and its other
   identifiers, or its local identity on files only. List its aliases,
   overlapping samples and derived copies, asking the person for any the world
   does not hold.
2. `reservation-head --chain <chain>` on every world that governs these units,
   for every chain the program's rules govern, adding `--scope <proposition>`
   for each chain scoped to a proposition. Note the current assignment and the
   role of each unit and alias. A governing world that cannot be read leaves
   the holds unresolved: stop.
3. `exposure-log` on the same worlds: read every page of the unfiltered
   `exposure-log`, events with no subjects included (prior knowledge names
   units, not records), and keep each event whose units overlap the units to
   be read or whose coverage cannot be resolved. `exposure-log --subject
   <address>` narrows the list as an aid only, never as the whole check. Read
   each kept event's facet with `record --address <event>` and apply the
   program's rule.
4. Compare with the task's own batch log, sibling tasks, earlier attempts and
   other worlds that used the same units or aliases.

The first check goes in the draft: each unit, its role, the assignment
address, the looks found, and the time of the check. Uncertain coverage is
resolved before any read. Missing or ambiguous history leaves independence
unestablished: choose other units or keep the result exploratory.

The recheck just before access does not edit the draft. It is recorded
separately against the approved draft's digest, in the task's batch log, with
its time and its result. An unchanged result leaves the approval standing; a
change other than the visit's own writes stops the read.

Reserved units are spent or released only with the owner's explicit approval
under the program's release conditions, wherever the analysis runs. To open a
unit for exploration, record the successor assignment on its governing chain
with `reservation-assignment` **before** access, leaving unaffected units
protected. A Probe or Confirm may read a unit still reserved for its approved
purpose, then record the readout and write the successor when that use ends the
reservation. If another task still depends on the hold, stop: resolve that
conflict and revisit its handoff before spending its independence.

## The handoffs

Read the file for the stage being entered and follow it in order.

| Entering | File | The owner approves |
| --- | --- | --- |
| Explore | [explore.md](explore.md) | the read list, through the grant on a shared world, and any release |
| Probe | [probe.md](probe.md) | the exact pre-statement and the data it spends, on every route |
| Confirm | [confirm.md](confirm.md) | the reviewed, sized handoff and the named use of the reserved units, on every route |

Every route ends with [grant.md](grant.md): the grant decision on a shared
world, the claim of each event, recovery of an interrupted claim, and the
closing receipt. [cases.md](cases.md) works through six situations that test
these rules.

## Earlier looks

Enter missing earlier looks when first writing to a world, as exposure events
giving their origin and timing and marking unknowns explicitly; on a shared
world reuse existing events and claim any unclaimed ones. Finish this before
minting a pre-statement or a spec. Split a batch that straddles a pre-statement
or a spec: one event on each side. A late entry documents a look; it cannot
prove the original order across worlds or date an unrecorded read. A grant
recorded now covers only recording earlier work, never permission for it.

## Close

End every visit with the receipt in [grant.md](grant.md), or a deferred
visit with its note on the task, then report the
addresses minted, what was not done and why, and each outstanding obligation
with its owner. Start no further stage unasked.
