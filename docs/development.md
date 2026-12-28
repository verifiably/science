# Developing science

Type: guide; document types 1. For maintainers adding commands, changing transports
or working with certified-world fixtures. [Commands](commands.md) is declaration
and handler authority; [sessions](sessions.md) is invocation authority. The
[configuration](configuration.md) and [sharing](sharing.md) contracts explain state.

## Set up and add a command

Use sibling atoms, nodes, beliefs and refs source checkouts and the README's frozen
install. Install hooks with `git config core.hooksPath .githooks`; keep worktree
editable dependency paths resolving to the intended sibling revisions. Never
substitute an unrelated environment to make a failing setup appear hydrated.
`tools/palette.toml` is a byte-identical copy of hq's `palette.toml`, version 1, from
which pretty output reads its status roles; refresh it by copying hq main's file.
`just install` links `bin/science` into `~/.local/bin` from the main checkout only;
run a worktree's code as `uv run science` from its `python/` or by the explicit path
`.worktrees/<name>/bin/science`, never by repointing that link.

1. Add the parser-surface row to `tools/cli.toml` through its producer ownership
   route, then adopt the reviewed source as [tools](../tools/README.md) describes.
   The conformance test compares the actual parser with this inventory.
2. Add `commands/<name>/command.toml` and `prompt.md`, then its handler module.
   Choose the smallest existing kernel requirement that covers its effects.
   Science does not construct full permits or write scientific files directly.
3. Validate inputs before acting. Refuse with structured code/message/data.
   Preserve committed evidence when a later act fails. Use canonical record blocks
   derived from stored records; the dispatcher audits and rebuilds write reports.
4. Add focused behavior tests using the production dispatcher/declarations where
   appropriate. A fake seam should expose the refusal/order being tested, not
   replace the behavior whose result the test asserts.
5. From `python/`, run `uv run science build`, then
   `uv run science adapters build`, which replaces the committed `adapters/claude-code/`
   (`--out <owned-output-directory>` builds elsewhere). Adapter generation
   consumes authored command prompts and skills; generated files are never the
   authority. Regenerate committed adapters only when authored changes require it.

Kernel operator-time setup and scientific command-time authority are distinct.
Test bootstraps may initialize/admit worlds and install rules using explicit
fixture authority; production commands obtain scoped authority from their session.
Read mounts use their own pinned profiles. Mutation stays in the write root;
equal copies may resolve but differing content must refuse.

## Kernel source revisions

CI checks out these exact sibling sources beside science. Local editable installs
must resolve to the same clean revisions; an unrelated sibling HEAD does not
reproduce this build.

| Sibling | Git revision |
| --- | --- |
| beliefs | `c31fe66539fc8fbaccbfc27a7eb80a45f1cdcf15` |
| atoms | `2ba33365a0812cd23ea44ea7b44f2e471cc8483e` |
| nodes | `8d4c604d51b44b6d9c27a5dc9384066311ad7840` |
| refs | `a4864eac7342ece15d73fa72a34b0d20d2700b3d` |

This atoms revision needs store version 4 and refuses a version 3 store instead of
upgrading it on open. Before a host moves from atoms `26eb8e5` or earlier, back up each
version 3 root and upgrade it explicitly with `migrate_root_to_store_v4` from
`atoms.coordinator.commands`, as atoms' `docs/protocol.md` describes. The upgrade is
one-way: older atoms revisions reject a version 4 store. Restored backups and archived
worlds need the same step before use.

To upgrade, choose and record a replacement tuple. Verify that each exact commit
is published and resolvable in its GitHub repository before accepting the tuple;
a local commit alone cannot supply a hosted checkout. Align the local sibling
checkouts (isolated sibling worktrees are supported), then run `uv sync --frozen`
from `python/`. Confirm installed editable source paths and Git revisions before
using test results. Update the CI refs together, run affected focused checks,
hygiene and the required certified `just test-full` route below, then obtain passing
Python 3.11 and 3.13 hosted evidence for that exact science build and tuple. Do not
substitute floating HEADs or widen host skips when contract behavior fails.

The command migration is a direct cutover: local plans use named role mappings,
`spec` uses the native JSON authoring input and explicit standing/procedure facts,
and assessments persist full native targets and payloads. There is no positional
plan or retired scalar-flag compatibility route. Synthetic fixtures must declare
every sort, dimension and facet they exercise and explicitly hold their normative
prerequisites. Coordination v3 can select measurement prerequisites by their
addresses, although its kind-selector vocabulary predates them.

