# Evidence modes, exposure and reservation

Type: guide; document types 1. For scientists and agents declaring what an input is,
recording looks at data and holding data back for a later test.
[Research stages](research-stages.md) says which looks and handoffs a stage allows,
[using science](guide.md) covers the analysis commands themselves, and
[commands](commands.md) specifies the payloads and fields.

## Labels, model outputs and prior looks

Under empirical standing a belief rests on observations: measured values that their
author declared as such. A label (an annotation, a class assignment, a cell-type call)
is someone's reading of the data, and a model's output is a computation on it. Neither
is an observation, and only what the author declares keeps them apart: no command
inspects contents, and none claims to. The kernel admits two declarations that go
against the rule. A label file declared as an observation, held with a locator or
accepted by `acquire-import` or `acquire-seal`, and then observed with mode
`observation`, is admitted. So is a model output that `derive` produced and a spec
observes with mode `observation`, because a derived dataset inherits the standing of the
dataset it transforms. The six rules below are met by truthful authoring. Each is stated
in the prompt of the command that takes the flag; the reasons are here.

| Rule | At | What the kernel does |
| --- | --- | --- |
| 1. Hold a label file without the observation declaration: no `--locator`. | `dataset`, `dataset-declare` | Without the declaration, `assess` refuses an assessment whose spec observes the dataset; as a `reads` input the dataset is admitted. |
| 2. An input that supplies class membership enters a spec as `--reads REF=annotation`, never as the observed `--dataset`. | `spec` | `spec` accepts either. `assess` refuses declared labels observed as `annotation` and admits them observed as `observation`. |
| 3. A model's numerical output enters a spec as `--reads REF=derivation` when it was computed from data, or `REF=simulation` when it was generated from a model without data, never as the observed dataset with mode `observation`. | `spec`, `derive` | A `derive` output inherits its source's standing, so `assess` admits it observed as `observation` and refuses it observed as `derivation` or `simulation`. |
| 4. Split a file that mixes measured values and labels into two datasets before a spec cites either. | `dataset`, `derive` | A dataset carries the declaration for all of its bytes or for none. |
| 5. When labels decide which units enter an analysis or how they are grouped, `--assumptions` says so, and says where the labels came from. | `spec` | Nothing; the assumptions prose is part of the spec's identity. |
| 6. Record every look at a spec's own data with `exposure-event` before the spec is minted. On a shared world, [claim the event](#showing-reservation-evidence-in-the-programs-repository) too. | `spec`, `exposure-event` | Nothing; the order of the event and the spec on the corpus chain records which came first. |

The mode follows the role an input plays, not what produced it. An input that tells
the analysis which class a unit belongs to, or which units to select or group, is read
as `annotation`, whether a curator wrote it or a clustering run computed it. An input
used as a quantity (a fitted score, a predicted value, an embedding coordinate, an
estimated parameter) is read as `derivation`, or as `simulation` when no data went into
it. A cluster assignment that `derive` produced and the analysis uses to group units is
therefore an `annotation`, with its origin named under rule 5; the same run's numerical
scores, used as scores, are a `derivation`. One input has one mode.

The refusal arrives late. `spec` accepts any mode on the observed dataset, so a mode
the empirical route cannot accept is refused by `assess`, after the run has been paid
for. Both refusals are `kernel-refused` with `data.kind` `EligibilityUnmet`, and the
message carries the reason: `no-empirical-observation-facet` when the observed dataset
carries no declaration and inherits none, whatever its mode, and
`standing-route-mismatch` when it is declared, or inherits a declaration, and is
observed under a mode other than `observation`. The same envelope carries other reasons
for other causes, and `standing-route-mismatch` has causes besides the mode, so read the
message before choosing a remedy. Settle the modes before running.

Rule 1 cannot be followed through acquisition. `acquire-import` and `acquire-seal`
always declare what they accept as an observation, so a label catalog fetched that way
carries the declaration whatever its author intends, and rule 2 is then the only guard.

Rule 3 turns on what counts as a model's output. A `derive` output may be observed with
mode `observation` only when each value is still a measurement of the same unit,
re-expressed without reference to the outcome or labels under test: a subset, a unit
conversion, a normalization, aggregated replicates. Fitted values, predictions, imputed
values, embeddings, estimated parameters and characterization summaries are
derivations. Where the line falls for a given output is the author's judgment when the
spec is written; nothing checks it.

Splitting with `derive` under rule 4 leaves both halves inheriting the container's
standing, the label half included. The split still matters: it is what lets a spec
observe the measurements and read the labels as `annotation`.

## The record trail of a look and a test

A look at data and a later test of an idea formed from it leave this trail.
Use [Research stages](research-stages.md) to decide what you may read, which
handoff and approvals you need, and how to carry prior looks forward. Check
the shared-world restriction there before starting a batch.

