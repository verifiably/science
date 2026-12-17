# Using science

Type: guide; document types 1. For scientists and agents using the CLI, MCP or
Python dispatcher to follow an analysis from held data to a checked belief.
[Configuration](configuration.md), [commands](commands.md), [sessions](sessions.md)
and [sharing](sharing.md) specify the fields and protocols used below.

## Prepare a world

Install from the sibling source checkouts as described in the [README](../README.md#install).
You need Python 3.11 or later, uv, Git, and the locked workflow dependencies.
Writes require a kernel and volume certified by atoms. Runs additionally need
bubblewrap (`bwrap`) and working unprivileged user namespaces; the normal run
command refuses when confinement is unavailable. A temporary filesystem is not
certified storage. See the kernel's
[host requirements](https://github.com/verifiably/beliefs/blob/main/docs/development.md#the-certified-host).

A science configuration names an already initialized world, admitted corpus,
compiled contracts, operations directory and registered store. Science has no
world-initialization command. An operator creates and admits roots and installs
rules through the kernel; see its
[guide](https://github.com/verifiably/beliefs/blob/main/docs/guide.md),
[record contracts](https://github.com/verifiably/beliefs/blob/main/docs/records.md)
and [write protocol](https://github.com/verifiably/beliefs/blob/main/docs/writes.md).
Contract vocabulary datasets and the rules used by an analysis must be held.
Do not copy a manifest or change its pins to bypass admission.

Supply the configuration explicitly on every CLI call, or set `SCIENCE_CONFIG`:

```sh
cd python
uv run science status --config /absolute/path/science.toml
```

Relative configuration paths resolve beside the configuration file, independently
of your working directory. Opening a different directory does not select a world.
The launcher refuses absent configuration and unknown configuration keys.

## A synthetic source-checkout demonstration

The complete [demo script](../python/tests/fixtures/analysis/demo.py) uses explicit
kernel fixture authority to initialize a disposable world and hold its concept
and level lists, two procedures and a classification rule. It copies the full
[estimand authoring document](../python/tests/fixtures/analysis/estimand.json) into
that world, then uses production declarations and an attended session for every
analysis act. The session closes even when an invocation fails.

Choose a new absolute directory on certified storage and a disposable home. A world
can only live on a volume the kernel certifies: an ext4 volume that is not on its
allowlist is refused with `CapabilityUnavailable`, and so is a temporary filesystem.
The write root pins coordination v4, so `project`, `project-select`, `question` and
`include` work on it as well as the analysis commands. From `science/python`, after the
frozen install:

```sh
export SCIENCE_DEMO_ROOT=/absolute/certified/storage/science-demo
mkdir -p "${SCIENCE_DEMO_ROOT}-home"
env -i PATH="$PATH" HOME="${SCIENCE_DEMO_ROOT}-home" PYTHONPATH=tests \
  .venv/bin/python tests/fixtures/analysis/demo.py walk "$SCIENCE_DEMO_ROOT"
```

The script refuses an existing directory. Its transcript prints the configuration,
held prerequisite addresses, command inputs, invocation ids and minted records.
It runs dataset → claim → spec → run → assess → verify → belief, including the
selected target key, then prints the queue. Expected: a passed clean-environment
verification, `Belief` and an admitted queue row. Inspect a refusal or `NoBelief`
before treating the demonstration as successful.

The same invocation with `create` in place of `walk` builds the same world and
stops before the first command: a fresh world for a harness probe whose agent runs
the commands itself. It prints the configuration, held prerequisites, the spec's
rule-procedure binding and the paths of the estimand, data and workflow bundle the
walk uses. With `readback "$SCIENCE_DEMO_ROOT/science.toml"` in place of
`walk "$SCIENCE_DEMO_ROOT"`, it prints the write root's records at any point of the
path. It opens the world without settling an interrupted world transaction, so it
never performs a resuming agent's recovery, and refuses while one is pending. It
prints the count by kind, each proposition's claim identity, each spec's identity,
target and canonical estimand, each run's spec, boundary policy, capabilities and
output digests, each assessment's run and outcome, and each verification's scope and
verdict. After the walk it shows two confined runs, a `supported` assessment and a
passed clean-environment verification.

This source-checkout example writes a canned supported outcome after reading
synthetic bytes. It tests plumbing and reproducibility; it is not a biological
finding about PHF19. The outcome-file rule produces no numerical estimate, and
none is invented from the estimand reference. The bootstrap helpers are not an
initialization API for a scientific deployment.

## A PHF19 world for harness probes

The PHF19 probe uses the pinned GSE179929 gene TPM matrix and predecessor
crosswalk, HGNC 2025-09-05, and the Ensembl 115 GRCh38.p14 annotation. Use the
beliefs sibling checkout pinned for this Science build. The demo checks the kernel's
PHF19 declaration, contract, register, vocabularies and analysis bundle by digest.
The declaration names the matrix, crosswalk, dataset record and proposition record
relative to the predecessor checkout. The release files are explicit arguments.
Keep the original inputs in their existing locations.

From `science/python` after the frozen install, set `PHF19_WORLD` to an absolute,
nonexistent directory on certified storage, `MM30_PREDECESSOR` to the predecessor
multiple-myeloma checkout, and `PHF19_RELEASES` to the directory containing the
verified copies of the two release files.

```sh
PYTHONPATH=tests .venv/bin/python tests/fixtures/analysis/demo.py create-phf19 "$PHF19_WORLD" \
  --predecessor "$MM30_PREDECESSOR" \
  --hgnc "$PHF19_RELEASES/hgnc_complete_set_2025-09-05.tsv" \
  --ensembl "$PHF19_RELEASES/Homo_sapiens.GRCh38.115.gtf.gz"
```

The operator checks the six input digests before creating the world. Bootstrap holds
the vocabularies, mapping and its evidence, classification rule, assay and estimator
procedures, and assumptions registers. It writes `science.toml` and
`authoring.json` with the Science command inputs. The verified matrix copy is ready
for the agent's `dataset` command. Run `dataset`, `claim`, `spec`, `run`, `assess`
and `verify` in order, using the minted addresses for subsequent command arguments.
Use `walk-phf19` in place of `create-phf19` to create and walk a fresh world with
the same inputs, including the final keyed `belief` query.

```sh
PYTHONPATH=tests .venv/bin/python tests/fixtures/analysis/demo.py readback "$PHF19_WORLD/science.toml"
```

Expect `proposition:phf19-rna-pd-vs-ndmm` with the kernel's statistical
gene–stage claim identity. The estimand is probability of superiority for
`hgnc:24566`, with NDMM as baseline, PD as comparison, and GSE179929 as cohort
applicability. Readback shows the original and clean-environment replay runs,
an `inconclusive` assessment, and a `passed` verification. The workflow writes
an effect of approximately `0.600346` to `outputs/stats.tsv` and the keyed
query returns `NoBelief(no-directional-outcome)`. This is an engineering
demonstration with unmodeled subject pairing and unestablished independence and
assay validity.

## Author a native estimand

`spec` takes `--estimand PATH`, required `--standing` and `--evidence-mode`, and
repeatable `--rule-procedures rule-identity=procedure-id`, along with the target,
observed dataset, method, assumptions prose, falsification and two rule identities.
Repeatable `--reads REF=MODE` declares each further dataset the analysis reads, with
its own evidence mode (a gene annotation read beside the observed cohort, for
example), so `run` stages it and the closure follows it.
The [complete example JSON](../python/tests/fixtures/analysis/estimand.json)
authors form, functional, named bindings, output specifications, reference,
control, uncertainty and typed assumptions. `schema_version` is integer `1`.
The kernel derives claim/operator identities and frozen dependencies; they are
not authoring fields. The old contrast/slot/measure scalar flags are removed.

Reference values, null-region bounds and increment values use JSON numbers:
`0`, `1` and `0.5` become exact Decimal values. Booleans, non-finite numbers,
strings at those numeric positions, duplicate keys, unknown fields and stored-only
fields refuse before a spec is minted. Native restriction bounds retain their
kernel string encoding. Typed JSON assumptions are distinct from `--assumptions`
prose; an explicit empty list asserts no additional typed assumptions.

Every measurement procedure, classification rule, mapping, proxy, register and
calibration basis must actually be held and pass the native authoring checks.
A model route also requires its explicit held model and the claim's within-model
binding. Foreign prerequisites must be accepted by the author's configuration.
`--registers` may be omitted for an empty register list; it does not manufacture
one. Evidence modes are observation, annotation, simulation, derivation and
literature-extraction; standing is empirical, model or calibrated-model.
[Labels, model outputs and prior looks](#labels-model-outputs-and-prior-looks) says
which mode fits which input.

The retained `--applicability dimension=quantifier:term` input accepts only
dimensions placed in applicability with term restrictions. For the demo contract,
`--applicability testing/stage=generic:level:early` is well typed. Interval, union,
time-interval, rule and claim-placed dimensions refuse through this command form.
Spec authoring uses live accepted session records and needs no epoch, including
with read mounts. Belief evaluation across mounts still needs a current epoch.

The CLI resolves the estimand file relative to the caller before sending its
absolute path to the service. For MCP or direct dispatcher calls, supply an
absolute path accessible to that process. The file is parsed once per invocation;
validation finishes and input captures close before the single mint.

## Your own analysis

Replace the demonstration with an operator-admitted world and your own contract,
held vocabulary, empirical data and workflow. The contract must declare your
operator, role sorts, applicability dimensions, measurement declarations and estimand; `claim` refuses a combination
with no matching plan row. A locator attests the source of data; it does not prove
its scientific quality. Do not present the fixture's invented accession as yours.

1. `dataset` holds a local file, fingerprints it and optionally records its empirical
   locator. Preserve the returned `dataset:sha256:…` address.
2. `claim` records a typed question. Its title is prose; its typed meaning defines
   identity. Save the `proposition:…` address.
3. `spec` freezes the typed target, standing, dependencies, method, assumptions, input modes and rule procedures.
   Choose rules that actually interpret and compare your workflow's outputs.
4. `run` captures code, environment and held inputs and executes under confinement.
   `entrypoint` is relative to the code root's parent; targets name output paths.
5. `assess` interprets a run under the frozen rule. `verify` repeats it under the
   equivalence rule and records the comparison and its derived scope.
6. `belief` computes the current answer; it does not mint a belief record. `next`
   identifies remaining work. Inspect the input digest and policy binding with
   the answer so its provenance survives later changes.

Use `uv run science <command> --help` for exact CLI flags. The library example
uses input names with underscores; CLI flags use hyphens. To use CLI writes,
keep an attended writer running in another terminal:

```sh
uv run science serve --config /absolute/path/science.toml
uv run science dataset --config /absolute/path/science.toml --path /absolute/path/data.txt --title expression
```

Stop the service when finished. `uv run science mcp serve --config <path>` offers
the same commands over stdio and owns its attended session. Preserve invocation
IDs from transport envelopes: retrying the same write in the same session with
the same ID and inputs replays it; changing inputs under that ID refuses.
Record addresses identify records; invocation IDs identify calls. A continuation
cursor is an opaque page token, not either kind of identity.

## Querying a public dataset catalog

The data repository's public dataset catalog (`public-dataset-index`) is an
ordinary derived dataset. Its `studies.parquet` holds one row per study
observation, keyed by `(provider, accession, snapshot)`: the reporting source
(`geo` or `biostudies`), the canonical accession (`geo:GSE137545`,
`arrayexpress:E-MTAB-6105`) and the tree digest of that provider's sealed
acquisition. `manifest.json`, `datapackage.json` and `README.md` ship beside it.
Reading the catalog needs no writer service and no new record kind.

1. Export the catalog by its dataset reference into a fresh directory whose parent
   exists:

   ```sh
   uv run science export-run --dataset dataset:sha256:<catalog> --to /absolute/path/catalog
   ```

   Every target is checked against the producing run's result manifest, and the
   report names that run. Exporting again into another fresh directory gives the
   same bytes. Keep the dataset reference with any result you derive.

2. Query `studies.parquet` locally with any Parquet reader. In DuckDB SQL, the
   expression studies are:

   ```sql
   SELECT 'dataset:sha256:<catalog>' AS catalog,
          provider, accession, snapshot, title, platforms, sample_count, publications
   FROM read_parquet('catalog/studies.parquet')
   WHERE list_has_any(mapped_modalities,
                      ['expression_array', 'expression_rna_seq', 'expression_other'])
   ORDER BY provider, accession, snapshot;
   ```

   Save it as `expression.sql` beside the export and run it with, for example,
   `uv run --no-project --with duckdb python -c "import duckdb, sys; print(duckdb.sql(open(sys.argv[1]).read()).fetchall())" expression.sql`.
   The first column repeats the exported reference, so the result carries its
   catalog. Each row is one provider's observation. A study with several expression
   assays counts once, and a study that both archives describe (a GEO series and
   its ArrayExpress mirror) counts once per provider. A null `sample_count` is
   unknown; `0` is a reported zero. A study whose assay terms are missing or
   unmapped cannot match, so list those separately to see what the filter could
   miss:

   ```sql
   SELECT provider, accession, raw_assays, mapped_modalities
   FROM read_parquet('catalog/studies.parquet')
   WHERE len(mapped_modalities) = 0 OR list_contains(mapped_modalities, 'unknown')
   ORDER BY provider, accession, snapshot;
   ```

   A study with a matching assay and an unmapped one appears in both lists. On the
   data repository's two-provider fixture, the first query returns five of six
   observations, and the second returns one study with no assay annotation and
   one with an unmapped term beside an array assay.

3. Check the lineage. `uv run science record --address <run>` on the reported run
   shows the normalized GEO dataset as `transforms`, the primary input, and the
   normalized BioStudies dataset as `reads`. `manifest.json` lists each input's
   provider, role, table digest, row count and raw snapshot. `derive` staged both
   inputs under `inputs/<resource name>`. Each provider prefixes its resource names
   (`geo-studies.parquet`, `biostudies-studies.parquet`, and likewise for its
   manifest, datapackage and README), so the two inputs never collide.

4. Find a row's source record. `record --address` on a normalized dataset names
   its sealed raw ancestor in `lineage-basis`. That raw dataset's `data` resource
   carries the `sha256-tree` digest in the row's `snapshot`. Export the raw
   dataset's held tree into another fresh directory:

   ```sh
   uv run science export-dataset --dataset dataset:sha256:<raw> --to /absolute/path/snapshot
   ```

   The command checks the stored tree file against the declared digest and every
   copied member against the tree's digest and size, and places members at their
   relative paths under the destination. Open `source_member` there and select by
   `source_selector`. `accession=GSE137545` names a Parquet column and value;
   `accno=E-MTAB-6105` names the field of a per-study JSON file. When the raw
   dataset is not held here, a producer's copy or a repeated acquisition serves
   only once its digest equals the snapshot. Science has no read-only command
   that computes a tree digest over a local directory; compute it with the
   kernel's `beliefs.tree` module (the `science.dataset-tree.v1` rule), which
   digests a member list of path, sha256 and size, so walk and hash the files
   first.

5. Cite what the catalog supports. The catalog dataset reference and an
   observation key cite the metadata a source reported about a study. They do not
   pin the study's assay data. Analyzed files need their own dataset declaration
   and verified digests when you take them up, and reserving a study is a
   separate program action.

## Building for a research program

A research program keeps its workflows, scripts, environments, notebooks and
prose in a workspace repository of its own; its claims, datasets, specs and runs
are minted through `science` into the world. The workspace is the program's, but
the epistemic and methodological components it needs usually are not. Before
building one — a record kind, a cohort or overlap model, an independence rule, a
reader for a shared resource — ask whether the problem is general to the domain or to every program.
If it is, file it upstream first and build it there: `beliefs` owns record kinds
and belief policy, `science` owns the surface and the skills it ships, and
`quarry` owns access to scientific resources. When the program cannot wait for
the upstream release, build a stopgap and have its own record (its guide,
protocol section or module docstring) name the upstream task and the release
that retires it, so the next program finds a plan rather than a second local
copy to extract.

The rule comes from the multiple-myeloma program, which defined cohort nodes,
overlap groups, prior exposure, validation reservation, catchments and assumed
disjointness in its phase-1 protocol and a roster package of about 3,000 lines
because neither `beliefs` nor `science` had them; lifting them out afterwards
took four separate upstream tasks. Prior exposure and validation reservation are
now commands.

### Showing reservation evidence in the program's repository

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

### The record trail of a look and a test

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
4. Hand over. A `note` in the selected project says what was seen and why the lead
   stands out. Then `claim` and `spec`, after the looks are recorded and before any test
   data is read. Minting the spec fixes the declared analysis: its method text,
   parameters, inputs with their modes, and rule procedures. Its place on the corpus
   chain, after the exposure events and before the test's own records, is the evidence
   of order, so no separate freeze receipt is written. The spec does not fix the
   workflow's code. For [Confirm](research-stages.md#confirm), the handoff
   identifies the reviewed code and calibration for comparison with the run.
5. Test with `run`, `assess` and `verify`. Each readout that is looked at is one
   `exposing` event that cites that run and names only what the run covers: datasets it
   used and, where a program records looks by cohort or interval, units its spec names.
   Where the program's rule says the readout ends a reservation, a successor assignment
   follows.
6. Read. `belief` computes the answer from the admitted assessments and reads neither
   kind of record, so the trail is read beside it: `exposure-log` lists the events and
   `reservation-head` shows the current assignment.

Keep one event on one side of a spec. A batch that covers looks made before a spec was
minted and looks made after it is written as two events, since an event that mixes
them can be placed neither before the spec nor after it.

A spec written against the data that was looked at gives a post-look assessment, and a
spec written against the held-back dataset gives a held-back one. Both are minted the
same way; the trail is what tells them apart.

## Recording what was seen and what is held back

Data someone has already looked at stays usable for discovery; whether it can also
confirm an idea formed from it is for the program's reservation rule to decide. Record
each look and each piece of prior knowledge when it happens, with `exposure-event`, and
freeze which data may be explored and which is reserved, with
`reservation-assignment`. Both kinds are world records that any program's
readers can inspect, and neither is an input to `belief`. On a world several programs
share, each event also needs its program's claim, or it can stop any of those programs' gates: see
[Showing reservation evidence](#showing-reservation-evidence-in-the-programs-repository).

A look at data before formulating a question is recorded the same way. Recording it
forces no new assignment: the current one stays the head and `reservation-head` lists
the look as not considered, until the program decides whether its rule changes a role.

With `SCIENCE_CONFIG` set and the service running, this walk records prior knowledge,
roots a chain of epochs that considers it, records a read that exposes the reserved
epoch, and supersedes the assignment. The read cites a `source:` record, which the walk
mints first. Addresses in a payload are sorted.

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

## Reading and discussing research

With the generated science plugin installed, `/science:research-paper` reads one
paper at a time and records a world source plus a project reading note (including
reading depth, media type, exact-byte digest, reader and quoted statements),
minting a world `source-assertion` directly for any statement paired with an
existing proposition; it can also promote statements from an earlier reading note
into `source-assertion` records offline without re-reading the paper or revising
the note. Source assertions are attributed readings and are inert in `belief`.
`/science:research-topic` records a background synthesis as a topic whose query
names its sources. `/science:discuss` records a critical discussion as a project
note. It can also end by keeping a narrowed thought as a question: it looks for a
standing question first, records the person's approval of the wording as a
decision, then asks the question and includes it under the selected project. A
standing question that already selects records is placed by the shared-record rule
instead. The decision records the approved query change. Capture revises the
project only at the approved revision, then checks visibility. If the project
changed, any new proposal needs fresh approval. With no project selected
nothing is written until one is.
`/science:seed-question` makes a small map around a kept question: what is known,
what data could be examined, what is missing and a first action. Its passes are
optional, it reads no measured values, and one receipt closes each visit. It is a
[Sketch](research-stages.md#sketch) visit, so on a shared world it starts from one
grant.
Select a project with `project-select` before writing notes or discovering
earlier reading notes through a project. Topics can be written without selecting
a project. Direct promotion of a named reading note (`coord:` address or stored
`note:` id) writes only world
`source-assertion` records and needs no selected project.

Each article should have one source across projects. Look it up with every
confirmed identifier together: a DOI-only lookup cannot find a record carrying
only a different identifier. Complete a source's identifiers before it is first
published, because a source held by another corpus cannot be corrected here.
Deduplication by shared identifier reduces duplicates; it cannot connect disjoint
identifiers, and existing duplicates are not merged. The skills disclose that
limit when minting after a single-identifier lookup.

Readings obey the workspace's exposure policy. Abstract-only reading is marked
and supports no durable conclusion; unavailable text is not summarized from
memory. The [command reference](commands.md) defines `source`, `source-correct`,
`source-assertion`, `record`, `note` and `topic` and their write boundaries.

## Selection and sharing

A project is a view over records, not a new corpus. `project` creates one from a
query; `project-select --target <name-or-address>` changes the attended session's
selection, and `--clear` clears it. Commands that enumerate through a selection
also support an invocation-only project override. Reads of a named record still
resolve that address; selection does not rewrite its identity.

Sharing is explicit. Publish an epoch, then use `publish-preview --target <project>
--to <destination>` to inspect closure and ownership before `publish`. Publications
carry records and provenance, not all dataset bytes. On another world,
`provider-inspect` examines a provider; `provider-bind` records an explicit binding
to its claimed world; `adopt` verifies and pins the publication. Reopen to mount it,
then `show --corpus-id <id>` explains acceptance. `fetch` holds eligible external
bytes only when configured policy permits it. Publication, provider trust and
redistribution are choices the operator must make explicitly.

## Refusals and honest NoBelief

Read the refusal code, message and detail. Fix configuration/admission before
retrying; do not switch to an uncertified mode to get a green result. A handler
can report already committed work even if a later act could not finish; inspect
its records and ledger before deciding whether to retry.

A passed verification at `same-environment` scope does not admit an assessment.
Failed active verification invalidates it. `NoBelief` can mean unheld policy,
fixtures or inputs, absent corpora, no eligible assessment or no directional
outcome. It is not numeric zero and is not evidence that the scientific claim is
false. Reproducibility establishes that the specified computation repeats; it
cannot rescue a bad method, biased data or the synthetic demonstration's canned
conclusion. See the kernel's [belief rules](https://github.com/verifiably/beliefs/blob/main/docs/records.md#beliefs).