## Provider identifiers and UTC-day events

`--provider` on `source`, `source-correct` and `record`, and an exposure event whose
`observed_at` is a bare UTC day, need a beliefs reader containing the provider
scheme (beliefs `aeacab8`) and the UTC-day reader (beliefs `e80fea3`). Those changes
kept the science base at v6, so the compiled pins alone could not distinguish
the two readers. Every consumer of those forms needs the upgraded pair.

Dataset comparisons require the beliefs reader with science base v7. Recreate
disposable fixtures under that base. Keep an older pair with its original corpus
for replay. Local paired checks do not qualify the hosted sibling revisions.

Before a host first handles real records in either form, qualify it once with its
installed pair: from that host's science checkout run
`just test-one tests/test_provider_day_qualification.py`. It writes and reads back one
disposable fixture (a provider-only source, a DOI-basis source with a secondary provider
key, a correction history, and a second- and a day-precision event) and compares
identifiers, lookups, addresses and time spellings with its expectations. Record the
host, the science and beliefs revisions and the verdict. A failure keeps that host on
the old pair. The upgraded reader also refuses, on every read, a stored source whose
identifier map holds an unknown scheme or a non-canonical value, which the older reader
ignored. Before real use, run a read-only `corpus_check` of each real world with the
upgraded pair and resolve any `facet-payload-malformed` finding on a `source` facet.
Real writes still need their own authorization and a backup with recovery shown on a
disposable copy.

### Hyphenated accessions

An accession with single internal hyphens, such as `E-MTAB-4032`, needs a beliefs
reader containing that form (beliefs `b3734178`). Neither the base nor any pin moves, so
a pin cannot tell an old reader from a new one, and an older reader refuses the stored
identifier. Every reader of a world that holds one therefore runs the upgraded pair.
Before a host's first real use, qualify it once with its installed pair by running
`just test-one tests/test_cmd_source.py::test_a_hyphenated_accession_round_trips` and
record the host, both revisions and the verdict.

## Record units

A reservation or exposure unit that names a world record (`{"record": "source:…"}` or
`{"record": "dataset:…"}`) needs a beliefs reader containing record units (beliefs
`1139f3c`) and the science clients that resolve them (science from the commit that adds
this section, the merge of task sci-dbd37e). Neither the base nor any pin moves, so a pin
cannot tell an old reader from a new one. An older beliefs reader fails every
`reservation-head`, `reservation-statement` and `exposure-log` over a corpus that holds
one record-unit record, because it decodes every assignment or event there. Every reader
of a world that holds one therefore runs the upgraded pair; an existing term- or
interval-unit statement renders the same bytes under it.

Before a host's first real record-unit write, qualify it once with its installed pair:
from that host's science checkout run
`just test-one tests/test_reservation_record_units.py
tests/test_cmd_reservation_statement.py::test_an_exact_second_statement_keeps_its_frozen_bytes`.
It writes and reads back disposable fixtures only: both kinds minted with a source a read mount holds, the
refusal of a superseded spelling, an ordinary successor and one that respells a reserved
cohort after a correction, placement across a correction in both directions, the
statement of a respelling, retention of a source only a record unit names, and a frozen
term-unit statement that must render the same bytes. Record
the host, the science and beliefs revisions and the verdict; a failure keeps that host
on the old pair. Then run a read-only `corpus_check` of the real world with the upgraded
pair. Real writes still need their own authorization.

## Tests and mandatory checks

Run every test through the just front door; never invoke pytest directly.
Paths below are relative to `python/`:

```sh
just test-one tests/test_cmd_show.py
just test-one tests/test_cmd_fetch.py::test_fetch_under_records_only_refuses_naming_the_policy
just check-hygiene
```

