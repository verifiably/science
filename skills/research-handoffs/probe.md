# Entering Probe

A Probe takes a first independent look at a lead and reports how large and how
precise the estimate is. It spends previously unseen units, closed or reserved
before entry, for one descriptive look. It has no calibrated decision rule,
writes no assessment, and its result stays a lead. The owner approves the exact
pre-statement and the data it spends on every route.

On files only, stop at the approved draft because
the pre-statement must be minted as a project note before access.
On a shared world check the guarded claim route before opening the grant.

## The pre-statement

    Probe pre-statement: <the lead in a few words>
    Question: <the wording, or coord:<question>@<revision>>
    Task: <task>
    World: <shared or disposable world, and its project>
    Explore basis: <task, visit, batch log and preparation evidence or their
      retrievable reference. Give data version, units, measurements and
      transformations tried. For each data type justify preparation, unit
      of analysis and cutoffs. State differences and limits of transfer.
      Identify separate unseen units and checks for overlap and reservations.>
    What was seen: <the lead, and the batches it came from by event address or
      task log entry>
    Why it stands out: <...>
    Alternatives: <each other thing seen, and why it was not followed>
    Quantity: <what the probe reads out, with its units>
    Method: <the estimator and its descriptive interval; precision reported as
      standard errors and effective sample sizes>
    Units to spend: <each unit: address, units, current role, assignment
      address, time checked>
    Why these units: <...>
    Unseen afterwards: <what stays unseen for a later independent test>
    Reservation terms: <the approved reserved use, and the successor written at
      readout under rule <name> <version>; or: none, the units are closed and
      unreserved>
    History: <exposure-log and task logs checked, siblings and other worlds
      included, and what they show>
    Permitted use: one descriptive estimate. No decision rule, no assessment.

Do not list units whose program rules forbid this use.

## Steps

1. Check the Explore basis in [SKILL.md](SKILL.md#explore-basis) before fixing
   the quantity or method, even for replication. Run the unit check from the
   skill on every unit to spend and its aliases.
   Any overlap with an earlier look, on any task or world, is resolved before
   the units are called unseen.
2. Write the pre-statement, compute its digest with `sha256sum`, and show the
   owner the whole text and the digest. Their words are the approval of that
   exact note and that use of the data. For any material change before
   access, stop and recheck the Explore basis and units. Revise the draft,
   get fresh approval and record it and the revised pre-statement before
   access, preserving earlier records.
3. `decide` records the grant on a shared world (`grant.md`), naming the
   pre-statement's digest, the units it spends and the release terms. Off a
   shared world, record the approval on the task instead.
4. `exposure-event` enters each earlier look not yet in the world, and its
   claim follows on a shared world, before the pre-statement is minted.
5. `note --name "Probe pre-statement: <the lead>"` mints the approved text
   verbatim in the selected project, before any access.
6. `reservation-head` and `exposure-log` once more, immediately before
   access. Recheck the Explore basis against the approved draft. Stop if
   it no longer holds. Stop on changes to roles or history since step 1
   other than by this visit's own writes in step 4.
7. Read the units and compute the estimate in the analysis files, which are
   kept.
8. `exposure-event` records the readout as an exposing look at the units read,
   when it is seen.
9. `reservation-assignment` writes the successor that opens the units under
   the approved release terms, where an assignment governs them.
10. `note --name "Probe result: <the lead>"` reports the estimate, its
    descriptive interval, the standard errors and the effective sample sizes,
    citing the pre-statement and the readout event.

Close the visit with the receipt in `grant.md`.

## What follows

The observed precision sizes a later Confirm. The spent units are exposed: once
the program opens them, Explore may reuse them, but a later independent test
needs other units. A noisy result can send the lead back to Explore. Sizing from
a Probe is itself a look at independent data and uses it up for this lead.
