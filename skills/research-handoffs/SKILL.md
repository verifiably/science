---
name: research-handoffs
description: Use when picking up research that will read real data or set rules for it, even with no stage declared. Also use when entering Explore, Probe or Confirm, drafting a handoff or bounded grant, recording earlier looks before a pre-statement or spec, amending an approved handoff or closing a visit with its receipt.
---

# Research handoffs

Use this skill at pickup, before choosing a cutoff or reading values,
even if the task has no stage yet. Sketch maps a question. Explore curates
data and looks for leads. Probe takes one descriptive look at unseen data.
Confirm tests a prediction under an approved rule.

A handoff states what the next look may use. On a shared world one bounded
grant records the owner's permission with `decide` for one visit to one
stage on one task. Draft the handoff and grant, record them in order and
close the visit with a receipt.

For Sketch, keep the question with the `discuss` skill's capture ending.
Use `../seed-question/SKILL.md` for the map and visit outline.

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
refusal verbatim and stop that path. A stale claim can be recovered as a
new guarded write under the procedure in `grant.md`.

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
  the approved draft until a disposable or shared world can take those records.
  On this route, copying held datasets out of a shared world with the attended
  `export-run` or `export-dataset` command is file acquisition: it writes
  nothing to that world and needs no shared-world grant. Before the export, do
  the unit check and get the owner's approval of the Sketch outline or Explore
  read list that names each export. Then enter each export in the task's batch
  account. The stage's limits still bind what is read from the copy: Sketch
  reads no measured values.

On every route the owner approves each Explore read list and its purpose,
each Probe, each Confirm, each amendment and each release of reserved units.
Off a shared world, record that decision on the task with the owner's words
and the draft's digest.

## Guarded claims

On a shared world, before the first write or look, check that `project-claim`
accepts `--expected-revision`. If it does not, stop and keep the drafts
on the task. Never fall back to an unguarded query replacement.

For every stage, including Sketch, the owner's grant must cover each event
and the addition of its address to the project's query. Within those bounds
the visit needs no separate approval per batch. Follow [grant.md](grant.md)
to guard and verify each claim before using the event. All handoff, data
access, amendment and release approvals still apply.

## Declare the stage on the task

**Start a new pilot in Explore.** Choosing eligibility rules or cutoffs for
real data is empirical work, even before opening a table. This includes
planning or coding the rule for a read on another task. Check the purpose,
study history and approved protocol first.

1. Read the last stamped `research stage: <name> — <reason>` in task
   record order. Use the task's own note first, then the nearest ancestor
   with one. The names are Sketch, Explore, Probe, Confirm and `none`.
   An explicit `none` ends the search.
2. For a continuing study, even on a new task, preserve the protocol and
   existing limits. Use the documented work or protocol to supply a missing
   stage. Resolve any conflict or unclear mapping before the affected look.
   Neither a project default nor the new pilot rule changes an ongoing study.
3. For new research without a declaration, check the optional owner line
   `Default research stage: <name>.` in AGENTS.md at the registered
   `project.root` from `tasks where` on the checkout. Use the main checkout
   for in-tree or detached projects and the private overlay
   (`project.records`) for linked ones. Leave linked code alone.
   A missing guide or line leaves the stage undeclared. Never stamp
   `undeclared`. Resolve unreadable sources and conflicting declarations
   that this order cannot settle before relying on the result.

Choose the visit before work starts. Check that any declaration covers
the work. A stage grants no permission. Even an inherited Probe or Confirm
needs its own handoff and approval.

- For a new empirical task with no source, state the choice of Explore.
  Mixed software and research tasks also keep the checkout's software rules.
  A new pilot in an established program still follows its standing controls.
- Mapping a question, literature or source descriptions alone can stay in
  Sketch even where Explore is the default. Leave Sketch before empirical work.
- Tool trials, performance benchmarks, tests on invented fixtures and
  operational metrics alone are tooling. In a research workspace use
  `research stage: none — tooling only`, even under a research parent.
  Unrelated workspaces and writing or records upkeep alone need no automatic
  note. Respect explicit declarations. Actual scientific exposure always counts.
- If the purpose is unclear, check the brief. If still unclear, ask once
  what the task will do, suggesting Explore for a data pilot. Wait before
  doing empirical work.

