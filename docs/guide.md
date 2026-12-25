# Using science

Type: guide; document types 1. For scientists and agents using the CLI, MCP or
Python dispatcher to follow an analysis from held data to a checked belief, query a
public dataset catalog, keep a program workspace, record readings and share a project.
[Evidence modes, exposure and reservation](exposure-and-reservation.md) covers input
modes and prior looks, and [research stages](research-stages.md) says what each look
may read. [Configuration](configuration.md), [commands](commands.md),
[sessions](sessions.md) and [sharing](sharing.md) specify the fields and protocols
used below.

## Prepare a world

Install from the sibling source checkouts as described in the [README](../README.md#install).
You need Git, just, uv, Python 3.11 to 3.13 (3.14 also needs a C compiler) and the
locked workflow dependencies.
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

[Harness probe worlds](harness-probes.md) covers the script's other modes, which build
a world without walking it, read its records back and use pinned PHF19 inputs.

This source-checkout example writes a canned supported outcome after reading
synthetic bytes. It tests plumbing and reproducibility; it is not a biological
finding about PHF19. The outcome-file rule produces no numerical estimate,
uncertainty or curve, and none is invented from the estimand reference. The
bootstrap helpers are not an initialization API for a scientific deployment.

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
not authoring fields.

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
[Labels, model outputs and prior looks](exposure-and-reservation.md#labels-model-outputs-and-prior-looks) says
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
   unmapped may not match a modality filter, so list gap rows separately while
   separating studies with no usable modality from studies that also carry a
   mapped one:

   ```sql
   SELECT provider, accession, raw_assays, mapped_modalities,
          CASE
            WHEN len(mapped_modalities) = 0 OR mapped_modalities = ['unknown']
            THEN 'no_usable_modality'
            ELSE 'partial_unknown'
          END AS gap_kind
   FROM read_parquet('catalog/studies.parquet')
   WHERE len(mapped_modalities) = 0 OR list_contains(mapped_modalities, 'unknown')
   ORDER BY gap_kind, provider, accession, snapshot;
   ```

   Rows with `gap_kind = 'no_usable_modality'` have an empty `mapped_modalities`
   list or only `'unknown'`, so no modality query returns them; rows with
   `gap_kind = 'partial_unknown'` also carry at least one mapped modality and
   already appear in the matching modality query. Filter on
   `len(mapped_modalities) = 0 OR mapped_modalities = ['unknown']` when you want
   only unreachable studies. On the data repository's two-provider fixture, the
   expression query returns five of six observations, and the gap query returns
   two rows: one `no_usable_modality` study with no assay annotation and one
   `partial_unknown` study with an unmapped term beside array and chromatin
   assays.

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
now commands; see
[what the program's repository shows](exposure-and-reservation.md#showing-reservation-evidence-in-the-programs-repository).

### One home per subject

A research thread is a question and everything that bears on it. When a thread has
no program of its own, give its subject one project in the task tracker, such as
`aging`, and file later threads on that subject there too. That project and its
workspace repository are the subject's home. Create them only when a thread has new
work. Until then, any leftover tasks stay where they were filed. Established programs
keep the homes they have.

A tracker project is separate from the `project` records in a world, and it does not
get a world of its own. All of these homes share one world, so a thread in one can
use the records of another. The tracker holds the work; the world holds
[permissions, receipts and evidence](research-stages.md#reading-the-result).

Exploring and confirming are [stages](research-stages.md) in that one home, not
separate repositories. A new disease, for example, gets a single home for both. Make
Explore the default by putting `Default research stage: Explore.` in the project's
`AGENTS.md` ([which file is read](research-stages.md#declare-the-stage-on-the-task)).

[Explore's own rules](research-stages.md#explore) still apply, including the approved
read list, the log of looks and existing reservations. With only one dataset, split it
before reading any values, or record that a later test will need new data. The heavier
precautions against bias, such as fixing the method in advance and testing on unseen
units, start when a thread moves to [Probe](research-stages.md#probe) or
[Confirm](research-stages.md#confirm).

Split a subject when one part is a public product with its own releases. That is why
the MM30 meta-analysis and its web app stay apart from the multiple-myeloma program.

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
