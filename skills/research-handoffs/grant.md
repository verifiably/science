# Grants and receipts

On a shared world one bounded grant normally covers one visit to one stage on
one task. It is a `decide` in the selected project recording the owner's
permission, before the first act it covers, the first look included. Draft the
handoff first; the grant names it by digest.

## The grant

Record it with `decide --name "Grant: <Stage> visit, <task>"` and this body.

    Focus: <coord:<question>@<revision>, or the question's wording>

    World: <world>
    Project: <name> <pinned project address>
    Task: <task>
    Stage entry: <Stage>, entered <UTC time, read from the clock>
    Not retrospective: recorded before the first act it covers.

    The owner, on <date, read from the clock>, in these words:
    "<their approval, verbatim>"

    Handoff: sha256 <digest> (<Sketch outline | read list | pre-statement |
      Confirm handoff revision <n>>). The file is kept at <location>.
    Reads: <purpose, datasets and units, exactly as the handoff names them>
    Inputs to hold: <identity and approved acquisition of each input not yet
      held; or none>
    Writes: <each write kind it covers, with its count or bound>
    Limits: <counts, time, compute or spend>
    Ends: at <the stated limit>, a change of stage or the task's closing,
      whichever comes first.

    It covers no other read or write. It releases no reserved unit beyond
    those named and cannot authorize a scientific amendment.

