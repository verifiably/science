# Sharing publications

Type: protocol, data model; document types 1. This describes the implemented
publication/provider/pin flow, sharing-registry version 1 and acceptance policy
`science.accept.v1`. Kernel publication markers, bindings, restore and lifecycle
rules belong to [beliefs](https://github.com/verifiably/beliefs/blob/main/docs/writes.md#publication).
[Configuration](configuration.md) supplies the roots and reader policy;
[sessions](sessions.md) supplies invocation and replay ordering.

## Participants and identities

A producer publishes a saved project's view. A provider hosts the resulting
corpus and head artifact; a recipient inspects, explicitly binds the provider's
location to its claimed world, adopts the publication, and separately decides
whether to accept that world's evidence. Availability, origin confirmation,
acceptance and assessment independence are separate questions. A URL is a location,
not an identity. A marker's world claim alone authenticates nothing.

A publication is an immutable selected set of records with a marker. The corpus
id, marker uid, artifact identity, originating world and view identify the pin.
Record content identity permits equal copies in different carriers to resolve;
it does not make every copy an independent assessment. Attribution entries name
an originating publication `(corpus_id, marker)` for carried records, rather than
crediting an intermediary as the source. Scientific addresses do not become local
copies merely because the recipient hosts them.

## Publish, inspect, bind and adopt

1. Use `science epoch` to publish an epoch after writes. `publish-preview` evaluates
   the named project through the kernel's publication selection and closure checks.
   It shows selected records, attribution and dataset bytes the destination does
   not carry. Incomplete/empty selection and missing closure refuse; preview writes
   nothing. `publish` uses the same Own classification for a new attempt.
2. `publish --target <project> --to <absolute-directory-or-https-git-remote>` freezes
   its selection, stages a new corpus, transports it and records a publication
   binding. An unfinished attempt names its event token; `--resume` uses the frozen
   request and ownership/attributions, not a new classification. Local and remote
   transport do not change publication semantics. Authorization and redistribution
   permission remain the operator's decisions.
3. `provider-inspect --location <location> --corpus-id <id>` verifies the offered
   corpus in disposable scratch and reports its claimed world/marker. It records
   no binding and grants no acceptance.
4. `provider-bind --location <location> --corpus-id <id> --world <expected-world>`
   checks the expected world against the publication and records `bound` evidence
   before writing the provider projection. Binding one's own world as a provider
   refuses. Use an explicit expected id rather than trusting a URL or prose title.
5. `adopt --location <location> --corpus-id <id>` rebuilds registry projections,
   reconciles prior transitions, fetches and verifies the publication and sources
   it from a binding of that publication's claimed world. An unsourced pin refuses.
   If a fetched pin's copy is missing, adopt re-fetches it from the recorded
   location and requires the same head artifact and marker before restoring it.
   A refusal before `fetched` removes the downloaded copy and preserves any
   existing pin and sharing evidence for that corpus.
   After fetched, layout/overlap/lifecycle refusals may leave a pin for recovery.
6. Admission checks the publication against live corpora, then the kernel records
   admitted/mounted evidence. Mounts are fixed at session open: reopen after adoption
   or retirement and run `science epoch` before epoch-bound evaluation. `show
   --corpus-id <id>` distinguishes mounted state, live/present kernel state, source,
   origin confirmation, acceptance and verification. It does not expose a new
   independence verdict the kernel's belief inputs do not supply.

Adopt's admission checklist allows equal copies. Different content at the same
canonical id refuses `content`; conflicting deprecated keys refuse `deprecated-key`;
one uid claiming different ids refuses `uid-corruption` (highest priority).
Within the first conflicting live corpus, detail lists all conflicting addresses.
Publication layout and pins must still be valid even when content copies agree.

## Acceptance and belief

The verifier set is this installation's world plus configured `accept` world ids.
The policy filters assessments, verifications, retractions and dataset
comparisons before their effects.
The first applicable branch decides whether a particular carrier's record counts:

- Own: the write corpus and explicitly configured markerless roots count, including
  restored replicas. Registry roots are excluded from implicit ownership even if
  hand-listed. A configured marker-bearing root remains a publication carrier.
- Carried: an attributed record needs its named origin publication mounted at the
  attributed marker, origin-confirmed and from an accepted world. That origin must
  select the record as its own, and the carried copy's content must equal it.
- A carrier's own record must be in its pinned marker's selection. It counts when
  it is this installation's own publication adopted back (matching the write
  corpus's binding), or when its world is accepted and its origin is confirmed.
- A hand-listed publication without a confirming pin does not acquire acceptance
  merely from being readable.

Two claimed publication/adopted roots with the same corpus id refuse because the
policy cannot distinguish their standing. The policy statement, verifier set and
selection/exclusion explanation contribute to belief provenance. Acceptance does
not admit an unreproduced assessment; the kernel's held-input, verification and
independence rules still apply. Removing an origin can exclude carried evidence
without deleting its carrier. No hosting vote or popularity score enters belief.

## Supersession and retirement

Publications group by originating world, unpinned view and destination. Successors name predecessor
corpus/marker pairs. A complete resolved chain has one current tip; sibling tips
refuse `divergent-publication`. A chain passing through a retired intermediate
refuses `chain-retired`; never infer missing lineage from dates or filenames.
Equal content may overlap across publications; in-place divergent content does not.
An unresolved group reports missing pairs and folds historical mounted lines to
choose its displayed current publication, using only markers seen so far. This is
not a new ancestry link. Same-second adoptions in different sessions can affect
that display order. Publishing one view to two destinations creates two groups;
an unlinked attributed origin can still make publication attribution ambiguous.

A publication selection must explicitly include the native prerequisites its
analysis records freeze. Coordination v3 permits procedures, classification rules
and other measurement records in an `addresses` clause even though its kind
selector vocabulary does not list them. Include their actual held addresses and
required dataset declarations; selecting only the older analysis kinds does not
invent or export these prerequisites. Data bytes still require separate holding.

Adoption reevaluates mounted predecessors. Retirement is blocked by explicit
keep entries, required supersession chains, publication attributions, live
provenance or citations that require records in a predecessor. The provenance
closure includes world relations, spec/run/assessment/verification references,
frozen target dependencies, model and rule procedures, registers, calibration
assessments, measurement-record references and observed enrichment/procedure-input
digests. All matching dataset carriers count. Missing scientific references,
conflicting copies and unresolvable digests produce named dependency uncertainty
that blocks every predecessor's retirement. Rejected or retracted evidence can
remain part of frozen provenance.

Citation custody starts in the write corpus. A note's `about` addresses and
both endpoints of every coreference attestation count for the life of the
stored record. This includes negative and counterbalanced attestations. For
projects, questions, hypotheses, topics and themes, explicit query addresses
and closure anchors count from every standing local tip. A superseding local
revision can release a citation it drops. Divergent tips preserve their union
until repaired. A supersedes edge held only in a read mount does not release a
local tip for custody, even when the authoring resolver can see a newer standing
revision through that mount.

A citation keeps its addressed record readable. Reproducing a scientific
result or a view's selection needs separate provenance. Retirement checks the
stored spelling across the live corpora, including deprecated-ID resolution.
Two surviving copies agree when that spelling resolves to the same current
ID and record content in both. A spelling absent from every live corpus adds
no dependency. When a read fails or copies disagree, the reason names the
spelling and affected corpora and protects every predecessor that resolves
that spelling or whose own resolution failed. A malformed local citing record
or incomplete local scan blocks retirement globally.

`adopt` recomputes custody over its current live mounts after each transition.
A candidate can supply a copy after admission and mounting. `show` uses the
same live inputs and reports the same retention reasons.
A changed captured configuration refuses `config-stale` before retirement; an
already completed adoption stands. Restart with the current config and rerun adopt.
Terminal/departed corpus reconciliation records or reports the actual state rather
than reviving it. `keep` protects a pin; it does not edit its scientific records. Retirement does not preserve vocabulary
declarations reachable only through profile bindings; those may need explicit
re-declaration. Reads can still see the old session mounts until reopen, while
citing writes and publication refuse retired corpora. Running epoch alone does not
refresh a stale session's mounts.

## Registry and replay

Under `sharing_root`, science keeps replayable `pins/`, `pairs/`, `candidates/`,
`history/`, `follows.json`, and `exports.json`. Adopted corpora in `roots/` are
kernel-restored roots. Each root's head artifact is retained beside it as
`roots/<corpus-id>.head-artifact.v1` for verification of a reused fetched copy.
Transient copies live in `scratch/`.

The version 1 pin keeps its `corpus_id`, `marker`, `artifact`, `world`, `view`,
`source`, `fetch:{location,at,verdict}`, and `state`. States progress through
`fetched`, `admitted`, `mounted`, and `retired`. A pin keeps its original source
and first fetch. `history/` records every fetch and separate confirmation
observation with its session and ledger position.

`pairs/` records confirmation and original binding time for each world and
canonical location. `candidates/` records the provider-list digests that directly
recommended a pair in `via` and attributes the lists' own `via` claims separately.
Reading a binding joins the two projections by location. A direct bind keeps that
location's import history, and confirmation applies only to the bound pair.

The ledger is the authority. Offline replay orders its evidence by time, session ID
and position, and folds each phase before publishing its changed files and removing
projections with no evidence in that phase. If an event's prerequisite sorts later
within the same timestamp, replay waits for it. This includes a lifecycle event
whose pin has only been fetched from a different location so far.
Pin replay covers pins, pairs and history without reading side-artifact bytes.
Artifact replay covers follows, candidate imports and prepared or completed exports.
An import checks the matching retained follow even when the wall clock placed its
receipt later. When the import relies on a follow in its own session, that follow
must precede it in ledger position.
Default discovery hides a followed predecessor only when a followed successor has
the same location, kind and author. Older receipts remain addressable by digest.

Side artifacts are bounded to 4 MiB of canonical UTF-8 JSON. Before the ledger
appends the digest, installation syncs the object at
`operations_root/sharing-evidence/sha256/<sha256>` and the directory entries through
`operations_root` and its writable ancestors. Provision ancestors outside the
installer's write authority durably. Retain these objects with the ledger in backups.
Routine replay
checks referenced sizes and verifies the digest and schema when it reads an object.
A missing object, corrupt materialized bytes, or contradictory evidence refuses the
dependent replay with the invocation and subject. Interrupted empty ledgers carry
no evidence. Unreadable ledgers refuse reconstruction and name the session.

A session opening a legacy registry rebuilds pairs and history from the ledger under
an exclusive lock. It syncs the rebuilt files and directories before publishing
`projection.v2` and then removes the superseded `providers/` projection. Existing
pin files stay in place during the upgrade. If the upgrade stops before the marker,
the next open rebuilds again. Back up the ledger and sharing root before using the
new writer on a real store.

Historical sharing reports also retain presentation tails at
`operations_root/tails/<session-id>/<invocation-id>.json`. The dispatcher rebuilds
pin, artifact, and confirmation blocks in ledger order and appends that saved commentary. A missing file
means an empty tail. Losing a nonempty tail loses commentary and can stale a cursor,
while effects remain recoverable. The tail is neither kernel evidence, an invocation
close outcome, nor a cache recomputed from current state; exact replay requires it.

## Holding external bytes and current limits

`fetch` requires policy `fetch` and a dataset resolved through the session mounts.
Each invocation holds one resource at the existing dataset address. Use
`--resource NAME` with the exact declared name for a multi-resource dataset. A
single-resource declaration supplies the name when omitted. Fetch checks the
selected resource's pinned digest and the optional byte bound before writing to
`store_root`. Its source is an absolute local file or HTTPS URL. URLs use a
60-second timeout and at most five redirects. A tree uses an absolute local
directory in an attended session. A missing selection or digest mismatch refuses
before any holding is published. Earlier observations at other locations remain
standing. The dataset reaches Held when observations cover every distinct
declared digest.

After a confirmed refusal, correct the selection or source and use a fresh
invocation ID. If the outcome is uncertain and the original session is still
serving, retry the same inputs with the same invocation ID to recover the
recorded outcome. For an open invocation or an unavailable session, inspect the
ledger and holdings before issuing a fresh request. See
[replay and partial effects](sessions.md#replay-partial-effects-and-paging).

Catalog discovery, provider-list import, automatic follow/subscription, mirror
selection, signing and preservation workflows remain intended directions beyond
the current command surface. Their recorded designs remain historical intent;
their absence here neither supplies those commands nor abandons the goal. Current
use is explicit publish, provider binding, pin adoption and policy-controlled fetch.

## Failure and recovery

Read structured refusals and the ledger before retrying an uncertain effect.
An unfinished invocation is not proof of no effect. Restore/admission and permit
failures require the named kernel/operator remedy; registry replay cannot repair
scientific roots. Never edit pins or ledger lines to force progress. Reopen after
mount changes; resolve stale epochs before treating an evaluation as current.
