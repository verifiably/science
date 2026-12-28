# Entering Confirm

A Confirm tests a prediction for support or contradiction on reserved,
independent units under an approved rule, then verifies the run. Its handoff is
sized, independently reviewed, approved by the owner on every route, and pins
the exact inputs the run must use.

On files only, stop at the approved draft because
the handoff note, `claim`, `spec` and the run chain need a world.
On a shared world check the guarded claim route before opening the grant.

## The handoff

    Confirm handoff: <the prediction in a few words>
    Revision: <n>
    Question: <the wording, or coord:<question>@<revision>>
    Task: <task>
    World: <shared or disposable world, and its project>
    Explore basis: <task, visit, batch log and preparation evidence or their
      retrievable reference. Give data version, units, measurements and
      transformations tried. For each data type justify preparation, unit
      of analysis and cutoffs. State differences and limits of transfer.
      Identify separate unseen units and checks for overlap and reservations.>
    What was seen: <the lead and the batches it came from>
    Why it stands out: <...>
    Alternatives: <each other thing seen, and why it was not followed>
    Method: <the analysis, as the draft spec states it>
    Prediction: <...>
    Counts against it: <the result that would contradict it>
    Independent data: <each unit: address, units, role, assignment address,
      history checked and its result>
    Published results on those data: <known results, or none known after
      <what was searched>>
    Reservation: <by unit and rule: the current assignment address; or the
      closed units to reserve before the spec, under rule <name> <version>>
    Sizing:
      Noise from: <the Probe result note's address; or: fallback, because
        Probe was skipped: <reason>; exploration batches <...> and cohort
        metadata <...>>
      Assumptions and uncertainty: <...>
      Limits of transfer: <why the noise estimate may not hold on the test units>
      The test can: <support the prediction | only contradict it
        (contradiction-only) >
    Calibration: <the rule, its calibration evidence, and the same noise source
      as the sizing>
    Review: <reviewer, the commit reviewed, findings and verified fixes>
    Pins:
      Draft spec: sha256 <digest>
      Workflow tree: <commit and tree>
      Entrypoint: <...>
      Targets: <...>
      Environment: <the workflow environment and its lock digest>
      Calibration receipt: sha256 <digest>
      Kept at: <where the source and evidence stay available for inspection>
    Use of reserved units: <exactly what the run reads and what it ends>

## Steps

1. **Check the units.** Check the Explore basis in [SKILL.md](SKILL.md#explore-basis)
   before fixing the analysis or decision rule, even after Probe or for a
   replication. Run the unit check from the skill on every test unit
   and its aliases before review. Name any closed units still to be reserved.
2. **Size the test.** Use the Probe's observed precision. The Probe must be
   skipped when it would spend the only independent sample, and may be skipped
   for another stated reason; record why either way. When it is skipped,
   estimate the noise from exploration and cohort metadata for both
   the sizing and the calibration, and state the assumptions, the uncertainty
   and the limits of transferring that estimate. A simulation alone cannot
   supply the noise estimate. State whether the test can support the
   prediction or can only contradict it, and declare a contradiction-only test
   as such. If it can do neither, stop and do not run it.
3. **Review the analysis.** One independent agent checks the handoff, the draft
   spec, the calibrated rule, the calibration evidence and the analysis code at
   a named commit. Verify each fix. Fill the pins with immutable references or
   digests of the final draft and inputs.
4. **Approve.** Show the owner the whole handoff and its digest. Their words
   approve that revision and the named use of the reserved units.
5. `decide` records the Confirm grant on a shared world (`grant.md`), naming
   the handoff digest, the pins and every write below. Off a shared world,
   record the approval on the task.
6. `acquire-import`, `acquire-seal`, `dataset` or `fetch` holds the bytes of
   each input the handoff binds by identity that the world does not hold yet,
   and `source` records a missing source. `dataset-declare` records pins and
   holds no bytes, so a declared input still needs `fetch` before `run` can
   stage it. Check each held reference's identity against its pin, and that
   its bytes are held, before use. Download files for `acquire-seal` by
   [downloads.md](downloads.md), without exporting them.
7. `exposure-event` enters each earlier look not yet in the world, and its
   claim follows on a shared world.
8. `note --name "Confirm handoff: <the prediction>"` records the reviewed
   handoff with its pins and the calibration result in the project.
9. `reservation-assignment` reserves the test units under the named rule, or
   `reservation-head` confirms the reservation the handoff names.
10. `claim` and then `spec` mint the prediction and the approved spec in the
    handoff's corpus, before any test read, minting the spec from the
    authoring input whose digest the handoff pins.
11. `reservation-head` and `exposure-log` once more, immediately before access.
    Recheck the Explore basis and independence. Stop if either fails.
    Compare the minted spec and the actual execution inputs (code, entrypoint,
    targets, environment, dataset) with the pins. Stop on any mismatch.
12. `run` executes the approved spec. `exposure-event` records each readout as
    it is seen, citing the run.
13. `assess` and then `verify`, on the same chain.
14. `reservation-assignment` writes the successor where the program's rule
    says the readout ends the reservation.

## The execution comparison

The receipt in `grant.md` carries this table. Report any discrepancy and any
exposure before proceeding. A replay alone cannot show that the run used the
reviewed code.

    | Input | Approved (pin) | Captured (run record) | Match |
    | Spec | <digest> | <spec address> | yes / no |
    | Workflow tree | ... | ... | ... |
    | Entrypoint | ... | ... | ... |
    | Targets | ... | ... | ... |
    | Environment | ... | ... | ... |
    | Dataset | ... | ... | ... |

## Amendments

The grant covers executing the approved handoff only. Before test access, a
change to the prediction, estimator, margin, rule, units, calibration or any
pinned input follows these steps.

1. For any material change, recheck the Explore basis and units before
   review. Get an independent check of the change and its effects, with
   verified fixes.
2. A revised handoff with refreshed pins, its revision number raised, and the
   owner's explicit approval of that revision.
3. `decide` recording the revised decision, pins, evidence and grant bounds,
   before any further write. Off a shared world, record it on the task
   instead, as `grant.md` shows.
4. `spec --supersedes <spec>` minting the approved successor before access,
   when a spec already exists. The approval covers that write.

After access, preserve the original records and log what was seen. A changed
analysis of the same units is post-look and is labelled so. A new independent
Confirm needs unseen units and a fresh handoff.
