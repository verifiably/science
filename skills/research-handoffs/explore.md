# Entering Explore

Explore iterates on workflows, quality checks, plots and comparisons, and leaves
leads. Its handoff is a read list: the data this visit may read. Nothing else is
fixed, and any candidate definition may change. Explore needs no independent
review and contributes nothing to `belief`.

## The read list

Write it as a file, compute its digest with `sha256sum`, and show the person the
whole text and the digest.

    Read list: Explore visit, <task>
    Question: <the wording, or coord:<question>@<revision>>
    World: <world, or files only>
    Datasets and units:
      - <address or name>; units <the units read>; role <open, or closed and
        unreserved with the program's permission to open it>; checked <chain,
        assignment address, UTC time>
    Aliases: <for each entry: other identifiers, overlapping samples and
      derived copies found, and their roles>
    Left alone: <reserved or closed data near this question that this visit
      will not read>
    Independence: <data kept closed for a later independent look; or a split of
      <dataset> by <true unit>; or: an independent test will need new data>
    Batches: one account per batch, kept <as exposure events | with the task>

Only open data, or closed data that is unreserved and that the program permits
opening, goes on the list. Leaving the choice of what stays independent until a
later handoff is allowed; spending data early for no reason is not.

## Steps

1. Run the unit check from the skill on every entry and alias. A reserved unit
   cannot be listed; its release is the owner's separate decision under the
   program's rule, and its successor assignment is recorded before access.
2. Write the read list and its digest, and show them to the person.
3. On a shared world, draft the grant in `grant.md` with this read list as its
   reads, and record it with `decide` once the owner approves. Off a shared
   world, record the approval on the task. Either way write the read list on
   the task.
4. `derive` twice, when only one dataset exists and a test on it is foreseen,
   to split it before any value is read: each run transforms the measurements
   and reads only the unit key. Then `reservation-assignment` with one group
   `open` and one `reserved` naming the two datasets, then one
   `exposure-event` with effect `non-exposing` whose evidence cites both runs.
   The grant names both derivations, the assignment and the event. On files
   only, the split's runs, assignment and event need a world: make them on
   the world whose reservation the program honours, under its own authority
   (a grant on a shared world), before any value is read. If no split is
   made, record on the task that an independent test will need new data.
5. `reservation-head` and `exposure-log` once more on every entry and alias,
   immediately before access. Stop if a role or the history changed since
   step 1, other than by this visit's own writes in step 4; the read waits
   until the change is settled as in step 1.
6. Look, in batches. Keep useful products with `derive` and leads in notes.
   Try looking before applying familiar labels, then bring in community models
   where they help.
7. `exposure-event` for each batch on a world, then its claim under
   `grant.md`. Under the interim restriction the owner approves each batch's
   event and claim together, before the event is written. In files, append
   the batch account to the task.

## Adding to the list

Before reading an added dataset, run the unit check on it and its aliases,
update the read list (a new digest), and get any extension of permission the
grant needs: an addition outside the grant's reads is new authority. Repeat
the recheck of step 5 immediately before its first read, and include the
addition in the next batch. If the addition names a cohort another task
holds reserved, under any alias, stop: no read until the conflict, the release,
the successor assignment and the read permission are settled, and the other
task's handoff is revisited.

## Leaving

A lead that stands out goes to Probe or Confirm through its handoff. A dropped
or shelved lead is recorded on the task. Close the visit with the receipt in
`grant.md`.
