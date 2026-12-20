# Research stages

Type: guide; document types 1. Choose a stage by what the next look should
accomplish. Apply these rules by hand. The `seed-question` skill carries a
Sketch visit. The `research-handoffs` skill carries
the handoff and grant templates, the closing receipt and six worked cases.
Automatic lookup, guidance at task pickup and flow selection are pending.

| Stage | Question | What you can read | What you leave |
| --- | --- | --- | --- |
| [Sketch](#sketch) | Where should we start? | Catalogs, metadata, literature and world records, without reading measured values | A question and, optionally, a map of what bears on it |
| [Explore](#explore) | What stands out? | Permitted data on a named read list | Leads and an account of the search |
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

Use a stamped tracker note of the exact form `research stage: <name> — <reason>`.
The names are `Sketch`, `Explore`, `Probe`, `Confirm` and `none`. Give the reason
for the choice or its source. Use the last such note in record order on each
task you consult.

At first pickup, before stage work, take the first applicable source.

1. Use the task's own declaration.
2. Walk up the parent chain to the nearest ancestor with a declaration.
   An explicit `none` stops the search, including on the task itself.
3. Use the optional line `Default research stage: <name>.` in the workspace
   root's `AGENTS.md`. The owner sets this default for new research.
4. With no source, use `none` and continue current practice.

If the task has no declaration, stamp the resolved value once, even for
`none`. Identify the ancestor and note, the project line and revision, or
the absence of a source in the reason. For a tool-only task in a research
workspace, opt out even under a research goal with
`research stage: none — tooling only`. Unrelated projects need no notes.
For mixed software and research work, also follow the checkout's code
maturity rules.

Resume from the task's own note. Suppose a child inherits Explore and pauses.
If its parent changes to Confirm, the child still resumes in Explore.
A new sibling inherits Confirm
unless it declares otherwise. Moving the child or changing the project
default leaves its stage intact. To change stages, close the visit under
its grant, then append a reasoned declaration or start a new task. Each
return is a new visit. Even an inherited Confirm still needs a handoff and
permission.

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
about articles on them, ask the owner once. You can
keep a neighbourhood pack of resources, open questions, practices and
pitfalls.

Reserving data from metadata is optional and is the owner's decision. If
declining it, say why. Explore names its own read list on entry. Adopting a
standing question that already selects records changes the project's query,
so it takes a [guarded revision](commands.md#guarding-a-revision) at the
revision the owner approved.

### Explore

Name datasets or units on the task and in any shared-world grant. Include
only open data or closed, unreserved data the program permits opening.
Leave everything else alone. For each addition repeat the unit checks,
update the list, obtain any needed extension before reading and include
the addition in the next batch.

With only one dataset, split by the true unit before reading values or
record that an independent test will need new data. For a split, follow
the [record trail](exposure-and-reservation.md#the-record-trail-of-a-look-and-a-test) for
two `derive` runs, an assignment and one `non-exposing` event.

Iterate on quality checks, plots, workflows, comparisons and candidate
definitions in files. Try looking before applying familiar labels, then
bring in community models as useful. Keep useful products with `derive`
and record leads in notes. Group exploratory looks by batch.

### Probe

Write a short pre-statement. Explain what you saw, why this lead stands
out, what alternatives you saw and why you passed over each. Specify the
quantity, method, permitted use and previously unseen closed or reserved
units. Explain why these units, what stays unseen afterwards and any
reservation and release terms. Check their [history](#keep-the-history-of-looks).

Get the owner's approval of the exact note and data use on every route.
Record earlier looks first. Mint the pre-statement as a project `note`
before access. Keep the analysis files. On readout, record the exposure,
open the units under the approved release terms with a successor where
assigned, and report the estimate, descriptive interval, standard errors
and effective sample sizes in a result note. Probe uses no calibrated
decision rule and writes no assessment. Its result remains a lead.

### Confirm

Start with the same selection reasons, alternatives and method as Probe.
State the prediction, what would count against it, which data remain
independent, known published results on those data and the proposed
reservation by unit and rule. Name any closed units still to be reserved.
Check their history before review and again immediately before access.

1. **Size the test.** Use observed precision from Probe. If Probe would
   consume the only independent sample for Confirm, skip Probe and record why.
   Whenever you skip it, estimate noise from exploration and cohort
   metadata for **both sizing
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
4. **Check and execute.** Compare the spec and actual execution inputs to
   the approved identifiers before access. Stop on mismatch. Execute `run`,
   record each readout as seen, then `assess` and `verify`. Compare captured
   inputs to approved ones and include the comparison and record addresses
   in the receipt. Report discrepancies and exposure before proceeding.
   Replay alone cannot establish which code ran.

**Amendments before access.** A change to the prediction, estimator, margin,
rule, units, calibration or reviewed execution inputs needs an independent
check of the change and its effects. Verify fixes and get explicit owner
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
on Probe, Confirm, amendments and releases on the task. Changing a kept
world's reservation still needs authority and a write there. A formal test
on any world needs its ordered records and evidence.

## Reading the result

The tracker records process. The world holds permissions, receipts and
scientific evidence. A stage confers no grade. Today `belief` uses admitted
assessments under the reader's policy. Read `exposure-log` and the reservation
history alongside it. The evidence standing labels planned for `belief` and
`record` (sci-04bc99), including `after recorded exposure`, `order not established`
and `overlap not established`, are pending. Absence of a recorded look cannot
prove independence.
