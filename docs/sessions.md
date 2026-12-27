# Sessions and invocation

Type: protocol; document types 1. Participants are the caller, CLI/MCP launcher,
science dispatcher, kernel attended session, scoped writer and append-only ledger.
The Unix service protocol is unversioned; MCP advertises `2026-07-28`; JSON-RPC is
`2.0`; ledger files are `ledger.v1`; command schema 1 and `scur1` cursors have their
own versions. There is no umbrella science wire version.

## Open, invoke and close

1. Resolve an explicit [configuration](configuration.md). Validate configured
   stores and writer manifest pins before opening the attended session. Resolve
   the launcher's initial project selection before session creation.
2. Open one kernel session with the configured write root/profile and all read
   mounts under their own pinned profiles. The kernel binds actor and permit
   ceiling, records session-open and reconciles older session evidence.
3. Build a dispatcher with production declarations, resolved handlers and a read
   context. Corpus writes, selection and sharing calls require this live session;
   a sessionless read gets no write authority.
4. Validate command/protocol fields and canonicalize declared inputs. Read calls
   evaluate directly. Writes serialize through the dispatcher lock, claim an
   invocation id and digest, scope the kernel requirement, invoke, audit the
   resulting evidence/report and close the invocation with its outcome.
5. Close the session after all calls have drained. A failed ledger append makes
   the session terminal. Do not keep writing after a terminal failure.