When the visit records looks made earlier, add after `Ends`: `Earlier work:
<what, and when>, done under its own authority; this grant covers recording
it only.` A repair's line ends `this grant covers its claim and the receipt
only`. A grant never gives permission retroactively. Keep the `pinned:`
address the command prints: events cite it. A later visit to the same stage
on one task adds `, visit <n>`, counting from 2, to the grant's name and to
the receipt's, so the listings tell them apart.

## What a grant covers

Beyond the stage's own writes (Sketch's sources and exposure events; Explore's exposure events, products and lead
notes; Probe's pre-statement, readout and result note; Confirm's handoff
note, `claim`, `spec`, `run`, readouts, `assess` and `verify`), name each of
these the work needs:

- acquiring or fetching the bytes of inputs, and declaring datasets and
  sources; recording earlier looks; writing handoff notes;
- for a split, both `derive` runs and the `non-exposing` event;
- each initial or successor `reservation-assignment`, naming the specific
  units and the change of role;
- each exposure event's claim in the project's query, below;
- the closing receipt.

Work beyond the named reads, writes, limits or end needs new authority first.
For example, a file-only Explore going straight to a shared-world Confirm on
previously unassigned units uses its Confirm grant to hold missing inputs,
record and claim the earlier batches, write the handoff and reserve the test
units; only then come `claim`, `spec` and the test.

## Claim each event

On a shared world an exposure event and its claim in the project's query are
one step with two durable writes. The claim is a query clause naming the
event; it is distinct from the scientific `claim` before a spec, and it gives
no general permission to edit the query. Before step 1, the grant must cover
both the event and that narrow addition. Check the remaining limits and
the guarded claim route. Every step works on the grant's
project, by its unpinned address, never on whatever happens to be selected:
before the first write, `project-show` must show the grant's project and the
`world:` line `views` prints must name the grant's world. If either differs,
stop and ask the person to select the grant's project with `project-select`.

1. `exposure-event` records the batch, with references to the question and to
   the pinned grant in its evidence.
2. `record --address <project>` gives the current query and its `uid:` in
   one read. Follow every continuation to get the full query. Stop if
   incomplete. Check this query even if the log just showed the claim
   missing. Look for a clause whose only predicate is `addresses` and whose
   list contains the event, even alongside other addresses. If present,
   skip step 3 and verify the existing claim in step 4. Otherwise
   `project-claim` keeps every clause unchanged and adds one clause
   containing just the event's address.
3. `project-claim --target <project> --address <event address> --expected-revision <uid from step 2>`.
   Use the grant project's unpinned address. Empty success means already
   claimed at the read and supplies no revision. Always verify in step 4.
   On `stale-revision`, report the refusal and follow “Resume an interrupted claim”
   below. Never reuse the stale query, drop the guard or try `--repair`.
4. `record --address <project>` must show the claim and every clause from
   step 2, including duplicate clauses. Check that `exposure-log --claimed --project <grant project>`
   lists the event, under a summary whose one `claimed by` row names the
   grant's project at that same revision. The row covers the whole listing;
   an event has none of its own. Follow all pages. If either check fails, report both
   results, mark the claim outstanding with an owner and stop. Keep a
   committed revision even if verification fails. On success, put the event
   address, verified project revision and outcome in the receipt.

## Resume an interrupted claim

First reconcile uncertain outcomes. In the original session replay the
same invocation id with identical inputs to recover a closed result.
An open id or failed close can hide a committed act. Inspect the session
evidence and records, stop using a terminal session and never assume rollback.
A different session has a new id space. Resolve ambiguity before proceeding.

When an event landed but its claim did not, the resumer may be someone
other than the person who recorded the event.

1. Check the grant: its limit, the stage and the task are still current, and
   `project-show` shows the grant's project, and the `world:` line `views`
   prints names the grant's world. If the grant has ended, stop; the repair
   needs new authority. If another project or world is selected, stop and ask
   the person to select the grant's project.
2. `exposure-log` lists candidate events. `record --address <event>` reads
   each candidate's facet; match the question and the pinned grant in its
   evidence, and the batch account. Stop if the original event cannot be
   identified uniquely. Follow every page of the log and records.
3. `exposure-log --claimed --project <grant project>` shows whether the
   grant's project already claims it. A claim by any other project does
   not count. Follow all pages before taking absence as unclaimed. Compare
   both reads even when the listing is empty. Verify an existing claim
   without writing. `record --address <project>`,
   with every continuation followed, must give a complete query. Look for
   a clause whose only predicate is `addresses` and whose list contains the
   event. The listing's summary has one `claimed by` row, for every event
   listed: it must name the grant's project at that same revision. A cold
   resume has no earlier query to compare
   the other clauses with. If the revisions differ, the query moved between
   the reads. Read both again once. When
   both show the claim at one revision it is `already claimed`. When both
   show it absent, go to step 4 only at one matching revision. Otherwise
   report both results, mark it `outstanding` with an owner and stop.
4. If missing, check that the grant covers the repair. Follow steps 2 to 4
   of “Claim each event” once. Use the fresh query to check again for the
   claim. Only if still missing, run `project-claim` with its uid and a new
   invocation id. A second refusal ends recovery. Never mint the event again.
5. Name the event and verified project revision in the receipt. Record
   `already claimed` when verified without a write, `repaired` only after a verified recovery write, and
   `outstanding` with an owner for any unresolved claim.

## Close the visit

Close with `note --name "Visit closed: <Stage>, <task>"` and this body, in the
grant's project: check `project-show` first, as for a claim.

    Grant: <pinned grant address>
    Amendments: <pinned addresses of revised decisions, or none>
    Ended by: <the stated limit | a change of stage | the task's closing | the
      repair is done | interrupted after <UTC time of its last record>; closed
      by this receipt>
    Records:
      - <address> <kind>: <what it is>; claimed: yes | already claimed | repaired | outstanding | n/a
        Verified project: <coord:<root>@<revision> from the matching reads for a verified event, otherwise n/a>
    Execution comparison: <the table in `confirm.md`, for a Confirm;
      otherwise n/a>
    Discrepancies and exposures reported: <...>
    Outstanding: <each obligation, with its owner; or none>

A grant ends at its stated limit, a change of stage or the task's closing,
whichever comes first, and a return to the stage never revives it. Leave an
unfinished obligation for a separately authorized repair. A receipt that
closes an interrupted visit together with its repair gives `Grant` and `Ended
by` once for each. Write permission alone cannot approve a release or a
scientific change.

## Off a shared world

Files and disposable worlds need no shared-world grant. Copying held datasets
out of a shared world for files-only work needs no shared-world grant either,
under the limits in `SKILL.md` ("Which world"). Record each owner decision on
the task, including approval of an Explore read list and its purpose. Use the
digest of the exact draft the owner saw.

    research decision: <Explore read list | Probe | Confirm | amendment | release> —
    the owner, <date>: "<their words>"; draft sha256 <digest>; route <files | disposable
    world <name>>

Close with the same receipt, as a `note` on a disposable world or on the task
for files. A change to a kept world's reservation still needs authority and a
write on that world. A formal test on any world keeps its ordered records and
evidence.
