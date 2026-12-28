# Commands and reports

Type: data model; document types 1. Command declarations use schema version 1;
cursors use `scur1`. Configuration and the library handler interface are currently
unversioned. [Sessions](sessions.md) specifies ordering; [sharing](sharing.md)
specifies sharing state and acceptance. Kernel records are defined in
[beliefs](https://github.com/verifiably/beliefs/blob/main/docs/records.md).

## Declaration schema 1

A production command is a real directory `commands/<name>/` containing exactly
regular files `command.toml` and `prompt.md`; symlinks and extra entries refuse.
The command-tree root is real too and may additionally contain `PREAMBLE.md`.
The name matches `[a-z][a-z0-9]*(-[a-z0-9]+)*`, at most 32 UTF-8 bytes, and must
match its directory. `continue`, `serve`, `mcp`, `adapters`, `build` and `epoch`
are reserved built-in names. An unknown declaration key refuses the build.

| Field | Contract |
| --- | --- |
| `schema_version` | Required integer `1` |
| `name` | Required command name |
| `purpose` | Required nonempty single-line string |
| `write_class` | Required class below |
| `output_budget` | Required positive integer, at least `science.cursor.MIN_OUTPUT_BUDGET` |
| `selects` | Optional boolean, default false; only read-only commands may set it |
| `inputs` | Optional mapping of input names to input declarations |
| `reads.families` | Optional list of nonempty strings, default `[]` |
| `write.routes` | Optional mapping from declared minted kinds to admissible kernel routes |

Input names match `[a-z][a-z0-9]*(_[a-z0-9]+)*`, at most 32 bytes. Reserved names
are `cursor`, `invocation_id`, `view`, `session`, `config` and `project`. Each input
has required `type`, `required` (boolean), and nonempty string `doc`. Types are
`string`, `int`, `bool`, `enum` and `list-of-string`. Only enum permits `choices`,
a nonempty list of unique strings. Optional `default` must match the type and any
enum choices; required inputs forbid a non-null default. No other input keys exist.

At invocation, unknown inputs, explicit null, wrong types and missing required
values refuse. Omit an optional input to use its default; without a default it
is omitted from the canonical mapping. Booleans do not satisfy integer inputs.
Canonical inputs are sorted by name, with defaults applied; the input digest is
SHA-256 of compact sorted JSON. CLI and MCP use this same dispatcher canonicalizer.

Host filesystem path inputs follow one shared contract (`science.path_inputs`):
the attended CLI resolves caller-relative host paths (`acquire-import` `log`,
`members`, `journals`; `dataset` `path`; `derive`/`run`/`verify` `code`;
`exposure-event` and `reservation-assignment` `payload`; `reservation-statement`
`check`; `spec` `estimand`) against the caller's working directory without
following symlinks or expanding an empty string, before dispatching or crossing
the service socket. Over MCP and direct dispatch (which have no caller
directory), relative, empty or NUL-bearing values for those inputs refuse
`invalid-input` with `data.field` naming the input. Under a run handle, confined
path inputs must be absolute paths inside the actor's scratch directory and
refuse `path-outside-run` otherwise. Commands whose input accepts either a local
path or an `https://` URL (`fetch` `source`, `publish` and `publish-preview`
`to`) require an absolute path when local on both CLI and MCP. Inputs relative
by contract (`entrypoint`, `targets`, `resources`, `tree_name`, `output`) are
never rewritten against the caller's directory.

## Write classes and handlers

| Class | Effect boundary |
| --- | --- |
| `read-only` | Receives `ctx`; no writer session required |
| `mints:<kind>,…` | Receives `ctx, writer`; requirement derives from listed kinds/routes |
| `coordination` | Receives `ctx, writer`; coordination mint/revision acts |
| `publishes` | Receives `ctx, writer`; publication capability |
| `session` | Receives `ctx, port`; records exactly one selection, never a corpus act |
| `sharing` | Receives `ctx, writer`; records sharing lines, never a corpus act |

Non-minting classes take no `write.routes`. Minted kinds must be in the contract
inventory. A route must be admissible for its kind; ambiguous kinds require an
explicit route, and routes for undeclared kinds refuse. Science passes capability
requirements to the kernel; it does not construct an unrestricted permit.

Handlers resolve by convention to `science.commands.<name_with_underscores>.handle`.
They lead with the positional parameters above, followed by keyword-only inputs.
No variadic or positional-only parameters are permitted. Handler inputs exactly
match declaration inputs: required inputs have no default, optional ones default
to `None` (the dispatcher applies declared defaults before the call).

A handler returns a tuple of typed report blocks. Read reports can use `Heading`,
`KeyVals`, `Finding`, `Text` and record detail. Corpus-write reports contain only
`RecordBlock`s for records minted by that invocation. The audit rejects non-record
blocks and identities not minted by the invocation; it does not require the handler
to include every minted record. The dispatcher rebuilds the full canonical report
from all ledger-bound `(uid, record_id)` pairs, sorted by that pair, regardless of
the subset supplied by the handler.
Session reports contain exactly one `SelectionBlock` matching the selection line.
Sharing handlers return only `KeyVals`/`Finding` commentary; the dispatcher prepends
all `PinBlock`s derived from that invocation's sharing lines.

## Refusals and identities

The refusal wire value is exactly `{code, message, data}`: a known string code,
human-readable message and object of structured detail. `Refused` can also carry
the invocation id; transport envelopes keep it separate from the refusal value.
Invocation IDs match `[A-Za-z0-9_-]{1,64}`; an omitted id becomes 32 random hex.
Record addresses, corpus identities, invocation IDs and page cursors are distinct.

Codes: `unknown-command`, `invalid-input`, `permit-exceeded`, `outcome-unknown`,
`unknown-cursor`, `stale-cursor`, `input-mismatch`, `kernel-refused`,
`no-current-project`, `unknown-project`, `ambiguous-project`, `no-epoch`,
`epoch-stale`, `multiple-assessed-propositions`, `pin-unsourced`, `world-mismatch`, `adopt-conflict`, `corpus-retired`,
`divergent-publication`, `config-stale`, `chain-absent`, `statement-stale`, `events-unconsidered`. Kernel normalization preserves the named
kind/reason or permit requirement/capability in `data`; callers should use codes
and detail instead of parsing prose. These are refusals, not evidence of a run.

A command blocked by an unavailable holdings reducer returns `kernel-refused`
with `data.kind` set to `RuleNotHeld`.

## Paging and cursor format

Budgets count UTF-8 bytes, including the truncation marker. Paging advances by
block and byte offset, never splits a code point, and reserves enough space for
its own cursor plus progress. The report digest hashes each serialized block,
prefixed by its eight-byte big-endian length, in report order.

On an attached terminal, a complete local `status` report keeps each finding
under its corpus and aligns counts. A complete local `next` report gives the
number of propositions omitted by the requested limit. The canonical report,
digest and cursor format are shared by redirected and continued reads.

### Pretty output

`--pretty`, before or after a command that prints a report, prints text for a person.
It is presentation only: the canonical report, its digest, its budget and its cursors
are unchanged, and nothing printed under `--pretty` is evidence. Without the option
every byte of the report and envelope is as described above.

- A local read prints its whole report with no budget and no cursor, so `--pretty`
  refuses `--continue` on a read as `invalid-input`. Headings lose their markers, key and
  value columns align, counts align right, a finding stays under the corpus it qualifies,
  and a line too wide for the terminal continues beneath its label. An identifier is
  never shortened or split; one wider than the terminal overflows whole. A text block,
  such as a stored file printed by `run-output`, keeps its own lines and is never
  reflowed. Width is the terminal's, or 100 columns when stdout is not one.
- A handler may mark a key-value block `named` when each key is an address and each
  value leads with the name it carries; pretty output then puts the name first. The mark
  is not serialized or digested.
- A command that declares a `full` input prints its overview under `--pretty` unless
  `--full` is given, and the overview's named rows are names alone, without their
  addresses. Only `project-show` declares one today. A row whose value carries several
  identifiers, such as a divergent record, keeps them, and so does every row of a
  section that is not a list of names: the sections that want action keep their
  addresses, which is what a person needs to act on them.
- A write goes through the service, whose reply carries the report as text, so its
  layout stays canonical and paged under `--pretty`, and `--continue` reads its next
  page.
- The envelope is readable text on stderr in place of the JSON line: nothing for a
  successful read, `invocation <id>` for a write, and for a refusal
  `refused (<code>): <message>` followed by its `data` and the invocation id. Exit codes
  do not change.
- `--color auto|always|never` paints pretty output and nothing else. An explicit
  `always` or `never` wins; otherwise a nonempty `NO_COLOR` suppresses colour; otherwise
  `SCIENCE_COLOR` and then `never` decide, and `auto` paints only on a terminal. An
  unknown `SCIENCE_COLOR` value is a usage error under `--pretty`. Identifiers take the
  muted role, findings the caution role and a refusal's code the alert role, read from
  hq's palette. Removing the colour codes leaves the unpainted text.
- Run handles refuse `--pretty` as `handle-mode`, on the JSON envelope. Commands that
  print no report (`build`, `epoch`, `serve`, `writer`, `mcp`, `adapters`, and the local
  `acquire` operations) reject both options as a usage error. MCP is unaffected.

There is no `SCIENCE_FORMAT` and no `--json` yet.

A cursor is `scur1.` followed by unpadded URL-safe base64 JSON. The closed forms:

- Read: `{f:"r", c:command, i:input_digest, r:report_digest, b:block, o:offset}`.
- Write: `{f:"w", s:session_id, n:invocation_id, r:report_digest, b:block, o:offset}`.

Digests are 64 lowercase hex; session ids are 32 lowercase hex. Positions are
integers in `[0, 2**64-1]`. Unknown/duplicate keys, wrong forms, invalid base64,
non-ASCII tokens, bad identifiers or an oversized token refuse `unknown-cursor`.
The size bound derives from maximum encodable field lengths, not an unbounded
JSON parse. Cursors are not authority or signatures: the dispatcher rechecks their
bindings, report digest and valid UTF-8 position. Read continuation reruns the
read with the same canonical inputs and current selection; changed report content
refuses `stale-cursor`. Write continuation rebuilds the ledger-bound outcome,
never repeats effects. For `derive`, `run` and `verify`, an empty input object
performs cursor-only paging, while any non-empty input object is treated as a full
resubmission: it runs ordinary canonicalization (refusing partial payloads missing
required fields as `invalid-input`) and compares `input_digest` against the
historical invocation digest (refusing changes, including a changed or removed
`workflow_environment`, as `input-mismatch`); neither paging route opens or
prepares a workflow environment. Other write continuations retain their existing
ledger-bound paging behavior. A write cursor stays bound to its original session and
invocation ledger, but any endpoint over the same `operations_root` can continue
it while the ledger and referenced records remain available; the library reader
needs no active writer session or handler. This durable lookup is distinct from
new-write deduplication, which remains scoped to the original attended session.
Sharing replay also needs its saved presentation tail; changing or losing
commentary can stale the cursor.

## Scientific command contracts

Exact current inputs, defaults and prompts are the public files under
[`commands/`](../commands/); CLI help and MCP schemas derive from them.

- `record` reads a world address, a coordination address (optionally pinned), or
  the stored coordination id printed by a write reply. A coordination record prints
  its one-line fields, then its query (or other multi-line field) and its body, each
  under a heading naming it; an empty body reads `(empty)`. Alternatively, give one
  or more source identifiers. `--doi` repeats, so a journal DOI and an arXiv DOI
  can be looked up together, and `--provider` takes one provider identifier,
  such as an explicit arXiv revision. A source matching on any supplied
  identifier, its basis or a secondary one, is printed once. No match is a finding, and every direct match
  prints its own fields, body, holders and whether correction is possible here.
  Source reads show incident coreference pairs from configured live corpora.
  Each row retains the stored pair, signed balance, count of distinct
  (stance, actor, grounds) units, and addresses of the held attestations.
  Open an attestation by address to read its actor and grounds. Endpoint
  availability is shown independently. Two exact endpoints can be `positive`,
  `contested` or `negative`; missing peers are `unavailable`, and any redirect
  gives `historical-redirect`. An exact pair of identifier hits without current
  evidence is `unassessed` and produces a possible-duplicate finding. These
  are direct live links and carry no published epoch receipt. On a `source` or
  `proposition` it lists stored `source assertions` across configured live
  corpora (following source redirects; attributed readings inert in `belief`).
  With a selected project it lists notes about the world record, following
  source redirects. An `exposure-event` or `reservation-assignment` address prints
  its decoded record; an assignment, current or historical, also prints its group
  changes from its predecessor. A malformed record, or a predecessor that is missing
  or held in differing copies, refuses.
  An assessment also shows the same spec and run exposure as its row on
  `belief`. If retracted, excluded by acceptance or unavailable for evaluation,
  the assessment remains readable with a reason under `standing unavailable`.
  This reader takes no chain. Its declared reads cover coordination, stored
  records, holdings, epoch, registry and chain.
- A write that mints a project, question, hypothesis, topic, task, decision, note or
  inclusion replies `[<kind>] <stored id> uid=<revision>`, the title, then
  `address: coord:<address>` and `pinned: coord:<address>@<revision>`. Commands take the
  address (a subordinate record's is `coord:<project>/<local>`); `pinned` names that
  revision where a reference must not follow later revisions. Parse the first line for
  the stored id and the lines after the title for the addresses.
- `project-show` shows the selected or explicitly named project's query, its
  open and closed tasks, decisions and notes, and the questions, hypotheses,
  topics and themes it shows. A section with no rows reads `<section>: none`, so
  silence never stands for an empty section; a view kind whose rows could not be decided
  (a refused query, an incomplete capture) reads `none shown; <n> undetermined, listed below`; with no project selected it refuses
  `no-current-project`. With `full` false (`--no-full`) it prints the overview instead:
  the project's body, its address, when it was last revised and a one-line summary of
  its query (distinct [claims](#claiming-world-records) counted by kind at the
  first claim clause, with all other conjunctions shown separately in canonical
  order). Multiple displayed alternatives start with `any of:` and an empty query
  reads `selects nothing`. Use the full query to prove membership. The overview also shows
  open tasks, with a task that has no standing revision listed by
  address under `tasks wanting attention`; the views it shows, with the kinds that show
  nothing on one line; `recent`, the five newest record changes, newest first, each
  with its time converted to UTC and cut to the minute, and ties in time ordered by
  address; and `more`, the counts of decisions, notes and closed tasks. A divergent
  record in `recent` lists every tip. When the shared views could not be evaluated the
  section is titled `recent, own records only`, or says that none of the project's own
  records changed and the views are unevaluated. The sections that want action
  (`views`, `unevaluated`, `effect undetermined`, and the lapsed and unresolved
  inclusions) print as in the full report. The overview omits the canonical query, the
  standing revision and the rows it counts. Without the option the report is the full
  one.
- `notes`, `decisions` and `tasks` each list one kind of record owned by the
  current project. Use `--project` with an exact project name or a
  `coord:<project>` address to override the selection for that call. With
  neither a selection nor an override, the read refuses `no-current-project`.
  Rows carry the record address and title, sorted by title and then address.
  `tasks` includes both open and closed tasks and shows their statuses. A
  divergent record appears once with the title and revision of every standing
  tip, including each tip's status for tasks. An empty list reads
  `<kind>: none`. The listings read coordination records directly and are
  available through ordinary run handles.
- `source` mints a world source without a project selection, with a publisher
  title and at least one DOI, PMID, ISBN, accession or provider identifier.
  `--provider` takes `<registry>:<local>` for a standing product or series that no
  higher-ranked identifier names, or beside one that names the same product, such
  as `hek:FL` or `arxiv:2401.12345v2`. Beliefs checks the registry prefix and that
  registry's local syntax (the registries are listed in its record reference);
  whether a well-formed name denotes the product actually read is the caller's
  review, made with lookup before mint. `--provider`, and exposure events dated to a
  UTC day, need the beliefs reader released with them; see
  [development](development.md#provider-identifiers-and-utc-day-events). Identifiers are normalised
  before lookup across all configured live corpora. Any shared identifier refuses
  before an act, with `data.existing` naming the matching records and their holders;
  an exclusive write-root record can gain an identifier through `source-correct`.
  A source held elsewhere is used as it stands. Retired redirect addresses also
  refuse. Look up every confirmed identifier together with `record` first; never
  retry a refusal with fewer identifiers. Disjoint identifier sets can still mint
  two sources for one work: this is deduplication by shared identifier.
- `source-correct` adds or replaces identifiers on a write-root source, with
  `--address` and `--grounds`. Supplied schemes replace those schemes; other
  identifiers remain. A source held by another live corpus refuses, as do
  unchanged identifiers and collisions with another record. When its basis
  changes, the reply shows its new address and the old address keeps resolving,
  including earlier notes. Identifiers cannot be removed without a replacement;
  retired addresses remain taken.
- `source-coreference` attests whether two current source addresses describe the
  same citable version. Supply `--left`, `--right`, `--stance same|distinct`, and
  nonblank NFC `--grounds`. For example:

  ```sh
  science source-coreference --left "$doi_record" --right "$pmid_record" \
    --stance same --grounds "The publisher and PubMed identify the same journal version."
  ```

  The attended session signs the statement. No project selection is required.
  Two exact sources held in the write root can be attested before the first
  epoch, including when a live mount holds an equal copy. The write leaves the
  source records and their citations intact. A pair spanning mounts requires a
  current publication over all configured live corpora. For `no-epoch` or
  coverage/state drift, run `science epoch` and use a fresh invocation. With
  `config-stale`, correct the listed roots/read mounts and reopen before
  publishing. Restore absent carriers or correct the configuration. A captured
  endpoint disagreement calls for rereading the source and checking its address.
  Post-claim refusals replay with the same invocation ID and payload.
- `source-assertion` mints a world `source-assertion` without a project selection,
  anchoring an extracted span (`asserts`, `denies` or `hypothesizes`) from a
  `source` representation (`sha256`, `media_type`, `extent`, NFC `quote` and
  `locator`, `extracted_by`, optional `attributed_to`, single-line `title` and
  optional `body`) onto a `proposition`, with `recorded_by` bound to the session
  actor. Text inputs are never silently NFC-normalised. Before acting, it checks
  all configured live corpora at the derived address: same-source matches
  (including across `source-correct` redirects) refuse with `data.existing`,
  distinct-source collisions refuse with `data.anchor_conflict`, and non-assertion
  occupants refuse with `data.occupied`. Both `source` and `proposition` must
  resolve by kind in the session's live corpora (`data.unresolved`, plus
  `data.unmounted` when `coordination = false`, or `data.wrong_kind`). Source
  assertions are attributed readings and are inert in `belief`.

- `exposure-event` mints one exposure event from `--payload`, without a project
  selection: a look at data, or knowledge held before one. It changes no assignment.
  In a world several programs share, next claim the event for its program with
  [`project-claim`](#claiming-world-records). Pass `--expected-revision` with the
  uid from the complete project query read. Until claimed, the event is
  `unattributed`. A program blocking on unattributed events stops on it until
  that program's assignment considers it.
- `reservation-assignment` mints one reservation assignment from `--payload`: a chain
  root, or the successor of the predecessor its facet names. Each invocation is one
  act. To record an event and then an assignment that considers it, run
  `exposure-event` first and cite the address it returns; a refused assignment leaves
  the event recorded and the earlier head current. See the
  [payloads and checks](#exposure-and-reservation-payloads).
- `exposure-log` lists the exposure events of every configured live corpus by
  observation time, then address. `observed at` prints the stored value: a whole
  UTC second, or a bare `YYYY-MM-DD` for a look known only to its UTC day. The order
  compares those spellings, so a day lists ahead of that day's seconds; it does not
  show that the look came first. A day look definitely preceded an instant only when
  its last second (`T23:59:59Z`) is earlier, and possibly preceded it when its first
  second (`T00:00:00Z`) is. `--subject` (a `dataset:` or `source:` address) and
  `--proposition` intersect. Either filter accepts the current address or any
  former address that a configured live corpus redirects to the same record.
  For example, after `source-correct`, either address finds events from before
  and after the correction. Each event still shows the subject address it
  recorded. An address no live corpus holds matches only its exact spelling.
  Conflicting copies of a filter address refuse `invalid-input`. A malformed
  filter refuses `invalid-input` with `data.field` before any record is read.
  A well-formed filter with no matches lists no events. `--claimed` narrows the list
  to the events the selected project's query claims (a clause holding one
  `addresses` predicate that names the event; the same rule `reservation-statement`
  attributes by), for the project selected or named with `--project`. It refuses
  `no-current-project` without one, and a selected project alone does not narrow the
  list. The summary's `claimed by` row names the project at the revision read, or
  `any`. The text output is paged: read every page before taking an event's absence
  as unclaimed. Each subject prints as its address and quoted title; a subject no configured
  corpus holds prints `(not held)`.
- `reservation-head` shows the head of one exact `--chain` and `--scope` (the
  program-level chain when `--scope` is omitted): its predecessor, rule, frozen input
  digests, considered events, group roles and changes from its predecessor. A chain
  with no record reports `head: none`. Under "visible events not considered by this
  assignment" it lists the visible events missing from the head's considered set, in
  log order. An event listed there can be older than the head or about other data:
  neither its time nor its presence establishes relevance, a role change or
  invalidation, which the program's own rule decides. Two roots or two heads refuse
  as ambiguous.
- `reservation-statement` checks the two files a program's repository holds for one
  chain against the live corpora, and reports or refuses on the exposure the head has
  not considered. The attended CLI's `--write` renders the files, and `--detached`
  (with explicit `--config`) opens the world without settling pending transactions.
  See the [statement and its gate](#reservation-statements).

- `claim` uses the first activated operator plan, mapping subject/object into
  named roles. Two one roles or two canonical many-role members are supported.
  Dataset, selection and run-output vocabulary bindings must resolve against held
  text vocabulary; world-kind bindings consult accepted live canonical records.
  Not-member and unperformed held-vocabulary checks refuse authoring. Release
  bindings retain the kernel's permissive reading when not consulted.
- `dataset` accepts a regular local file or a directory package (auto-discovering
  every regular file under the directory, or admitting the explicit relative
  member paths named by `--resources`), fingerprints and holds each resource's
  bytes before minting the declaration/observation evidence. A declaration
  already held in a configured mount refuses rather than redeclaring it locally.
  Identical titles or basenames do not define a dataset's identity or storage
  directory.
- `dataset-declare --title TITLE --resources 'matrix.tsv=sha256:<digest>'`
  mints the content-addressed dataset record from existing digest pins without
  opening a source file or writing a holdings observation. Use an attended
  session and repeat `--resources`
  for each distinct relative name. Both `sha256` and `sha256-tree` take 64
  lowercase hexadecimal digits. `--locator` records an empirical source, and
  `--facets` accepts the same domain facets as `dataset`. Cite the returned
  address in a question before the bytes are available.
- `fetch --dataset REF --source SOURCE --resource NAME` checks and holds one
  file or tree at the existing dataset address. Use the exact declared resource
  name for a dataset with multiple resources. For a single-resource declaration,
  `fetch --dataset REF --source SOURCE` infers the name. See
  [holding external bytes](sharing.md#holding-external-bytes-and-current-limits)
  for source and retry rules.
- `derive` executes a dataset-production workflow under confinement over a primary
  `--dataset` (`transforms` role) and optional `--reads` auxiliary datasets (`reads`
  role), with optional `KEY=VALUE` `--parameters`. It stages each input dataset's
  resources under `inputs/<resource.name>`, exports and holds every declared
  `--targets` output in the store, and mints the production `run` and derived
  `dataset` records (with its stamped `lineage-basis`).
- `spec` reads a strict UTF-8 schema-version-1 estimand JSON document, required
  standing/evidence mode and explicit rule-procedure bindings. Native named
  measures, outputs, control, references, assumptions and calibration are checked
  against the target claim and held prerequisites before freezing. Numeric JSON
  literals become exact finite Decimals; booleans/NaN/Infinity, duplicate/unknown
  keys and frozen-only fields refuse. Applicability flags support term restrictions
  on applicability-placed dimensions only. Authoring reads accepted live session
  records and cross-mount retractions without requiring an epoch. The command
  authors one observes dataset (`--dataset`, mode `--evidence-mode`) and any number
  of `--reads REF=MODE` inputs, each with its own evidence mode; every reads ref must
  be held in the session and declare a content identity, and a malformed entry, an
  unknown mode or a dataset named twice refuses before effects. Deterministic
  nondeterminism remains the command's authoring scope; supersedes must resolve in
  the write root before effects. See the complete
  [example and field rules](guide.md#author-a-native-estimand).
- `run` requires the spec's declared observed dataset (and stages any `reads` role
  datasets declared on the spec), a code directory, an existing entrypoint relative
  to its parent, and at least one output target. Both single-resource and
  multi-resource dataset packages stage under `inputs/<resource.name>`. Host
  confinement prerequisites and staged-path collisions are checked before the run
  act. The kernel captures the recipe, environment, inputs, outputs and closure;
  refusal evidence is retained. Its minted run block renders the result manifest
  (declared output names and SHA-256 digests).
- `run-output` reads one declared output of a `run` record from local operations
  scratch (`--run`, `--output`), confined under `operations_root/scratch` without
  following symlinks. Before rendering, it hashes the file bytes and requires exact
  agreement with the run's result manifest digest. The reply prints the run ref,
  output path, verified digest and byte count ahead of the UTF-8 content, paged
  within its output budget; missing or reclaimed scratch copies, paths outside
  operations scratch, and digest mismatches refuse `read-unavailable`, while unknown
  outputs and non-UTF-8 content refuse `invalid-input`.
- `export-run --run <ref> --to <directory>` exports all declared targets of a
  dataset-production run from configured holdings. Use `--dataset <ref>` in
  place of `--run` to select a derived dataset with one stamped producing run.
  The attended CLI checks each file against the run manifest and preserves the
  target's relative path and exact bytes, including binary content. Operations
  scratch may already have been reclaimed.
  The destination must be a fresh directory with an existing, symlink-free
  parent path outside the configured world, corpora, operations, sharing and
  stores. Missing or changed holdings, unsafe paths, destination collisions,
  and filesystems without atomic no-replace directory rename support refuse.
  The destination becomes visible only after every target passes verification.
  Keep the parent path in place during export. A parent move detected during
  installation reports `outcome-unknown`; the complete export may be in the
  moved directory.
  The success report names the run, dataset, destination and target count.
- `export-dataset --dataset <ref> --to <directory>` exports the held tree of a
  dataset that declares exactly one `sha256-tree` resource, such as a sealed
  acquisition, which has no producing run for `export-run`. It reads configured
  holdings through a detached read context, with no world write and no network
  access. The tree file's bytes must hash to the declared digest before its
  member list is trusted; each member is then copied to its relative path at
  the destination's root and checked against its listed digest and size. The
  destination rules, staging, no-replace installation and parent-move handling
  are those of `export-run`, and a refused export leaves no destination. A
  dataset with another resource shape refuses `invalid-input` with reason
  `not-a-tree`, and an unheld one refuses `invalid-input`. A missing or
  unreadable tree file (`tree-unreadable`), a tree file that does not match its
  digest (`tree-digest-mismatch`) or does not parse (`tree-malformed`), and a
  missing, linked, resized or altered member (`copy-failed`, `size-mismatch`,
  `digest-mismatch`) refuse `read-unavailable`. The success report names the
  dataset, tree digest, destination and member count.
- `assess` restores the run's frozen spec and interpretation rule; the caller cannot
  choose a new outcome or target after seeing the result. It persists the exact
  derived target, named estimates, uncertainty and curves, with a full native
  assessment identity address, and its minted assessment block renders the derived
  outcome. The run's observed
  dataset needs empirical standing: an acquired dataset carries it directly, and a
  `derive` package inherits it through a complete, undiverged `lineage-basis`
  chain to an acquired ancestor (the kernel's rule is in beliefs'
  `docs/records.md`); without standing, `assess` refuses. `verify` accepts
  exactly one of `--assessment` (replaying an assessment's run) or `--run`
  (replaying a dataset-production run), resolves the original equivalence
  implementation (`REFERENCE_RULES` or `DATASET_CONTENT_EQUALITY`) before replay,
  uses the original targets, rereads stored run closures, derives scope and mints
  comparison evidence; its reply renders the replayed run's result manifest and
  the verification's scope and verdict. Supplied code/environment must match the captured recipe;
  no publication marker supplies the workspace checkout for you. Execution
  materials are obtained separately.
- `belief` evaluates one accepted, unretracted assessed target key. `--key` is
  optional for exactly one key, which the report includes. No assessments yields
  NoBelief without an invented key. An unmatched key refuses `invalid-input`;
  several keys without a selection refuse `multiple-assessed-propositions` with
  sorted available keys and an explicit-key remedy. Keys never pool evidence.
  Reads are corpus-local without read mounts and epoch-bound across session
  mounts; coverage must match and no corpus may have moved. Missing/stale epochs
  refuse `no-epoch`/`epoch-stale`. Publish a fresh epoch with `science epoch`.
  When the selected answer includes dataset comparisons, the report gives
  each assessment pair's lineage findings, effective independence, conflicts
  and witnesses. Each row names both whole datasets by address, the unit,
  relation, basis, issuer, method, evidence location, span and SHA-256, plus
  status, accepted holders and direct retractions. Unknown, disjoint and
  withdrawn rows can explain a result without linking the pair. A shared
  measurement alone establishes neither shared participants nor their number.
  The acceptance section explains which copies counted separately.
  The final [evidence standing](exposure-and-reservation.md#reading-evidence-standing)
  block lists the selected assessments, admission and exposure at declaration
  and execution. Add `--chain worked-case` to inspect the unscoped reservation
  at declaration. Names must match `[a-z][a-z0-9-]*`. Research reads accept the
  same option within their bound key. The answer and its input digest are
  unchanged. Declared reads cover stored records, holdings, epoch, registry
  and chain. Standing changes can stale a report cursor.
- `next` reads attention live and keeps one row per proposition. Unassessed rows
  retain ready/not-ready input-heldness rules. An assessed row with several keys
  is assessed-unevaluated (`multiple-assessed-propositions`), listing sorted keys
  and a `science belief --proposition <id> --key <key>` remedy, even when individual
  keys admit. A single key is admitted only when a matching assessment passes the
  native dependency-aware admission gate. This includes eligible inconclusive
  assessments. A later refusal to score the evidence leaves admission intact.
  When evaluation stops before admission, the row gives the reason, including
  a missing or stale epoch or unavailable input. Other rows remain visible.
- `recheck` observes the named store location without writing its bytes and publishes
  governed observation/act-report evidence; a failed or inconclusive retrieval does
  not assume absence or clear an unsettled block. See [stores](stores.md).

### Exposure and reservation payloads

Both write commands read one UTF-8 JSON object with exactly `schema_version` (the
integer `1`), `title` (one non-empty line) and `facet`. The facet is the kernel's, as
[beliefs records](https://github.com/verifiably/beliefs/blob/main/docs/records.md#exposure-events-and-reservation-assignments)
specify it, without the writer: the session supplies `recorded_by` or `assigned_by`,
and a payload that gives one refuses. Duplicate keys, extra envelope keys and a facet
the kernel does not decode back to the same object refuse. Omit an optional field
instead of giving it `null` or an empty value; `units`, `subjects`, `propositions` and
`events` are required and may be empty, and an empty `flagged` is meaningful.

Every list in a facet must be sorted and distinct; an unsorted list refuses and is
never reordered for you. An event's lists are `subjects`, `units`, `propositions` and
`evidence`. An assignment's are `events`, `groups`, each group's `units`, `evidence`,
`flagged`, `participants` and `prior_runs`. Strings sort in code-point order, so ASCII
upper case comes before lower case. Term units sort by `sort`, then `term`; interval
units by `start`, then `end`, with an `open` start first and an `open` end last; record
units by the reference as written. `groups` sort by each group's first unit.

This event needs nothing else in the world:

```json
{
  "schema_version": 1,
  "title": "agent/K5 date-of-use extension, 2026-11-07",
  "facet": {
    "channel": "knowledge",
    "subjects": [],
    "units": [{"start": "open", "end": "2026-11-07T14:40:51Z"}],
    "effect": "exposing",
    "class": "training-knowledge",
    "account": "Possible training exposure through the date of use; no specific learned result asserted.",
    "observer": "agy/gemini-4-argon",
    "observed_at": "2026-11-07T14:40:51Z",
    "propositions": [],
    "evidence": ["task:sun-7bfa16"]
  }
}
```

```sh
science exposure-event --payload event.json
```

This assignment roots a chain. Its `events` would name the addresses it considered,
and a later assignment adds `predecessor`, the current head's address:

```json
{
  "schema_version": 1,
  "title": "epoch assignment 1",
  "facet": {
    "chain": "sun-epochs",
    "rule": {"name": "epoch-reservation-rule", "version": "3"},
    "inputs": {"boundary-table": "sha256:a4b5b8812c9e966f013c55655176cbd22531e7afd0c304cb93cc38e00e50e4a0"},
    "events": [],
    "groups": [
      {"units": [{"start": "open", "end": "2007-11-01T00:00:00Z"}], "role": "open", "label": "exploration"},
      {"units": [{"start": "2007-11-01T00:00:00Z", "end": "2008-12-01T00:00:00Z"}], "role": "withheld", "label": "guard"},
      {"units": [{"start": "2008-12-01T00:00:00Z", "end": "open"}], "role": "reserved", "label": "reserved pool"}
    ],
    "assigned_at": "2026-11-07T15:00:00Z"
  }
}
```

```sh
science reservation-assignment --payload assignment.json
```

A unit has one of three shapes, and every unit of one assignment has the same shape: a
term (`{"sort": …, "term": …}`), an interval (`{"start": …, "end": …}`), or a record
(`{"record": "source:…"}` or `{"record": "dataset:…"}`), which names the world record
that identifies the data, such as a cohort's source. A group reserving one cohort by its
source reads `{"units": [{"record": "source:<64 hex>"}], "role": "reserved", "label":
"GTEx v8"}`, and an event that read that cohort lists the same unit. A record unit is
compared by the record it resolves to, so after a source correction the old and the new
address are one unit. It adds no edge: the record, not a relation, carries it.

The
[exposure and reservation guide](exposure-and-reservation.md#recording-what-was-seen-and-what-is-held-back)
walks an event, an assignment and its successor. An attended CLI call resolves the path in the caller's
directory; MCP supplies an absolute path the service can read. Under a run handle the
path must be an absolute path to a regular file below the actor's scratch directory, and
the handler reads a private copy of it.

Every check runs before the act, so a refusal writes nothing:

- **Address.** The address derives from the facet and the session's writer. A live
  corpus already holding it refuses `invalid-input` with `data.existing`, or
  `data.occupied` when another kind holds it.
- **Citations.** Every kernel reference resolves to the kind its slot admits among the
  session's live corpora. `data.unresolved` names the missing ones together, and
  `data.unmounted` the configured read mounts that hold them when `coordination = false`.
  A read mount holding a cited record must pin the contracts the writer activates, even
  when another copy is acceptable. External evidence tokens pass through. Each record
  unit is a citation of a `source` or `dataset`, and a fresh write names the record's
  live address: an address a correction replaced refuses (`data.check` is
  `exposure-ref-unresolved` or `assignment-ref-unresolved`), and `data.live` maps each
  such unit to the live address to write instead. A record imported or relocated keeps the spelling it was written with.
- **Units.** Each term unit's sort is one the configuration's profile declares.
- **Chain.** Over every configured live corpus, a root's `chain` and `scope` have no
  assignment, and a successor's `predecessor` is the one head and is held by the write
  root. Otherwise `data.head` names the visible head. A head held only by a read mount
  cannot be extended here.
- **Succession.** The kernel's rules, named in `data.check`: a changed, dropped or added
  group needs `evidence`; a changed or dropped `reserved` group needs `flagged`; and an
  assignment equal to its predecessor but for its writer and time refuses. Record units
  of both assignments compare by the record, so a successor that respells a cohort after
  its source was corrected changes nothing for these rules.

The preflight reads a snapshot of the mounts. The kernel's final admission runs in the
write root, so a competing local writer is refused at commit. A fork written
independently into another corpus is reported by the next `reservation-head`.

### Reservation statements

A statement renders one chain into `<chain>.json` and `<chain>.md`, or
`<chain>/<slug>.json` and `.md` for a chain scoped to `proposition:<slug>`. It is a
function of the chain's records alone (the head, its predecessors to the root, and the
events the head considers), read from their facets and addresses and never from a title
or body. Every corpus holding the head renders the same bytes. Text is in NFC, the form
the kernel's addresses are computed over.

The JSON file, schema `science.reservation-statement.v1`:

| Key | Value |
|---|---|
| `schema_version` | `1` |
| `chain`; `scope` | The chain's name; its `proposition:` address, when scoped |
| `head` | `address`, and the head's complete kernel `facet` |
| `history` | One entry per assignment, root first |
| `events` | Every event the head considers, in exposure-log order: `address` and complete `facet` |

A history entry has `address`, `assigned_at`, `assigned_by`, `rule`, and the record's
`account`, `applies`, `evidence`, `flagged`, `participants` and `prior_runs` when it has
them. It also has six lists, each possibly empty: `changes` (the kernel's derived group
changes: `kind`, `unit`, `suspended`, and `previous_role` unless `added`),
`groups_removed` and `groups_added` (whole groups, against the predecessor),
`events_added` and `events_dropped`, and `inputs_changed` (names added, removed or given
a new digest). The kernel keys a change by its group's first unit, so `changes` alone can
hide another unit's change of role; the group lists, applied backwards from the head's
groups, give every earlier assignment's groups. `changes` compares record units by the
record they resolve to among the live corpora read, while the group lists compare facets
as written: a successor that respells a corrected source derives no change and lists the
group once removed and once added with the same role. A chain with a record unit no
live corpus resolves, in any of its assignments, refuses the statement rather than
render a change it cannot judge. Every unit
is shown as written; a record unit reads `record <address>`. The root lists all its events and
inputs, and no groups.

The file is UTF-8 with two-space indentation, keys in code-point order at every depth,
lists in the kernel's order, absent optional values omitted and one trailing newline.
The page is rendered from the same content and adds nothing to it. Neither is edited by
hand. An event's `observed_at` keeps its recorded spelling in both. When the head
considers an event known only to its UTC day, the page's considered-exposure table opens
with a legend: a bare date is a look sometime that UTC day, listed ahead of that day's
timed looks without having preceded them. A statement with only whole-second events
renders exactly the bytes it rendered before day-precision events existed.

`--check <directory>` compares both files byte for byte. MCP supplies an absolute path;
the CLI resolves a relative one in its caller's directory. The CLI takes `--write
<directory>` instead, which replaces the page and then the JSON file, each atomically,
and writes nothing to the world. `--write` is no declared input: MCP and cursors never
carry it, it refuses `handle-mode` through a run handle, and it does not combine with
`--continue` or the gate options. The command itself is refused through a run handle.

Both print the head, each file's sha256 and what was examined: every live corpus read,
with its publication marker and whether it holds the head, and the selected project's
pinned revision. A corpus holding only exposure events can change the gate's verdict,
so it is listed.

On success, the CLI's JSON line on stderr, MCP's `structuredContent` and the
service reply include a `data` object beside `invocation_id`. The CLI's
`--write` returns the same evidence for the files it wrote.

| Key in `data` | Value |
|---|---|
| `head` or `as_of` | The checked or written assignment address. Historical requests use `as_of`. |
| `files` | Object mapping each file name to its `sha256:<digest>` string. |
| `examined.project` | The selected project's pinned revision, or `null`. |
| `examined.corpora` | One entry per live corpus read, with its `corpus_id`, sorted `publication_markers` list of UIDs, and `holds_head` boolean for the named assignment. |

The success metadata contains only these fields. Event details appear in the
text report or in the applicable structured refusal.

`--as-of <reservation-assignment:...>` renders or checks the statement as it stood when
that assignment was the head. It resolves that record and its predecessors and does not
look for the current head, so a chain that forked later still verifies. It does not
combine with the gate options.

`--detached` (with explicit `--config`) opens the world without settling pending
transactions for both `--check` and `--write`, refusing a pending or busy world and
leaving its chain bytes untouched. Detached reads never query the live service for a
project selection: detached current-head `--check` requires an explicit `--project`,
while `--as-of` and `--write` accept `--project` optionally.

Under a selected project (`--project`, else the session's selection, else
`default_project` when no session is live), each visible event
the head did not consider is `program`, when the project's query claims it;
`another-program`, when only another standing project's query does (any standing tip's,
where that project diverged); or `unattributed`. A query claims the addresses of a
clause that holds one `addresses` predicate and nothing else, because the kernel
intersects a clause's predicates. With no project selected, every visible event is the
program's.

An event falls in each role (`open`, `reserved`, `unresolved`, `withheld`) of a group
one of its units overlaps: terms by equal sort and term, records by the record they
resolve to among the live corpora read (either spelling of a corrected source matches),
intervals as half-open `[start, end)`. It falls `outside` when part of a unit is in no
group (a record unit when no group names its record), and is
`unscoped` with no units. A unit of another shape, or a term of a sort the groups do
not use, falls nowhere. Two options state the program's rule, and science applies no
default:

- `--block-on <place>`, repeatable: one of those six places, for an exposing event of
  the program's; or `unattributed`, for an event of any effect that no project claims.
- `--all-considered`: every event of the program's must be considered, whatever its
  effect and wherever it falls.

Another program's event never blocks. A caller acts on the exit status and the
refusal, never on report text:

| Code | Cause and data |
|---|---|
| `chain-absent` | No record of the chain is visible; `--write` leaves existing files alone |
| `statement-stale` | A file is missing or differs: `head`, and `files` relative to the directory |
| `events-unconsidered` | The gate blocked: `head`, and `events` with each one's `address`, `whose`, `places` and `effect` |

An ambiguous chain, a malformed record and an unreadable predecessor refuse as
`reservation-head` does. Staleness is judged before the gate.

A publication's reader gets the author's verdict when the exposure events the
publication selects are exactly those the project claims. `publish-preview` compares
them under `exposure claims`, at the project revision it prints.

### Workflow environments (`derive`, `run`, `verify`)

`derive`, `run` and `verify` accept an optional `workflow_environment` input (64
lowercase hex digits identifying a ready prepared venv under
`<operations_root>/workflow-environments/<key>/`, outside job scratch and the
kernel snapshot cache). Omitting it keeps the executing Science interpreter's
capture and preserves existing canonical digests. Attended CLI invocations also
accept the mutually exclusive CLI-only `--workflow-project <dir>` option, which
runs `uv sync --locked --no-default-groups --no-install-project --no-install-workspace`
against the project's `pyproject.toml` and `uv.lock` with the shared base CPython
interpreter, rejects mutable local directory dependencies and stale locks, reports
`"workflow_environment": "<key>"` in the single stderr JSON metadata line once
preparation succeeds, and forwards only the key to the service. Direct MCP and
socket callers pass `workflow_environment` directly (raw `workflow_project` paths
refuse), and restricted run handles reject both `--workflow-project` (`handle-mode`
before preparation) and `workflow_environment` (`permit-exceeded` at endpoint
admission). `--continue` refuses `--workflow-project`, and retries wanting to
reproduce the original payload directly should pass the reported
`--workflow-environment <key>`.

Preparation installs the workflow project's locked runtime dependencies. Declare
`snakemake==9.27.2` in `[project].dependencies`. Preparation skips development
dependency groups, so a pin only in a development group is insufficient. The
closure check refuses with `closure-unsupported` if Snakemake is missing from
the prepared environment (`selected venv does not install snakemake`) or, for a
new run, its installed version differs from 9.27.2. Omitting
`workflow_environment` runs on the Science interpreter's own Snakemake, which is
also 9.27.2.

`verify` also admits a retained prepared environment with Snakemake 8.11.4, so a
run produced before the 9.27.2 upgrade still replays when the caller passes that
run's original `--workflow-environment <key>`. The kernel launches it with the
8.11.4 trace handler and applies the same recipe identity check before launch.
A historical 8.11.4 run that used the Science interpreter has no such
environment to pass, and no longer replays.

Confined sandboxes still expose no ambient host shell binaries beyond the
confined mount plan, so workflows using `shell:` rules that depend on host
executables can refuse until adapted to Python rules. Retaining
replayability requires keeping both the prepared workflow environment entry and
the verified kernel snapshot under `operations_root` (or restoring an identical
candidate).

## Coordination command contracts

`project` mints a project with a YAML/JSON query, without needing an existing
selection. `question`, `hypothesis` and `topic` mint shared views: one owner-free
record at `coord:<id>` with one revision history, needing no selection, under a
write root pinning coordination v4 or later (an older pin refuses `invalid-input`
with `data.reason = "coordination-version"` before any act). Asking while a
project is selected writes no inclusion. `task` mints an open task with optional
dependencies and `decide` records a decision and its reasoning; both are scoped
by project identity (`coord:<project>/<local>`) and need a selection. A query is
parsed and validated before effects; it selects world records, not coordination
records. Publication closure and query graph traversal are separate operations:
a query must explicitly include every required closure record.

`note` records a dated statement in the selected project, with a required name
and non-empty body. Optional repeated `about` values name world records held by
live session corpora, including read mounts and redirects. Every citation is
checked before the first act; unresolved ones refuse `invalid-input` with
`data.unresolved`, and a blank body refuses with `data.field = "body"`. Exact
duplicates are removed while preserving order and the supplied address spelling.
Citing is not believing: acceptance and retraction do not filter citations. Notes
cannot be revised; a correction is a new note naming the old one's pinned address
in its text. A citation may stop resolving if its only holder later leaves the world.

`topic` records a complete background synthesis as a shared view: a name,
non-empty body and YAML/JSON query. The query must have an `addresses` predicate
(`invalid-input`, `data.reason = "no-addresses"` otherwise). Every addresses value
and closure anchor must resolve in live session corpora; all misses appear in
`data.unresolved`. A non-mapping query refuses `invalid-input`; malformed query
language is left to the kernel (`kernel-refused`). A topic is never an empty stub
or a vocabulary referent. Its citations can outlive their holders, as notes can.

`revise` edits topics' name, body and query, taking an unpinned address. The
resulting body must remain non-empty; query references are checked only when a
new query is supplied. A rename carries the query without rechecking references
that may have stopped resolving.

`revise` takes any project, shared view, task or decision by unpinned address and
needs no selection for a shared view. It writes a whole new revision naming every
standing tip as a predecessor, carries over unchanged fields from one tip, and
rejects fields not owned by that kind; an inclusion is edited with `include`. The
write root's pin decides the address family: under v4 a shared view is revised at
`coord:<id>` and a project-scoped view (from an older corpus) refuses; under an
older pin the reverse. Divergent tips require explicit `repair`, which supplies
every field even if only one tip currently stands. `clear_depends` conflicts with explicit `depends`. Project
selection reports its resolved pinned revision; later reads resolve the current
tip rather than silently reselecting an obsolete revision. A project input
(`project-select`, `--project`, `default_project`, `publish`) resolves kind: an
address at which a shared view stands, single or divergent, refuses
`unknown-project` with `data.kind`.

### Claiming world records

`project-claim` adds explicit claims to an existing project. Only an unpinned
`coord:<root>` address works as `--target`. Resolve a name first with
`project-show --full --project NAME` and check the identity. This command
neither creates nor selects a project. It takes no `--project`, replacement
query, removal or repair. Use `revise` for authorized general edits. The same
coordination permit and writer session are required even for a repeat.
Ordinary run handles admit it subject to that permit. Scheduled research
actions exclude it. It cannot substitute for a fenced write.

```sh
science project-claim --target "$project" --address "$event" --expected-revision "$uid"
science record --address "$project"
science exposure-log --claimed --project "$project"
```

Supply one or more exact world addresses, repeating `--address` for a batch
(MCP takes an `address` array). This includes sources and assignment history.
Use the optional `--expected-revision` from the same complete query read
when authority or verification depends on it. The [revision guard](#guarding-a-revision)
applies even if every address is already present. Missing projects and other
root kinds refuse `unknown-project`. A divergent project refuses
`kernel-refused` with `divergent-view` and sorted tips. A malformed stored
query refuses with `data.kind = "MalformedRecord"`. Malformed inputs,
including a pinned target or an empty list, refuse `invalid-input`.

The set of claims is the union of exact strings in clauses with just one
`addresses` predicate. Two predicates in a clause contribute no claims,
even if their intersection selects the event. A claim records responsibility.
Several projects may claim the same event, even one without subjects.
It does not establish who observed it.

Science checks only missing addresses against live session mounts, in
sorted order. Identical copies count once. Conflicting copies or read
errors stop the scan. Otherwise missing records (including retired-only
copies) and redirects refuse the whole batch with `invalid-input`.
`data.unresolved` lists missing addresses and `data.live` maps redirected
addresses to their live targets. Empty fields are omitted. Obtain authority
before requesting a live target. Existing claims keep their literal spelling
even after retirement or redirection.

One revision adds one clause containing just the sorted, distinct missing
addresses, preserving the name, body and every earlier clause including
duplicates. It returns the minted project block. A concurrent replacement
can refuse with `PredecessorNotStanding`. Stop on conflict or divergence.
If nothing is missing the command succeeds with no act, empty stdout and
the usual invocation metadata on stderr. That result supplies no revision.
Check every page of the full project and, for events, the claimed log at
the same revision. Verify preservation against the pre-write read. Run the
program gate and check preview separately before publication.

Recording an event and claiming it are separate writes. A failed claim
cannot undo the event. Follow [session recovery](sessions.md#replay-partial-effects-and-paging)
before [repairing a claim](research-stages.md#permissions-and-receipts).
Order and repetitions affect the invocation digest even though claims use
a set. Replaying a closed success cannot restore a later removal.

### Guarding a revision

When a replacement depends on a prior read, pass `--expected-revision`
(input `expected_revision`) with the `uid` from that same `record` reply.
Use the 32 lowercase hexadecimal digits after `@` in the pinned address.
Use [`project-claim`](#claiming-world-records) for explicit address claims.
For a separately approved general query edit, read the project's complete
query, apply the edit and run `revise` with an unpinned `--address`.

```sh
science revise --address "$project" --expected-revision "$uid" --query "$merged_query"
```

The uid must match the only standing revision, even if just the name or
body changed. A mismatch refuses before any act with `invalid-input`,
`data.reason = "stale-revision"` and the `expected` and `actual` revision
ids. Divergence still refuses with `divergent-view`. A malformed uid or
combining the guard with `--repair` refuses with `invalid-input`.

A supplied query replaces the whole field. Omitting the guard allows a stale
replacement to overwrite newer clauses. After a conflict, read the record
again, rebuild the change within its authority and use a new invocation id.
Changing the revision under an existing invocation id is an input mismatch.
Read the result back to verify the change.

### Shared views

A project shows a shared view when the world records its own query selects and the
records the project's query selects share at least one record, read at one bound
capture of the session's mounted coordination history and the world's present
admitted live corpora (beliefs `capture_coordination`). There is no copy command:
a deliberately independent question is asked with `question` and cites the other.

`views` under a selection (or `--project` for the call) lists, under `shown`, each
view the project shows with the count of shared records and the first three in
sorted order, or `included`; under `unevaluated`, every view with a refused tip
and the kernel's reason (also under a project whose region is empty), noting an
inclusion it has or that has lapsed; `effect undetermined`, an inclusion of an
empty view read over an incomplete capture; `lapsed inclusions`, an included view
whose subject now lies outside the region; and `unresolved inclusions`. Rows carry
the revision they were read at (`name @uid`, every tip of a divergent view), and the
`selection` block stamps the capture: `complete`, the absent live corpora, and the
mounted and live corpus states. A capture refusal, a divergent selected project or
a refused project query refuses `views`. With nothing selected it says
so and lists every standing view of either address shape from coordination state
alone, without reasons. `views --of <address>` reads every standing project against one view,
whatever is selected: `shows`, `included`, `effect undetermined`, `lapsed
inclusions` and `undetermined` (a project with a refused query, beside any
effective inclusion it holds). The `view` block states how many projects it
examined and whether the capture was complete. It refuses a pinned or project
address, a record that is not a view, an address no view stands at, a refused
capture, and a view none of whose tips evaluates.

`include --address <coord:id>` writes the selected project's one inclusion of a
shared view whose query selects nothing yet. Its checks run in order: a selection
(`no-current-project`); the target (a pinned, project, project-scoped or unresolved
address refuses `invalid-input`, a divergent view `divergent-view` with its tips);
nothing to change (a sole inclusion tip already `included` refuses with
`data.existing`); then the subject, from the same bound read: an incomplete
capture, a refused capture or a refused view query refuse `data.reason =
"subject-unknown"` (incomplete coverage takes this branch even with a witness),
and a complete nonempty selection `subject-not-empty` with the count and sample.
`include --address <coord:id> --withdraw` reads coordination state only, so the
view need not still resolve; with no inclusion, or a sole tip already withdrawn,
it refuses `invalid-input`. Each writes one revision at the pair's derived address
superseding every standing inclusion tip, which is the repair of a forked one. An
inclusion has effect only while a complete capture finds the view's subject empty;
it lapses once the view's query selects a record anywhere, and applies again if
the subject becomes empty.

## Run handles and chain evidence

A supervisor gives an actor `VERIFIABLY_ENDPOINT` and `VERIFIABLY_TOKEN_FILE`.
With both set, the CLI sends each declared command, including reads and
continuations, to that endpoint. Supply the same invocation ID, project and
cursor you would use for an attended call. The token file is private.
Either path missing or empty, or a handle combined with `--config` or
`SCIENCE_CONFIG`, returns `handle-incomplete`. Framework commands return
`handle-mode`, apart from help, version and `science mcp bridge`. The bridge
serves the same MCP discovery and tool-call protocol over stdio and forwards
calls through the handle. The supervisor owns the session and its selection.

A command that reads a file takes an absolute path below the actor's scratch directory
and reads a private copy made before its handler runs; a relative path, a link, a
traversal or a path outside scratch refuses `path-outside-run`. An `exposure-event` or `reservation-assignment`
payload must be a regular file, and either write still needs a permit for its kind.

`science heads` prints a `heads.v1` JSON object with the configured world's
genesis, head and pending registrations, and each mounted corpus or store's
identity, root, genesis, tip and pending registrations. The default read
preserves pending transactions. An operator can request recovery with
`--resolve`. An actor cannot request recovery.

`science log --chain <corpus-id-or-store> --after <digest> --through <digest>`
prints a `log.v1` JSON Lines header followed by entries after the first
digest up to and including the last. Equal bounds produce only a header.
Use the same explicit end digest on every page. Rejoin the output fragments
after stripping the continuation trailer. Discard partial output on
`stale-cursor`. An unknown chain, unknown tip, or unavailable evidence gives
a structured refusal.

## Acquisitions

Run `science acquire start --plan FILE` with Quarry's acquisition JSON or a
static seed plan. Use `-` for standard input. Start validates the plan and
prints the set token before contacting its first HTTPS host. The settings
in [configuration](configuration.md#acquisition-limits) have dashed creation
flags such as `--max-total-bytes`. A completed retrieval is ready for explicit
acceptance.

`--max-in-flight N` lets the set keep up to N requests in flight at once
(default 1). Requests start in sequence order. Per-host pacing spaces the starts
of all of them, redirects included, and a `Retry-After` answer delays every
later start to the host that sent it. The total byte limit is checked as each
response is committed: a response that would carry the set past
`max_total_bytes` is discarded and recorded as a `byte-bound` failure.

A dropped transfer keeps the bytes that arrived, and the next attempt asks the
server for the rest. The server must be able to confirm that the file has not
changed, through a strong `ETag` or, without one, a `Last-Modified` time at least
60 seconds before the response's `Date`. Otherwise the next attempt starts from
zero. It also starts from zero after a TLS error partway through a response,
because the bytes received on that connection cannot be trusted. Saved bytes
survive `resume`, are checked before they are used, and are removed when the set
is sealed. A continued file needs disk space for its earlier bytes and the new
copy together.

Three limits decide when a file stops being retried. `attempts` counts failures
in a row, `max_retry_seconds` limits the time spent retrying one file, and
`timeout_seconds` ends an attempt that has gone silent. At least 1 MiB more saved
since the last mark counts as progress. It restarts the clock and the count, so
a large file on a poor link continues for as long as it keeps gaining. A
transfer that is still receiving is never cut by these limits. A 4xx answer
other than 408, 425 and 429 stops the file at once. (After a ranged request, a
416 is tried once more for the whole file.)

When a host asks for a wait longer than `max_retry_seconds`, the run leaves that
host alone and finishes the others. The set remembers the wait, so an early
`resume` does not contact the host before the time it gave. Shorter waits are
slept through.

Ctrl-C, SIGTERM or a closed terminal ends each transfer at its next read of up
to 64 KiB, or at the end of its current connection step, and keeps its bytes.
The files stay pending and the stop is not counted as a failure. A second Ctrl-C
or SIGTERM gives up the transfers still in progress; closing the terminal after
the first does not. If anything is left to fetch, a run that is not killed outright
prints one line on standard error with the counts, the `resume` command and any
host still waiting. A refusal's JSON follows that line.

`science acquire status --set TOKEN` reports counts and logical bytes. Add
`--files` for one row per file: its state, attempts, last failure and HTTP
status, saved bytes, and why it stopped. `stopped` is `refused` for a permanent
refusal, `attempts` when the count ran out, or `retry-time` when the time did.
`waiting` lists the hosts that asked for a wait which has not passed.
`active` counts the attempts a running downloader has open. After a crash
every unclosed attempt counts as pending and is recorded as interrupted when
its request is retried.
`science acquire resume --set TOKEN` rechecks previously fetched bytes and gives
each failed request one new budget, including requests whose last attempt met a
deterministic redirect refusal. One downloader may run per operations root.
Start and resume refuse immediately if either the root lock or the set lock is busy.
Within one downloader, every request and redirect obeys per-host pacing and
retry deadlines.

To use the files without accepting them as a dataset, run `science acquire
export --set TOKEN --to DIR`. It checks every file against its recorded size and
SHA-256 and writes them all to a new directory outside the managed roots. It
needs no service, writes nothing to the set or a world, and leaves the set ready
to resume or seal. An incomplete set refuses unless you add `--allow-missing`,
which exports the fetched files. The JSON result lists the written files under
`files` and the rest under `missing`. For a traversal, `unexpanded` counts
fetched responses that may still name more files. Export refuses `set-busy`
while that set is being retrieved or sealed, and it does not take imported sets
or sets whose acceptance has started. Use `export-dataset` for a sealed one. If
the directory's parent moves or the last cleanup step fails, export reports
`outcome-unknown`, and the complete files may be at the destination.

Use `science acquire seal --set TOKEN` through the attended service. A service
started under a Science without `max_retry_seconds` refuses every set that this
version creates, and can refuse an older set that this version has resumed.
Restart that service first. Add `--accept-partial` to accept verified members alongside recorded failures and
abandon the remaining pending requests. At least one member must be held. A
finished set's status includes its dataset address and acquisition report.
To accept an external program's converted log, use `science acquire import
--log FILE --members DIR --journals DIR --title TITLE --locator LOCATOR`.
Use `--tree-name NAME` to choose the tree resource's relative staging path
(default `data`). Give separately imported datasets distinct names, such as
`silso` and `goes`, to stage them together in one derivation. Names must be
nonempty relative paths without empty, dot, parent, reserved `.#~` components,
or backslashes, and must be NFC-normalized Unicode. The name is fixed for that
import token, including recovery; retry with the same name. Dataset addresses
remain content-based: if identical tree content is already declared under a
different resource name, the import is refused before its work area is created.
Use the existing declaration's name for that content.
Member files and the original journals must match the canonical log.
The service records the original fetching instrument. The log and all declared
original journals together may occupy up to 64 MiB by default. Configure
`[acquire].max_import_evidence_bytes` to change that limit. A fresh import
over the limit is refused before the set is published. Recovery of a committed
report uses its binding without recopying original journals.

### Traversal acquisitions

Give `science acquire start --plan plan.json` a plan from `quarry plan`.
Science retrieves the seeds, keeps the bytes of listings and pages, and records
each discovered request with its parent. Retrieval limits, retries and pacing
apply to the entire set. Responses may arrive in any order, but science
expands them in sequence order. Discovered requests therefore take the same
positions, and the log and `acquire check` give the same result, as with one
request in flight. Resume checks the producing adapter identity and
replays held responses before contacting a provider. A changed adapter or a
changed list of children refuses with `traversal-drift`.

`science acquire status --set TOKEN` reports a refused expansion with its
parent sequence, member, digest, identity and cause. A recoverable expansion
can finish with `science acquire resume --set TOKEN`. For a request ceiling,
keep the original set and run, for example,
`science acquire start --plan plan.json --max-requests 40000` with a limit
appropriate to the acquisition. For an invalid response, confirm the provider
has recovered or correct the route and generate a new plan. Start a fresh set
and retain both tokens. This fetches the bytes again. Partial sealing accepts
missing fetches only after every fetched parent's expansion is accounted for.

`science acquire check --report REPORT` reads the governed seal report and
the configured store. It verifies the bound log, tree, member digests and
sizes. For a traversal it regenerates the requests from held responses and
checks parentage, order, URLs, expected digests and fetched member names.
Failures and abandonments remain visible in its counts. An imported log
supports byte verification; a static plan also supports a recorded seed
check. The work directory and provider network are unnecessary for this check.

Keep the Quarry Git revision or source archive with the plan. Set
`SCIENCE_QUARRY` to the absolute path of its hydrated checkout's
`bin/quarry` for replay. Otherwise science finds `quarry` on PATH.
The checker recomputes the recorded traversal identity. A digest alone
cannot locate a missing source revision.

`science dataset --tree --path DIR --title TITLE` holds a local directory as a
single resource named `data`. A declared tree can also be held using
`science fetch --dataset REF --source DIR` with an absolute directory and the
fetch policy enabled. Runs and derivations stage trees under the declared
resource name and verify each member against its stored digest.


In a governed research run, the actor can call `next`, the bound `run`, `assess`,
assessment-only `verify`, and `belief`. The run and verification use the
privately captured workflow. The original recipe supplies the replay targets.
The bound assessment also determines the key for `belief`; an omitted key must
resolve to that assessment under the ordinary selection rules.