`science.session.open_session` is the library launcher; callers must close it
in `finally`. The [guide](guide.md) demonstrates `Dispatcher.invoke`. Scientific
writes produce governed corpus records. Selection and sharing produce ledger
lines instead. The ledger lives at `operations_root/sessions/<session-id>/ledger.v1`;
it is not an editable application cache. See the kernel's
[write protocol](https://github.com/verifiably/beliefs/blob/main/docs/writes.md#writer-sessions).

## Replay, partial effects and paging

Claiming a new write id runs it. A completed matching id replays its recorded
outcome without invoking the handler. An id with different command/inputs refuses
`input-mismatch`; an invocation still open refuses `outcome-unknown`. IDs are
session-scoped, so retry in that same session. A fresh id after an uncertain write
can duplicate intent: inspect the ledger and governed records first.

Validate before the first act. A surface refusal before any act closes refused.
If a handler refuses after committing acts, those acts remain true: the dispatcher
closes done with their records and reports a handler-contract defect. Kernel
boundary refusals preserve their evidence, including any refusal act-report; a
refusal does not erase earlier successful acts. There is no automatic retry or
rollback of already committed scientific evidence.

Continuation is a dispatcher operation. Reads are recomputed and their report
hash must agree; writes rebuild only their saved outcome. Page positions are
validated against the serialized report. Do not replay a scientific command to
obtain a missing page. See [cursor fields](commands.md#paging-and-cursor-format).
Historical sharing commentary is retained separately as described in
[sharing](sharing.md#registry-and-replay).

## Project selection

A project is a coordination view, not a corpus. The launcher chooses an explicit
`--project` ahead of `default_project`, or no selection. `project-select` records
one pinned selection or clears it. Endpoint state holds the current unpinned
project address; the ledger records the revision resolved at selection time.
Writes bind to this session selection and reject a per-call `project` override.
Task, decision and note mints require a current project; questions, hypotheses
and topics are owner-free shared views and need none.

A read command with `selects = true` accepts an invocation-only `project` name or
address; it does not change the endpoint. Names resolve exactly against standing
project tips; ambiguity, absence and divergence refuse with structured tips.
Without an override a CLI read first asks the live service's selection, then uses
its configured default if no service exists. An existing but unreadable/unresponsive
service is an error, never permission to substitute the default. Selection
queries create no invocation or ledger line. `next` evaluates project queries
live and refuses incomplete/unmounted record access rather than dropping rows.

## Unix service and CLI

`science serve --config <file>` binds one Unix socket and owns an attended session.
The MCP launcher also exposes this service, so CLI writes and MCP calls for that
world share one session. A pre-existing socket refuses before session creation;
remove a stale socket only after establishing its owner is gone. Paths over 107
UTF-8 bytes refuse explicitly. Closing removes only the socket inode the service
created, preserving a file someone else put there.

Requests and replies are newline-delimited JSON. Invocation request keys are
`command`, `inputs`, `invocation_id`, `cursor`, `project` and
`expected_writer`. Command is a string. Inputs is an object or null/omitted
(empty mapping). Invocation ID, cursor and project are strings or null/omitted.
When present, `expected_writer` is a `session:<32 lowercase hex>` string.
Unknown keys and malformed shapes refuse. Success is
`{ok:true, text, invocation_id}`; failure is `{ok:false, refusal}` with an
invocation id when available. `{query:"selection"}` returns `{project:address-or-null}`.
This socket is a local attended authority boundary, not a network authentication
service. Callers sharing access to it share that session's capability ceiling.

CLI declared input names become hyphenated flags. List inputs repeat according to
CLI help; booleans use the generated boolean flags. Reads execute without opening
a writer session; writes and write cursors route to the configured service. The
CLI prints report text on stdout and invocation/refusal metadata on stderr. When
attended `derive`, `run` or `verify` succeeds in preparing a `--workflow-project`,
the single stderr JSON metadata line also includes `workflow_environment` with the
64-hex key for direct reuse across retries or MCP calls; installer diagnostics are
captured so stderr remains one JSON line, and the key is omitted if preparation
fails. Exit 0 means success; refusal uses exit 3. `build` validates declarations without
opening a world; `adapters build` generates harness artifacts without one.

The attended `export-run` and `export-dataset` commands open a detached world
read and write the verified files in the caller's local filesystem. They have no
Unix service, MCP or run-handle entry point. See [the export contract](commands.md#scientific-command-contracts).

### Attended writer recovery

`science writer status --config PATH` asks the configured `science serve`
socket with `{"query":"writer"}`. The reply identifies the active actor,
world, write corpus and root, operations root, store, profile pins and
effective configuration digest. Status refuses if the service loaded a
different configuration. The socket itself is excluded from the digest.
Each replacement opens a new actor. For `source`, `exposure-event`,
`reservation-assignment` and `project`, use `--expect-writer ACTOR` to
require that actor before invocation admission. A different actor returns
`writer-mismatch`. Supervised handles and the MCP launcher refuse the
precondition. The operator reserves a dedicated writer socket during a
migration.

`science writer evidence --config PATH --actor ACTOR` accepts either
`--invocation-id ID` or `--record ADDRESS`. It verifies the actor's ledger,
registered intent and committed settlement against detached chain reads.
An invocation lookup with `--before-heads-sha256 DIGEST` can prove absence
when the intact ledger has no act and the full pending-free
`science heads --no-resolve` object still matches that digest. Compute it
from compact JSON with sorted keys, unescaped Unicode and UTF-8. Unknown
outcomes stop the caller. An exact address with no act in a verified
ledger returns `outcome-unknown` with reason `record-act-absent`.
A source invocation can return `reused-source` when its terminal refusal
names a single existing source without a redirect and the invocation has
no act. Verify the source content by detached readback. With the original
writer still serving, keep the original invocation ID on retry. An
unchanged snapshot can precede the completion of an in-flight request.

Use `--detached` with explicit `--config` on `record`, `status`,
`project-show` and `reservation-statement` for recovery readbacks and
non-recovering statement checks or renders. Detached `project-show` and
detached current-head `reservation-statement --check` also require an
explicit `--project` (`--as-of` and `--write` accept `--project` optionally).
A pending or busy world can refuse these reads without settling transactions.
Treat a busy-world refusal as a temporary read failure. It carries no evidence
about the write's outcome.

## MCP stdio

`science mcp serve --config <file>` reads newline-delimited JSON-RPC requests.
This implementation uses `server/discover`; `initialize` is unsupported and returns
`-32601`. Each request with an id is independent and carries `params._meta` with
required `io.modelcontextprotocol/protocolVersion` (`2026-07-28`) and
`io.modelcontextprotocol/clientCapabilities` (an object, `{}` is valid). For example:

```json
{"jsonrpc":"2.0","id":1,"method":"server/discover","params":{"_meta":{"io.modelcontextprotocol/protocolVersion":"2026-07-28","io.modelcontextprotocol/clientCapabilities":{}}}}
```

Repeat that metadata on `tools/list` and `tools/call`; discovery does not establish
a protocol session or supply metadata for later requests. Optional
`io.modelcontextprotocol/clientInfo` is validated as an Implementation: string
`name` and `version`, optional string `title`/`description`, URI `websiteUrl`, and
validated `icons`. Known capability fields are shape-checked when present: `roots`
is an object; `sampling` and `elicitation` contain object-shaped known features;
`experimental`/`extensions` map to objects, with namespaced extension keys.

`server/discover` takes only `_meta` and returns `supportedVersions`, `capabilities`
(`tools:{}`), `_meta["io.modelcontextprotocol/serverInfo"]`, `ttlMs:300000` and
`cacheScope:"public"`. `tools/list` returns declaration-derived schemas with the
same cache fields and no `nextCursor`; every supplied listing cursor refuses.
Result trees are fresh allocations; callers cannot mutate later results. The
launcher-owned attended writer session is process state shared by these independent
requests, distinct from protocol request state.

`tools/call` takes `_meta`, `name`, and optional object `arguments`. Schemas forbid
unknown tool arguments and add optional `invocation_id` and `cursor`, plus `project`
only on selecting reads. A cursor continues that command's report rather than
invoking a separate tool. Optional `inputResponses` (object) and `requestState`
(string) are type-checked but then refused as unsolicited multi-round state:
science never returns `input_required`. Every successful RPC result has
`resultType:"complete"`; tool results contain rendered text, structured invocation
metadata and `isError`. A scientific refusal is a complete tool result with
`isError:true` and structured refusal detail, not a JSON-RPC protocol error.

Malformed JSON, duplicate keys and invalid UTF-8 produce `-32700`; an invalid
closed envelope (`jsonrpc:"2.0"`, string method, non-null string/integer id)
produces `-32600`. Malformed params or metadata and unknown tools use `-32602`;
unsupported protocol versions use `-32022` with supported/requested versions;
unknown methods (including initialize) use `-32601`. Notifications omit `id` and
receive no response. Frames are bounded to 1,048,576 bytes; oversized or malformed
frames are drained through their newline and do not end or desynchronize the loop.
Shutdown drains active work and closes the attended session and companion socket.

## Failure and recovery

Read structured refusals and the ledger before retrying an uncertain effect.
An unfinished invocation is not proof of no effect. Restore/admission and permit
failures require the named kernel/operator remedy; registry replay cannot repair
scientific roots. Never edit pins or ledger lines to force progress. Reopen after
mount changes; resolve stale epochs before treating an evaluation as current.

Multi-corpus belief evaluation is epoch-bound: coverage must equal the session's
corpora and every captured state must match the published state, including after
coordination writes. `science epoch` performs one fresh build in the CLI process;
it does not mutate the session's mounts. Corpus-local belief retains its kernel
path without introducing an epoch requirement. `next` keeps its attention read
live. It uses the admission result from the same keyed evaluation even when
a later dataset comparison prevents a score. If admission never ran, the row
reports the reason. Comparison copies use the same captured acceptance policy
as assessments and verifications, including the origin of a carried copy.

Launchers emit session-reconciliation findings as structured stderr lines at
startup. These are distinct from command refusal metadata; an unfinished intent
or unverified act needs investigation, not deletion of its ledger. A stop signal
during open/bind is held until session/socket cleanup owns the new resources.

### Reclaiming a stopped run's private directories

A run endpoint owns the kernel staging directory at
`<operations_root>/scratch/<session_id>` and each invocation directory it
created under `<operations_root>/capture/`. A derive job keeps its temporary
exports inside its invocation’s private staging directory. The endpoint reclaims these after
their users stop. A timeout or abrupt process exit can leave either directory.
An existing capture reserves its invocation ID until the directory is reclaimed.

1. Exclude new launches for this operations root. Stop all endpoints using it
   and verify with their supervisors that the endpoint processes, request workers
   and sandbox jobs have exited. A seal file appearing on disk is insufficient.
2. Inspect the private supervisor logs and session ledgers. Match a staging
   directory to its session ID and a capture directory to an invocation. A
   forced exit can leave an orphan without a final log line. Reclaim it only
   after establishing that the operations root is idle and its owner has gone.
3. Remove the identified session staging directories and whole orphan invocation
   capture directories individually. Preserve session ledgers, seal evidence,
   other sessions' data, prepared `<operations_root>/workflow-environments/`
   entries needed for replay, and the shared `scratch/environments` cache. Leave a
   directory with uncertain ownership in place for investigation.
4. Resume launches. A new session can now claim a formerly orphaned invocation
   ID. Retries within the original session still follow its ledger.

## Launching a supervised run

The supervisor starts `science serve --run <launch.json>` in its own OS
session with closed input and a private log. The launch file supplies the
configuration, exact permit, written roots, scratch directory, handle paths
and private control socket. The supervisor reads the opening report, sends
the actor PID namespace descriptor on the control socket, and releases the
actor after receiving `bound`. A run uses detached world reads. A world
with a pending transaction requires operator action before actors can read it.

The supervisor renews the lease over the control connection. An explicit
seal, lease expiry, disconnect or SIGTERM starts shutdown. A successful
shutdown records the sealed tips, persists the seal file and closes the
session. On file-only recovery, verify endpoint death and the matching
session-close line. A reported persistence failure takes precedence over
a visible seal file.

## Acquisition work areas

Start, resume, status and export use `operations_root/acquisitions/<token>/`.
The plan, bounds, write-ahead journal and verified objects survive a stopped
retrieval. So does the saved part of an unfinished file, in `scratch/`, once a
journal row names it. Starting or resuming removes any other scratch file, and
sealing removes them all. These commands are local operations. Sealing and importing are
attended service writes, exposed to socket and MCP clients as `acquire-seal`
and `acquire-import`. They require corpus-write and holdings capabilities.
Supervised run handles cannot accept sets or write trees.

The attended service takes the set lock without waiting. Partial acceptance
freezes which members enter the tree. An import fixes its tree resource name (default `data`) before publishing its
work area; a retry with another name is refused. The name is declaration and
staging metadata, excluded from the content-based dataset address. The service
binds the canonical log to
the write corpus, store, session and invocation, then records the committed
report before releasing member objects. A retry can identify that report even
if the process stopped before recording its local receipt.


## Governed research runs

A research launch binds the prepared proposition, spec, dataset, command set and workflow
in `research_action`. The endpoint checks the prepared records and writer ceiling,
verifies the supervisor's `resume_handoff` against prior closed sessions, and echoes the
canonical policy digest in its open reply. The inherited `allowance_fd` carries only
job reservations and settlements. A retry of a recorded reservation cannot dispatch a job.
A closed original run or assessment in the member history supplies the input for the next
step. Each new write must match the captured workflow and the preceding member record.

On close, the endpoint cuts ordinary writer admissions, sweeps the identified job and
drains existing work before taking final tips. A confirmed sweep uses the kernel's
`run-cancelled` report. An independently observed failure whose terminal registration
was cut is published in `job-stop.json` before the durable seal. The record names
`job-stop.v1`, the session, invocation, phase, intent, first seal cause, observation
and nonzero process return code. A missing terminal act settles as unknown on
`allowance.v1`. The authority keeps the job charged.

For a research member, `next` classifies the bound proposition once. The original job requires that it was selected ready and is still ready at dispatch. The endpoint publishes the session, proposition and queue class in private `selection.json` during drain before publishing the seal.

A governed endpoint records a successful keyed actor read in private `belief-read.json` before sealing. It binds the session, proposition, assessment, verification and rendered answer. On resume the endpoint restores the single selection from its sealed predecessor and rechecks current readiness before the original run. Job reservation follows input and equivalence-rule validation and brackets the kernel execution or replay. A verification mint is a separate writer act.