1. Hold the data with `acquire-import`, `acquire-seal`, `dataset` or `dataset-declare`,
   under rules 1 and 4.
2. Hold some back, when a test on this dataset is foreseen. Before any value is read,
   split by the true unit (donor, site, time block) into two datasets with two `derive`
   runs, each transforming the measurements and reading only the unit key; one run mints
   one dataset. Root a `reservation-assignment`, or supersede the head, with groups that
   name the two datasets as record units, one `open` and one `reserved`. A program with
   its own unit vocabulary uses term or interval units under its rule instead. Record
   the split as one `non-exposing` event whose `evidence` cites both runs. No command
   draws a holdout, at random or otherwise.
3. Look. Characterize with `derive` when the product is worth holding for others, and
   explore in workspace files otherwise. On a world, write one `exposing` event
   per batch. For file-only work, keep the account with the task and enter it
   when bringing the work into a world. Name the datasets whose values were
   read as subjects, including the measured dataset behind a derived product.
   Use them as record units too when the look covered them whole.
   The event's `evidence` cites the `run:` when a
   `derive` run made the look. Its `account` keeps the search: what was examined, under
   which choices, and how many candidates were considered, abandoned ones included.
4. Hand over. Before fixing a method for Probe or Confirm, check the
   [Explore basis](research-stages.md#explore-basis) on comparable permitted
   units. Keep the proposed independent units unseen. A Probe records a
   pre-statement before its descriptive look and gives no assessment.
   For Confirm, check the basis again even after Probe. A `note` in the
   selected project records the reviewed handoff. Establish or check the
   reservation. Then mint `claim` and `spec` after recording earlier looks
   and before reading test data. Minting the spec fixes the declared analysis: its method text,
   parameters, inputs with their modes, and rule procedures. Its place on the corpus
   chain, after the exposure events and before the test's own records, is the evidence
   of order, so no separate freeze receipt is written. The spec does not fix the
   workflow's code. For [Confirm](research-stages.md#confirm), the handoff
   identifies the reviewed code and calibration for comparison with the run.
5. For Confirm, test with `run`, `assess` and `verify`. Each readout seen is one
   `exposing` event that cites the run and names only what it covers: datasets it
   used and, where a program records looks by cohort or interval, units its spec names.
   Where the program's rule says the readout ends a reservation, a successor assignment
   follows.
6. Read the assessment rows at the end of `belief`. Use `exposure-log` to
   inspect all events and `reservation-head` to compare the current assignment.

Keep one event on one side of a spec. A batch that covers looks made before a spec was
minted and looks made after it is written as two events, since an event that mixes
them can be placed neither before the spec nor after it.

A program may allow a post-look assessment on exposed units. Mark it as
such. Units examined during curation or analysis cannot serve as independent
test units later, even under an alias or through a derived copy. A new
independent Confirm needs separate unseen units and a fresh handoff.
The record trail distinguishes the two uses of the same commands.

## Reading evidence standing

For example, run `science belief --proposition proposition:p1 --chain worked-case`.
Add `--key` when more than one target was assessed. Each row gives the outcome
and admission of one accepted, unretracted assessment of that target, including
any admission refusal. If evaluation stopped early, a recomputed admission is
labelled. A missing key or unavailable view can leave standing unavailable.

Read `spec` for the declared analysis and `run` for this execution. For example,
if you rerun a frozen analysis after seeing its first result, the declaration
can still show `no exposure recorded before` while the rerun shows
`after recorded exposure`. The workflow code is captured at execution.
The labels apply in this order.

- `after recorded exposure` means a matching exposing event preceded the record.
- `order not established` covers uncertain lineage and matches without proven
  earlier exposure or a demonstrated later readout.
- `overlap not established` means a match is possible. Read the reason, such
  as unknown term relations, an unrestricted spec or no applicable dimension.
- `no exposure recorded before` means none of those cases applied.

Exposure records are optional; no recorded exposure is not evidence that none happened.

A dataset match follows ancestry in either direction. A record unit can narrow
a parent subject to one child, leaving siblings out. Source references and
proposition tags alone establish no match. Comparable cohort or interval units
can also establish a match. Disjointness across all compared time intervals
rules it out. Each standing shows up to five events by address and the total.
Coverage lists the corpora read and unrelated exposing events, including counts
by sort for units outside the contract.

Order requires ordinary writes on a shared, readable history. Imports, ambiguous
copies and separate roots can leave it unknown. Authored dates are for context.
A later event is set aside only when it cites runs equal to or following the
record that together account for every dataset and explicitly cover every term
or interval. A late entry without those citations leaves order uncertain.

The optional chain selects the last unscoped assignment before the spec. Look
for the closest named dataset ancestor (starting with the dataset itself),
explicitly covered terms or covered intervals. `contains` lists additional roles
among descendants. Mixed roles and partial coverage are shown separately.
A later `flagged by` names a successor without changing the original role.
Missing, forked or unordered assignments cannot establish that role.
Use `science record --address <assessment-id>` to see the same exposure
standing without a chain.

### Worked read of a split dataset

Suppose you split measurements by unit key into discovery and held-back
datasets, then open discovery and reserve the other half under `worked-case`.
You characterize discovery and log that look before declaring any tests.
The first two specs observe one half each. Both read the labels as annotation
and the characterization as derivation. Log each result as a separate readout
citing its own run. After the held-back readout, open that half and flag the
assessment in the successor assignment.

The same target now has five assessments after you change one parameter,
rerun the original held-back spec with changed workflow bytes, and test
a third table. The rows below use short names for the assessment addresses.

| Assessment | Before declaration | Before execution | Reservation at declaration |
| --- | --- | --- | --- |
| Discovery | Characterization | Characterization | Open |
| Held-back | None recorded | None recorded | Reserved, flagged by successor |
| Original held-back spec rerun | None recorded | Held-back readout | Reserved |
| Changed parameter | Held-back readout | Held-back readout | Open |
| Third table, unverified | None recorded | None recorded | Not covered |

The unverified row gives the admission refusal. The rerun keeps the earlier
spec's assignment, even though its run followed the readout. Only the
assessment named by the successor gets the flag. Open the rerun with
`record` to check both exposure labels against the same readout address.

## Recording what was seen and what is held back

Exposed data can still support discovery where the program permits it.
A new assignment cannot erase an earlier look. Record
each look and each piece of prior knowledge when it happens, with `exposure-event`, and
freeze which data may be explored and which is reserved, with
`reservation-assignment`. Both kinds are world records that any program's
readers can inspect. They inform standing without changing the belief value. On a world several programs
share, each event also needs its program's claim, or it can stop any of those programs' gates: see
[Showing reservation evidence](#showing-reservation-evidence-in-the-programs-repository).

A look at data before formulating a question is recorded the same way. Recording it
forces no new assignment: the current one stays the head and `reservation-head` lists
the look as not considered, until the program decides whether its rule changes a role.

With `SCIENCE_CONFIG` set and the service running, this walk records prior knowledge,
roots a chain of epochs that considers it, records a read that exposes the reserved
epoch, and supersedes the assignment. The read cites a `source:` record, which the walk
mints first. Every list in a payload is
[sorted and distinct](commands.md#exposure-and-reservation-payloads).

```sh
address() { grep -o "$1:[0-9a-f]\{64\}"; }

cat > knowledge.json <<'JSON'
{"schema_version": 1, "title": "Model knowledge through its date of use",
 "facet": {"channel": "knowledge", "subjects": [],
           "units": [{"start": "open", "end": "2026-11-07T14:40:51Z"}],
           "effect": "exposing", "class": "training-knowledge",
           "account": "Possible training exposure; no specific learned result asserted.",
           "observer": "agent/K5", "observed_at": "2026-11-07T14:40:51Z", "propositions": []}}
JSON
knowledge=$(science exposure-event --payload knowledge.json | address exposure-event)

assignment() {  # title, events, role of the later epoch, time, further fields
cat <<JSON
{"schema_version": 1, "title": "$1",
 "facet": {"chain": "epochs", "rule": {"name": "epoch-rule", "version": "1"},
           "inputs": {"boundaries": "sha256:a4b5b8812c9e966f013c55655176cbd22531e7afd0c304cb93cc38e00e50e4a0"},
           "events": [$2],
           "groups": [{"units": [{"start": "open", "end": "2008-12-01T00:00:00Z"}], "role": "open"},
                      {"units": [{"start": "2008-12-01T00:00:00Z", "end": "open"}], "role": "$3"}],
           $5 "assigned_at": "$4"}}
JSON
}
assignment "Epochs, first assignment" "\"$knowledge\"" reserved "2026-11-08T09:00:00Z" "" > first.json
first=$(science reservation-assignment --payload first.json | address reservation-assignment)

source=$(science source --title "GSE24080" --accession GSE24080 | address source)
look() {  # title, time
cat <<JSON
{"schema_version": 1, "title": "$1",
 "facet": {"channel": "read", "subjects": ["$source"],
           "units": [{"start": "2008-12-01T00:00:00Z", "end": "open"}],
           "effect": "exposing", "class": "unmask", "account": "$1",
           "observer": "agent/K5", "observed_at": "$2", "propositions": []}}
JSON
}
look "Unmasked the later epoch" "2026-11-09T10:00:00Z" > look.json
look=$(science exposure-event --payload look.json | address exposure-event)

science reservation-head --chain epochs   # still the first assignment; the look is not considered

considered=$(printf '"%s"\n' "$knowledge" "$look" | sort | paste -sd, -)
assignment "Epochs, after the unmask" "$considered" open "2026-11-09T11:00:00Z" \
  "\"predecessor\": \"$first\", \"evidence\": [\"$look\"], \"flagged\": []," > second.json
science reservation-assignment --payload second.json

look "Looked at the later epoch again" "2026-11-10T10:00:00Z" > again.json
science exposure-event --payload again.json
science reservation-head --chain epochs

science reservation-statement --chain epochs --write reservation
science reservation-statement --chain epochs --check reservation --block-on reserved
```

`flagged` lists the assessments already made against the group that stops being
reserved, and is empty here because there were none. The last `reservation-head` shows the second
assignment, its one suspended change, and the second look as not considered. The check
passes: that look falls in an epoch the rule no longer reserves.

Choose a unit by what identifies the data. Data a world record identifies, such as a
deposited cohort with a `source:` record, takes record units: `{"record": "source:…"}`
reserves the cohort that source describes and still matches after the source is
corrected. A read that exposed a whole record lists it as a unit as well as a subject,
so the gate can place the read. A program's own vocabulary takes term units under a
sort its contract declares, and time takes interval units; one assignment uses one
shape. A record unit is as coarse as its record, so splitting the donors of one series
needs terms or intervals. The assignment records roles only. The policy behind them,
such as why a cohort is reserved and what the roster review checked, belongs in a
project note the assignment's `account` cites.

## Showing reservation evidence in the program's repository

The program's public repository holds its reservation rule and one generated statement
per chain, and nothing else of the evidence:

- **The rule**, authored as a `standard` (`docs/reservation-rule.md` by convention). It
  states the exact `rule.name` and `rule.version` its assignments carry, and links to
  the statement.
- **The statement**, written by `science reservation-statement --chain <chain> --write
  docs/reservation` after each `reservation-assignment` and committed with what the
  assignment governs. Earlier assignments and events stay in the world; the statement
  names each by address.

Before a shared look, check the grant, world, selected project and availability
of [guarded project claims](commands.md#claiming-world-records). After
`exposure-event`, read the full project with `record`. If the event is missing
from its claims, use the unpinned address and the uid from that read.

```sh
science project-claim --target "$project" --address "$event" --expected-revision "$uid"
science record --address "$project"
science exposure-log --claimed --project "$project"
```

Follow every page. Verify membership and preservation of all earlier clauses,
including duplicates, and find the event in the log at the same project revision.
[Recover an interrupted claim](research-stages.md#permissions-and-receipts)
without minting another event. A claim attributes responsibility for the event.
While no project claims it, the event is `unattributed`. Every program whose gate
uses `--block-on unattributed` stops on it until that program's assignment considers it.
Recording an event changes no statement.

A runner, with no world and no `science` installed, reads the JSON file: it compares the
digests of its inputs with `head.facet.inputs`, takes the units it may read from
`head.facet.groups`, and records `head.address` and the file's sha256. A program may also
pin the expected sha256 with the runner's configuration. Where a configuration is present,
the preflight also runs `--check docs/reservation --project <the program's project>` with
the options its rule calls for (`--block-on reserved --block-on withheld --block-on
unscoped`, or `--all-considered --block-on unattributed`). In a world several programs
share it always names its project: otherwise the live session's selection or the
configuration's `default_project` decides, and under another program's project this
program's events never block, while with none selected every program's do. The run records
one of three outcomes:

| Outcome | The run | What it establishes |
|---|---|---|
| passed | proceeds, recording the gate outcome and `data.examined` from the CLI's stderr JSON metadata | the statement matched the head observed across the examined corpora, and the gate held for their events at the recorded project revision |
| `chain-absent`, or no configuration | proceeds only if the program's rule allows a run without the world | which statement bytes it read, nothing about currency |
| any other refusal | stops, and the cause is repaired | nothing |

`--check` with `--as-of <head.address>` later confirms that the bytes a run read are that
assignment's statement, not that it was the head at the time.

Across all clauses containing just one `addresses` predicate, include every
assignment in `history`, every address under `events_added` and every event the
program recorded. Use repeated `--address` for authorized batches. Investigate
`closure-incomplete` and claim further references only with authority. Publish
only when the program's gate passes and `publish-preview` reports equal claimed
and selected events at the revision to publish. A mixed clause can select
an extra event. A reader who adopts the publication runs
the same `--check` and gate options against a clone with no project selected (no
`--project`, no session selection and no `default_project`), from a configuration that
mounts only the program's publication beside its own empty write root.
