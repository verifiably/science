# Research stages

Type: guide; document types 1. Choose a stage by what the next look should
accomplish. Apply these rules by hand. The `seed-question` skill carries a
Sketch visit. The `research-handoffs` skill carries
manual pickup, the handoff and grant templates, the closing receipt and worked cases.
Automatic lookup, guidance at task pickup and flow selection are pending.

| Stage | Question | What you can read | What you leave |
| --- | --- | --- | --- |
| [Sketch](#sketch) | Where should we start? | Catalogs, metadata, literature and world records, without reading measured values | A question and, optionally, a map of what bears on it |
| [Explore](#explore) | What can the data support? | Permitted data on an approved read list | Curated data, observations or leads, with an account of the work |
| [Probe](#probe) | How large and how precise is the estimate? | Unseen units approved for one descriptive look | An estimate and its observed precision |
| [Confirm](#confirm) | What would support or contradict this prediction? | Independent units reserved for the approved test | A verified run and an assessment under a calibrated rule |

**Shared worlds.** Before writing or looking, check that `project-claim` supports
[`--expected-revision`](commands.md#claiming-world-records). Stop if unavailable.
The owner's grant must cover each batch's exposure event and its guarded
project claim, including in Sketch. Within those bounds no separate batch
approval is needed. Files and disposable worlds keep the same rules for
data use, reservations and [exposure history](#keep-the-history-of-looks).

Any order works if you meet the destination's entry conditions. For example,
a noisy Probe can send a lead back to Explore. You can reuse those units
once the program opens them. A later independent test needs other units.
Record a dropped or shelved lead on its task.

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

## Before any look

**Check the actual units** before authorizing a read and again just before
access. Check the program's rules and current assignments (`reservation-head`),
including aliases, overlapping samples and derived copies. Resolve uncertain
coverage first. Open units can be untouched. Closing units again cannot
undo exposure. Follow the program's separate-reader rules at every stage.

**Protect existing reservations.** A read list can narrow access. If an
added alias names a sibling's reserved cohort, stop. Resolve the conflict
and revisit the sibling's handoff before spending its independence. The
owner must explicitly approve any use or release of reserved units, even
for work in files. Follow the program's release conditions.

- For exploration, record the successor assignment opening the units on
  the governing chain **before** access. Keep unaffected units protected.
- For Probe or Confirm, the units may stay reserved for their approved
  purpose during the read. Record the readout and write the successor
  when that use ends the reservation.

**Declare inputs truthfully.** Follow the
[six authoring rules](exposure-and-reservation.md#labels-model-outputs-and-prior-looks).
Literature, discussion and model knowledge can suggest leads. None supplies
evidence to `belief` on its own.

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

## Handoffs

Draft the handoff in files before seeking approval. Apply the
[grant and receipt rules](#permissions-and-receipts) to each visit.
Sketch and Explore require no independent review by default. Neither
contributes an assessment to `belief`.

### Sketch

For a new question, start by capturing it. Nothing needs freezing. Capture
alone can complete a Sketch. The `seed-question` skill carries the rest: a
small outline agreed in advance, then optional passes for a provisional
definition, the world, data catalogs, literature and a first action. One
bounded grant covers the visit on a shared world, and one receipt closes it.
Return later for a single uncertainty instead of repeating the map.

Record every look in its batch, titles and searches with no useful hits
included. Ordinary reading needs no separate reader. Follow the program's
rules on screening articles. If the program reserves data but says nothing
about articles on them, ask the owner once.

You can keep a neighbourhood pack of resources, open questions, practices
and pitfalls. In the `packs` checkout, `docs/neighbourhood-packs.md`
describes the pack conventions and shows how to make a first sketch
and deepen it on later visits.

Reserving data from metadata is optional and is the owner's decision. If
declining it, say why. Reservation criteria based on metadata determine
only which units to protect.
Close Sketch before choosing pilot eligibility rules or cutoffs. Start a
new pilot in Explore with its own read list. A map alone cannot supply
the [Explore basis](#explore-basis) for Probe or Confirm. Adopting a
standing question that already selects records changes the project's query,
so it takes a [guarded revision](commands.md#guarding-a-revision) at the
revision the owner approved.

### Explore

**Agree on the read list.** Name the purpose, datasets and units on the
task. Include only open data or closed, unreserved data the program permits
opening. The owner approves the exact list and digest on every route,
through the grant on a shared world. For each addition repeat the unit
checks, update the list and digest, obtain approval and any grant extension
before reading, recheck before access and log the addition in the next batch.

**Before comparing across datasets**, name the datasets and comparison on
that list. Show the owner the data cards and open issues. For packaged data,
the descriptions and relevant findings the owner may see serve as cards.
The owner judges readiness by approving the list. There is no minimum
dataset count. Curation alone can cover checking field meanings or duplicate
units across sources. Even with unchanged units, revise a curation-only list
and obtain approval before comparing outcomes.

With only one dataset, split by the true unit before reading values or
record that an independent test will need new data. For a split, follow
the [record trail](exposure-and-reservation.md#the-record-trail-of-a-look-and-a-test) for
two `derive` runs, an assignment and one `non-exposing` event.

**Look, clean and look again.** Explore needs no advance hypothesis,
analysis rule, quality threshold or stopping rule. Program controls still
bind, including any method fixed before a descriptive look. Iterate on
checks, plots, workflows and definitions in files. Explore structure within
and across datasets as approved, first without familiar labels where feasible.
Describe what changes when labels or models enter. Group looks by batch.
On a world keep useful products with `derive` and leads in notes.

**Curation can finish the task.** A short inspection records what was done
and what remains unknown. It needs no package. For reuse follow the datasets
project's package format in use, including provisional format 0. Keep tables,
field descriptions, provenance, characterization and findings with the package.
Separate observations, interpretations and advice. Public descriptions belong
in the datasets catalog, outside the package. Keep private logs and restricted
rows out. No lead or publication is required.

Keep the batch log and open questions with the program. Record each
exclusion and its reason there, even when no cutoff was used.
Link the release and relevant findings when available. Label weaknesses and
explain the consequences. Preserve sources and usable observations. For a
cutoff, record the distribution or defect behind it, affected units, reason
and weaker claim or other view still possible. Keep tentative choices
revisable. Enforce binding permissions and validity constraints immediately
and cite their source. A duplicate cannot count as another participant.

**Review the visit in its stage.** Name the visit and permitted work in the
brief. Check authority, reservations, inputs, exposure, processing, results,
exclusions and claims. Ask whether a proposed freeze belongs in Explore.
A changed exploratory definition or missing advance threshold alone is no
defect. Retain all required software, safety and program reviews.

### Probe

Check the [Explore basis](#explore-basis) before fixing the quantity or
method. Include it in the short pre-statement. Explain what you saw,
why this lead stands out and why you passed over each alternative. Specify the
quantity, method, permitted use and previously unseen closed or reserved
units. Explain why these units, what stays unseen afterwards and any
reservation and release terms. Check their [history](#keep-the-history-of-looks).

Get the owner's approval of the exact note and data use on every route.
For a material change before access, recheck the basis and units, revise
the pre-statement and renew approval before proceeding. Keep earlier records.
Record earlier looks first. Mint the pre-statement as a project `note`
before access. Recheck the basis and units immediately before reading.
Keep the analysis files. On readout, record the exposure,
open the units under the approved release terms with a successor where
assigned, and report the estimate, descriptive interval, standard errors
and effective sample sizes in a result note. Probe uses no calibrated
decision rule and writes no assessment. Its result remains a lead.

### Confirm

Check and cite the [Explore basis](#explore-basis) even after Probe,
before fixing the analysis or rule. Give the selection reasons,
alternatives and method.
State the prediction, what would count against it, which data remain
independent, known published results on those data and the proposed
reservation by unit and rule. Name any closed units still to be reserved.
Check their history before review and again immediately before access.

1. **Size the test.** Use observed precision from Probe. If Probe would
   consume the only independent sample for Confirm, skip Probe and record why.
   You may also skip it for another stated reason. Whenever you skip it,
   estimate noise from exploration and cohort metadata for **both sizing
   and calibration**. Explain assumptions, uncertainty and limits on
   transferring that estimate. Simulation alone cannot establish noise.
   Say whether the test can support the prediction or only contradict it.
   Declare a contradiction-only test explicitly. If it can do neither, stop.
2. **Get one independent review.** A second agent checks the handoff,
   draft spec, calibrated rule, calibration evidence and analysis code at
   a named commit. Verify fixes. Identify the final draft, workflow tree,
   entrypoint, targets, environment and calibration receipt by immutable
   references or digests. Retain the source and evidence for inspection.
3. **Approve and record before access.** The owner approves that exact
   revision and named use of the reserved units on every route. Reconcile
   prior looks. Record the reviewed handoff, identifiers, evidence locations
   and calibration result in the project. Establish or check the reservation.
   Mint `claim` and the approved `spec` in the handoff's corpus. Keep the
   run and readouts on that chain.
4. **Check and execute.** Recheck the basis and history immediately before
   access. Compare the spec and actual execution inputs to the approved
   identifiers. Stop on mismatch. Execute `run`,
   record each readout as seen, then `assess` and `verify`. Compare captured
   inputs to approved ones and include the comparison and record addresses
   in the receipt. Report discrepancies and exposure before proceeding.
   Replay alone cannot establish which code ran.

**Amendments before access.** A change to the prediction, estimator, margin,
rule, units, calibration or reviewed execution inputs needs a fresh check
of the Explore basis and an independent check of the change and its effects.
Verify fixes and get explicit owner
approval of the revised handoff. Record the new decision, identifiers,
evidence and grant bounds first. If the spec exists, that approval covers
minting its successor with `spec --supersedes` before access.

**After access**, preserve the original trail and log what was seen. Mark
a changed analysis on those units as post-look. A new independent Confirm
needs unseen units and a fresh handoff.

## Keep the history of looks

For each batch record who looked, when, the question, measured datasets
and actual units, search choices, candidate count and abandoned candidates.
On a world, write one `exposure-event` per batch. Follow the
[record trail](exposure-and-reservation.md#the-record-trail-of-a-look-and-a-test) for subjects,
units and evidence. Record each readout when seen and cite its run if one
exists. Split batches at a Probe pre-statement or Confirm spec boundary.

For files or work outside the lasting destination history, keep the same
account with the task, even for abandoned work. Before discarding a world,
save its events and evidence identifying inputs and order. For Confirm,
also retain the handoff, approvals, spec history, run and verification
records in their original order. A retained export can serve as the log.
Verify retention before disposing of the only copy.

Before Probe or Confirm, compare the destination exposure log and reservation
history with relevant task logs, sibling work, prior attempts and other
worlds. A disposable Probe still counts when a sibling selects the same
units. Resolve aliases and overlap. If history is missing or ambiguous,
choose other units or keep the result exploratory.

At the first write to the destination, supply missing earlier events with
their origin and timing. Mark unknowns explicitly. Reuse existing events
and claim unclaimed ones on a shared world. Complete this before minting
the pre-statement or spec. A late entry cannot prove the original order
across corpora or date an unrecorded read.

## Permissions and receipts

On a shared world, one bounded grant normally covers one visit on one task.
Record the owner's permission with `decide` in the selected project before
the first covered act, including the first look. Quote the owner. Identify
the project, question, task and stage entry. List permitted reads, write
kinds, limits and end condition. For missing inputs specify identity and
approved acquisition in the draft, then check held references before use.
Follow the usual [session and project selection rules](sessions.md#project-selection).

On a shared world the owner's approval of a Probe or Confirm handoff opens
the grant when it covers the work. The owner can approve recording and
executing the handoff together. List the stage's writes and every supporting
write needed, including the closing receipt.

For example, a file-only Explore can lead
straight to a shared-world Confirm. Before the scientific `claim` and
`spec`, the approved grant must cover holding or declaring missing inputs
and sources, recording and claiming earlier batches, writing the handoff
and making the first assignment for previously unassigned test units.
Earlier work needed its own authority. Recording it now cannot authorize
it retroactively.

For any split, include both derivations and the split event in the grant.
Name any initial or successor assignments, specific units and role changes.

**Claim each event.** On a shared world include references to the question
and pinned permission in the event's evidence. Recording it and adding its
address to the project query form one step with two durable writes. Check
the grant's project and world. Read the complete project query and uid
together with `record`. If no clause containing only one `addresses` predicate
lists the event, use the grant project's unpinned address and that uid.

```sh
science project-claim --target "$project" --address "$event" --expected-revision "$uid"
```

Permission covers only this addition. Verify membership and every earlier
clause including multiplicity after a write. Require the event in
`exposure-log --claimed --project "$project"` at the same revision. Read
every page of both records and listings. On failed verification report both
results, mark the claim outstanding with an owner and stop. This procedure
is distinct from the scientific `claim` before a spec.

**Resume an interrupted claim.** Report conflicts. Reconcile uncertainty
through [session replay and recovery](sessions.md#replay-partial-effects-and-paging).
Check remaining authority, world and selected project. Match the original
event in `exposure-log` and `record` by question, pinned permission and
batch account. Stop on ambiguity. Another project’s claim cannot satisfy
the grant. Verify an existing claim without writing. On a cold resume
there is no earlier query to compare. If the grant project's claimed log
and full query differ in revision, reread both once. Stop on unresolved
disagreement. If both show absence at one revision, check the complete
query again with its uid. Only if still missing and authorized, make one
guarded attempt with a new invocation id. A second refusal ends recovery.
Never remint the event. Record the event, project revision and outcome
in the receipt. Count only a verified recovery write as repaired.

**Close the visit.** Write an outcome `note` linking the grant and amendments
to the addresses returned, including repaired claims. List outstanding
obligations and their owners. The grant ends at its stated limit, a stage
change or task closure, whichever comes first. Returning never revives it.
Get new authority before exceeding bounds or repairing unfinished work after
expiry. Write permission alone cannot approve a release or scientific change.

Files and disposable worlds need no shared-world grant. Record owner decisions
on Explore read lists, Probe, Confirm, amendments and releases on the task
with the owner's words and the draft digest. Changing a kept world's
reservation still needs authority and a write there. A formal test
on any world needs its ordered records and evidence.

On a file-only visit, copying held datasets out of a shared world with
`export-run` or `export-dataset` is file acquisition: it writes nothing
to that world and needs no shared-world grant. Before the export,
[check the actual units](#before-any-look) and get the owner's approval
of the Sketch outline or Explore read list that names each export. Then
enter each export in the task's batch account. The stage's limits still
bind what is read from the copy: Sketch reads no measured values.

## Reading the result

The tracker records process. The world holds permissions, receipts and
scientific evidence. A stage confers no grade. Today `belief` uses admitted
assessments under the reader's policy. Read `exposure-log` and the reservation
history alongside it. The evidence standing labels planned for `belief` and
`record` (sci-04bc99), including `after recorded exposure`, `order not established`
and `overlap not established`, are pending. Absence of a recorded look cannot
prove independence.
