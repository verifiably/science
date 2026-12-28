# Entering Explore

Use an approved read list to inspect, curate or compare data. Explore
requires no advance hypothesis, analysis rule, quality threshold or stopping
rule. Keep all standing program controls, including any required method.
Explore adds no routine independent review or assessment for `belief`.

## The read list

Write it as a file, compute its digest with `sha256sum`, and show the person the
whole text and the digest.

    Read list: Explore visit, <task>
    Question: <the wording, or coord:<question>@<revision>>
    World: <world, or files only>
    Purpose: <inspection, curation or analysis, including any datasets to compare
      and the intended comparison>
    Evidence for comparison: <data cards and unresolved issues, or no comparison>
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
2. Show the owner the list and digest. For a cross-dataset comparison
   include the data cards and open issues. Use package descriptions and
   relevant findings the owner may see as cards when available. The owner
   judges whether enough datasets are understood by approving that list.
   There is no fixed minimum.
3. Obtain the owner's approval of the exact list and purpose on every route.
   On a shared world, do this through the grant in `grant.md`, recording it
   with `decide`. Elsewhere record the decision on the task. Keep the list
   and digest on the task either way. Then fetch any listed files you do not
   have by [downloads.md](downloads.md).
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
6. Look, log, clean and look again in batches. Alternate curation and
   approved comparisons as needed. Explore structure within and across
   datasets without familiar labels first where feasible. Describe what
   changes when labels or models enter. On a world keep useful products
   with `derive` and leads in notes.
7. `exposure-event` for each batch on a world. On a shared world, claim
   and verify it under the grant as described in `grant.md`. In files,
   append the batch account to the task.

## Adding to the list

Before reading an added dataset, run the unit check on it and its aliases,
update the list and digest, and repeat steps 2 and 3 for the changed list.
Obtain any needed grant extension before proceeding. Repeat
the recheck of step 5 immediately before its first read, and include the
addition in the next batch. If the addition names a cohort another task
holds reserved, under any alias, stop: no read until the conflict, the release,
the successor assignment and the read permission are settled, and the other
task's handoff is revisited.

A list approved for curation alone can cover checking definitions or
duplicates across sources. To compare across datasets, even if the units
stay the same, revise the purpose and digest first. Repeat steps 2 and 3
for the owner's approval and extend the grant as needed. Recheck before
the comparison. Never infer approval from the size of a curation list.

## Curation

A brief inspection needs no package. Record what you did and what remains
unknown. For reuse follow the datasets project's package format in use,
including provisional format 0. Use its tables, field descriptions,
provenance, characterization and findings. Separate observations,
interpretations and advice. The public description belongs in the datasets
catalog outside the package. Keep private logs and restricted rows out.

In the program's batch account keep the units seen, processing, searches
and alternatives tried or abandoned. Link the package release and relevant
findings when available. Record open questions and each exclusion and its
reason, even when no cutoff was used.

Label a weakness and explain what it limits. Preserve the source
and usable observations. For a cutoff give the observed distribution or
defect behind it, affected units, reason and weaker claim or alternative
view still possible. Keep provisional choices revisable. Apply binding
permissions and validity rules immediately, citing their source.

Name the visit and permitted work in any review brief. Check permissions,
reservations, inputs, exposure and processing history, results, exclusions
and claims. Question whether a freeze belongs here. A changed exploratory
definition or absent preset threshold alone is no defect. Keep required
software, safety and program reviews.

## Leaving

Curation may finish the task without a lead or publication. A lead can go
to Probe or Confirm through its handoff. A dropped
or shelved lead is recorded on the task. Close the visit with the receipt in
`grant.md`.