With no task note, stamp the chosen stage once for research or a tooling
opt-out. Cite the source task and note, guide revision or study evidence,
or give the empirical purpose and absence of a source. Explain any departure
from the inherited choice in that note. Resume from the task's own note
after a pause, move or change of parent or default. Recording a visit already
in progress never restarts it or grants another look.

Keep prior looks, approvals and restrictions, including an old `none`.
Before empirical work under `none`, explicitly change stage or declare it
on a research child. Use Explore for a new pilot and follow the protocol for
a continuing study. For a change on one task, close the visit under its
grant, then append the new stage and reason. Each return opens a new visit.
A child needs its own authority. Never revive an expired grant or change
a frozen study silently. If a change conflicts with an approved protocol,
pause the affected step for the owner's review.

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
   and again just before access. Follow the program's separate-reader rules.
   A read list can narrow permission. It never overrides a hold.

## The unit check

For each dataset or unit a visit will read:

1. `record --address <dataset or source>` for its identity and its other
   identifiers, or its local identity on files only. List its aliases,
   overlapping samples and derived copies, asking the person for any the world
   does not hold.
2. `reservation-head --chain <chain>` on every world that governs these units,
   for every chain the program's rules govern, adding `--scope <proposition>`
   for each chain scoped to a proposition. Note the current assignment and the
   role of each unit and alias. The head lists assigned units only. A suspected
   alias the owner has not decided is in no assignment: read the policy note
   the assignment's `account` names, and earlier receipts, for one. A governing
   world that cannot be read leaves the holds unresolved: stop.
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

## Explore basis

Before freezing a Probe quantity and method or a Confirm analysis and
decision rule, show what an earlier Explore visit established. This applies
to inherited stages, replication of published results and Confirm with or
without a Probe. Check the basis before requesting review or approval,
again on every material change and immediately before access. A retrievable
reference in the pre-statement or handoff suffices.

1. **What was tried?** Cite the task, visit, batch log and preparation
   evidence. Give the data version, actual units, measurements or fields
   and transformations tried. A file-only visit or another task can supply
   this evidence. For work predating stage notes, cite original dated records
   showing equivalent permitted preparation, actual looks and limits.
   Never backdate a declaration.
2. **What transfers?** For each materially different data type explain
   how the observations support the measurement, preparation, unit of
   analysis and any cutoff that excludes observations. State differences
   and limits. A stage name, metadata, simulation or unexecuted workflow
   alone cannot show that preparation.
3. **What remains unseen?** Name separate test units. Resolve overlap,
   aliases and derived copies against exposure history and reservations.
   Units examined during curation cannot later be the independent sample.
   Never open the proposed independent units to prepare this handoff.
   Fix rules for them using comparable permitted data and allowed target
   metadata. Resolve doubts about independence or use other units.
   A repeated look stays exploratory.

If the basis is missing, irrelevant or unverifiable, stop the handoff.
Record what is missing and the intended destination. Start or return to
Explore on permitted material under its own authority. If none is available,
leave the freeze pending. Take protocol conflicts to the owner before
changing course. With one dataset, split by true unit before reading any
value or plan on new data for an independent test.

## The handoffs

Read the file for the stage being entered and follow it in order.

| Entering | File | The owner approves |
| --- | --- | --- |
| Explore | [explore.md](explore.md) | the exact read list and purpose on every route, through the grant on a shared world, and any release |
| Probe | [probe.md](probe.md) | the exact pre-statement and the data it spends, on every route |
| Confirm | [confirm.md](confirm.md) | the reviewed, sized handoff and the named use of the reserved units, on every route |

To fetch data files at any stage, follow [downloads.md](downloads.md) once the
approval covers them.

Every route ends with [grant.md](grant.md): the grant decision on a shared
world, the claim of each event, recovery of an interrupted claim, and the
closing receipt. [cases.md](cases.md) shows how to apply these rules at pickup,
during a visit and at handoff.

## Earlier looks

Enter missing earlier looks when first writing to a world, as exposure events
giving their origin and timing and marking unknowns explicitly; on a shared
world reuse existing events and claim any unclaimed ones. Finish this before
minting a pre-statement or a spec. Split a batch that straddles a pre-statement
or a spec: one event on each side. A late entry documents a look; it cannot
prove the original order across worlds or date an unrecorded read. A grant
recorded now covers only recording earlier work, never permission for it.

## Close

End every visit with the receipt in [grant.md](grant.md), then report the
addresses minted, what was not done and why, and each outstanding obligation
with its owner. Start no further stage unasked.