`test-one` is the protected focused route. `check-hygiene` always runs ops-check,
ops-docs and tasks checks. The local test recipes need the maintainer's `host-budget`,
and `check-hygiene` and the Git hooks need the `tasks` binary and its registry/records.
Those requirements are separate from application install/build/use, which needs neither
tool and no private records; see
[Without the maintainer's tools](#without-the-maintainers-tools).
`just docs` regenerates root identity/family regions. No formatter, linter or
typechecker is configured here.

The root `.tt.toml`, validated by `tools/tt`, controls broad execution. When it is
absent the registered stage decides (experimental and pre-release skip broad
defaults); invalid means error. `test-fast` (formerly `pytest-testmon`) is retired.
With `automatic_broad = false`, ordinary `test` and `ci-python` record a
policy-disabled skip; it is not a passing suite. Always run fresh focused checks for
changed behavior and hygiene. A deliberate broad run is `TT_FORCE=1 just test` or
`just test-full`.

`just test-one` runs locally on the certified volume, so fresh focused checks over
all affected modules plus `just check-hygiene` suffice locally before merging narrow
changes whose affected certified modules are clear. Shared fixtures/helpers,
session/dispatch/store/world lifecycle modules, sibling or locked dependency changes,
or changes whose reach across certified-volume tests is unclear require one
`just test-full` on the certified host before merge; the exact paths and hook/CI
routing are listed in [AGENTS.md](../AGENTS.md#gates).
Hosted CI runs forced Python checks but converts only named certified-tuple or
confinement unavailability to skips; it proves the portable surface only. Record
real passes, failures and skips separately. A local correctness failure needs
resolution; uncertified mode is not a way to relabel it green.

### Without the maintainer's tools

On a machine without `host-budget` and `tasks`, leave `core.hooksPath` unset and run the
underlying commands after `just setup`, from the repository root:

```sh
python3 tools/ops-check && python3 tools/ops-docs check
(cd python && VERIFIABLY_UNCERTIFIED_HOST=1 uv run --frozen pytest tests/test_cli_surface.py)
```

`VERIFIABLY_UNCERTIFIED_HOST=1` turns an unavailable certified volume into a skip; drop
it on a certified host. Hosted CI runs the full suite without either tool through
`just ci-python`. This route is for machines that lack the tools: where they are
installed, use the recipes, which record each run.

## Certified fixtures and snapshot lineages

Tests use certified volume storage, not tmpfs. By default conftest resolves the
main checkout through Git's common directory and uses its ignored `.framework-test`
root, even from a worktree; `SCIENCE_TEST_ROOT` can name another certified root.
Each fixture directory is disposable and owned. Close launchers, sessions, sockets
and threads before it is restored or removed.

`helpers.snapshot.Root(name, build)` declares an independent world.
`Derived(name, base, step)` derives one by restoring its base image and applying
one step in the root's directory. `materialize(work_base, declaration)` lazily
builds each ancestor once per worker. Existing call sites also use
`snapshot(work_base, name, builder)`; repeated names require the same builder.
Declaration identity, not an equal-looking dataclass value, identifies a world.

Worlds contain absolute paths in engine metadata and run records. Restore into the
same directory, never relocate a snapshot or share it between workers. Image
construction, a step's internal `restore_tree`, and a test's live `restore()` are
different operations: only the last records a live world. One lineage may have
only one live declaration per test. Requesting or restoring another refuses
before altering its files or lazily building new images. Conftest clears live
tracking between tests; it does not silently allow mid-test replacement.

Snapshot values contain only data: `ScienceConfig`, `Path`, strings, integers,
booleans, None, and plain tuple/list/dict containers. Namedtuples and live readers,
sessions, dispatchers, contexts or sockets are not supported values. `copy_value`
rebuilds containers while sharing trusted leaves, preventing a descendant step
from mutating an ancestor's cached containers. Reopen readers after restore;
restoring evicts beliefs' process registries but cannot rewrite a reader already
held by a test. Live sockets under the world (including its short service socket)
block restore explicitly.

Shared lazy ancestors reduce repeated construction across tests on a worker; verify
lineage changes with focused affected integration modules and the mandatory
`just test-full` check for shared fixture/helper changes (`test-fast` / `pytest-testmon`
is retired). The snapshot/helper tests cover cold deep
construction, dirty-base isolation, data copy, declaration collisions and both
halves of the live-world refusal.

## Authored skills

Author skills as `skills/<name>/SKILL.md` with `name` and `description`
frontmatter; the name matches its directory. Put supporting ordinary files beside
it and link them relatively. Each skill is self-contained and never links into
another skill's directory. If rules are shared, keep one copy in each skill and
hold the copies byte-equal with a test. A methodology skill may name a guide in
another packaged skill as a backticked relative path (`../ml/SKILL.md`), never
as a Markdown link. The adapter tests resolve every relative Markdown link
target and every backticked Markdown path in an authored skill, bare guide
names and anchored paths included, from the directory of the file that names
it to a file in the packaged tree; the one exemption is a guide another
repository ships, which the test lists. Frontmatter carries
`name`, `description` and, where a guide draws on upstream work, `sources`:
keys into a `sources.yaml` beside the skill's `SKILL.md`, which holds each
work's title, authors, URL and any licence notice.

The adapter copies authored files byte for byte and does not prepend the command
preamble. Each skill therefore states its own write boundaries. It names commands
by declaration name, without a transport, and writes records only through those
commands: no repository files or commits. Existing records change only where the
workflow expressly allows it: `research-topic` may revise the topic it was asked
to supplement, and either research skill may add or replace a source identifier
with `source-correct`. Nothing else is changed. Check command reachability and selected-project
preconditions before writes; tell the person to use `project-select` rather than
selecting for them. The capture ending of `discuss` states its own departures
from these rules in `question-capture.md`: it can start with no project selected,
restores a selection it cleared for one read, selects a project whose creation the
person approved, and guards a project query change with the approved
revision's uid.

`research-protocol` and `study-design` give advice only. Keep the reusable
protocol version in the heading. The protocol points to the
[six authoring rules](exposure-and-reservation.md#labels-model-outputs-and-prior-looks)
and uses `research-handoffs` for permissions and record order. Keep the
pre-registration and power guides in `study-design`. Adapter tests check
that a fresh build exposes them through its router and the companion
references in `statistics` and `study-design`.

`research-handoffs` states its own in `SKILL.md`: it writes handoff drafts and
batch accounts as workspace files outside this repository, records stage
declarations and off-world owner decisions on the task in the workspace's
tracker, and adds an exposure event's claim to a project's query on a shared
world under the owner's grant. Its `downloads.md` gives console lines, because
fetching and exporting a set have no session command. The tests parse each
`science` line and the example plan.
`seed-question` keeps the same boundaries for a Sketch visit: outlines and batch
accounts are workspace files, and it changes a project's or the question's query only
for that claim or for a change the owner's permission spells out.
It names `discuss`, `research-handoffs`, `research-topic` and `research-paper` guides
as backticked relative paths, so their templates and reading rules have one copy.
For shared exposure claims, both research-handoffs and seed-question require
`project-claim` with `--expected-revision` before the first look or write. Check
the unpinned target and verify every page of the project and claimed log at
one revision. General query changes in discuss and seed-question still
require separately approved `revise --expected-revision`. Check
quarry runs when needed, without locating or installing it. Follow a workspace's exposure policy before reading results.

`python/tests/test_research_skills.py` checks the byte-for-byte packaging of the
research and discussion skills, their shared rule files and the rule against
cross-skill Markdown links. `python/tests/test_research_handoffs.py` and
`python/tests/test_seed_question.py` check those skills' packaging, templates,
record order and limits. `python/tests/test_adapters.py` checks frontmatter
names and keys, source attribution, guide references and that the committed
adapter matches a fresh build. Behavioral
acceptance exercises real commands in a disposable world, including refusal and
record-order boundaries, separately from byte-for-byte packaging checks.

### Run endpoint conformance

The endpoint tests import the supervisor's sandbox vocabulary, ledger reader
and closing check from a test-only checkout of `verifiably/autonomy` at
`e7941810bf842336c1186099a823fc9d6661c41e`. Place that checkout beside
science or set `SCIENCE_TEST_AUTONOMY_ROOT` to its root when testing in a
worktree. Hosted CI checks out the same revision and records it in the
module inventory. Running the science application requires only its ordinary
package dependencies.

### Offline base maintenance checks

Run `just test-one tests/test_repin_base.py tests/test_config.py tests/test_config_mounts.py tests/test_config_sharing.py tests/test_cli_surface.py`.
The console journey needs certified storage and the project installation
generated by frozen sync. Confirm that the environment imports the intended
Beliefs and Science revisions after changing sibling links. The operator
uses the [offline configuration](configuration.md#offline-base-maintenance)
and stays outside the normal CLI, daemon and ledger. Keep the certified
configuration and packaging checks before merge.
