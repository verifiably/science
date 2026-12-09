---
name: discuss
description: Use when critically discussing one question, hypothesis, topic, proposition, source or note in a science project, when asked for independent (double-blind) reasoning about one, or when a person wants to keep a thought they have narrowed as a question.
---

# Discuss

## Boundaries and preconditions

Write records only through science commands named here. Write no repository file,
make no commit, and edit no existing record. First check that science commands are
reachable and a project is selected. If either is missing, stop with a plain
message; tell the person to run `project-select` when needed, and never select a
project yourself. If a literature lookup needs quarry, first check that `quarry`
runs; stop if unavailable, without locating or installing it. Keeping a
question, below, is the one ending with its own preconditions.

Before reading text reporting results, follow the workspace's exposure policy in
its agent guide or protocol. If a paper's status is unresolved, stop at its
bibliographic metadata and say so; an accessible abstract is not permission.

## Read and choose a mode

Read an addressed focus with `record` and its surroundings with `project-show`.
Narrow a focus in words with the person to one claim or question before writing.
Read [discussion-structure.md](discussion-structure.md) for the sections and
failure checks.

- Standard: one critical analysis, deciding evidence, prioritised follow-ups,
  then synthesis.
- Q&A: when the person brings several specific questions, one focused answer and
  its support per question, followed by follow-ups and synthesis.
- Double-blind: only when the person asks for independent reasoning. Agree the
  focus; write and mint the agent's analysis with `note` before asking for or
  reading the person's draft. Then mint their supplied draft verbatim as a
  second note, identifying whose draft it is. Finally mint a synthesis naming
  both notes at their pinned revisions, with agreements, disagreements and points
  only one side raised. Use `record` on each minted id to obtain its pinned address.

If the person's draft is already in the conversation, say double-blind is no
longer possible and offer Standard. In the synthesis state the limit: record
order shows the agent's analysis was committed first; it cannot show what the
agent had seen before the session.

## Write the discussion

Use `note`, named `Discussion: <focus>`. For double-blind use
`Discussion (agent): <focus>`, `Discussion (draft): <focus>` and
`Discussion (synthesis): <focus>`. Every note body starts with the applicable
Focus line below. In the draft note, identify whose draft it is after that line, then include the complete
supplied draft verbatim in a labelled block, with framing outside the block:

- `Focus: coord:<address>@<revision>` — the pinned address `record` printed
  (`coord:<id>@…` for a shared question, hypothesis or topic).
- `Focus: <address> uid=<uid>` — a world record has no revision syntax; a source's
  uid persists across identifier corrections.
- `Focus: <the claim or question as narrowed>`.

Put a world focus and any source or proposition relied on in `about`.
Coordination focuses belong only in the body: `about` accepts world addresses.
Use unpinned addresses in commands and pinned coordination addresses in text.

## Attribution and wording

Label every statement as a named source's statement (address and reading depth),
a result already in the world (address), or the writer's own reasoning or
recollection. Model memory is orientation only, never a paper's evidence. Match
hedging to evidence: supports, suggests, is consistent with, one possibility is.
Store no strength or confidence grade.

Before writing about a published work, check for an existing source with
`record`. If it confirms the work's identity, use that source. For a known DOI
that still needs a cross-check, run `quarry search --doi "$doi" --json --allow-partial`
with the DOI name or `doi:` CURIE in `doi`. Read `coverage` and use verified
records in `results`.
A failed lookup leaves coverage unresolved. Run `quarry show` with a returned
provider ID if fuller metadata is needed. Use every confirmed identifier for
the same citable version together in world lookups. Compare titles after
normalising case, whitespace, markup and closing punctuation. A single
identifier cannot rule out an existing work recorded under a different
identifier.

If the index lookup returns no verified record and the DOI still needs a
cross-check, run `quarry show doi:<doi> --json`, with `doi:` prefixed once.

- Compare the registry title with the title being checked after normalising both.
  A non-empty match confirms identity. A mismatch or conflicting identifiers
  stop work on that paper. Treat an empty normalised registry title as missing.
- `not_found` means the DOI is unregistered. Report the supplied DOI as wrong
  or unconfirmed and resolve the identifier before proceeding.
- `metadata_unavailable` means the DOI is registered but usable metadata is
  unavailable.
- `rate_limited` or `upstream_failed` leaves identity unresolved. Report the
  provider failure and hold work on that paper until the lookup can be retried.

For `metadata_unavailable`, a missing registry title, or when no cross-check
route applies, proceed only on identifiers supplied and confirmed by the person.
Label identity as not cross-checked.

`quarry show doi:` supplies bibliographic metadata only. To quote an abstract,
fetch the exact representation and record its SHA-256, media type, URL and
the name of the field quoted.

## Keep this as a question

When the person has narrowed a thought to one question and wants to keep it,
whether they say so or approve its wording and stop, follow
[question-capture.md](question-capture.md) in place of a discussion note. It
records their approval with `decide`, then asks the `question` and places it
under the selected project with `include`, or adopts a standing question. It
can start with no project selected, and mints nothing until one is. Its
departures from the boundaries above are stated there and hold for it alone.

## Follow-ups and closing

List proposed questions and tasks in the note. Mint a `question` or `task` only
for those the person confirms. End with the addresses minted and anything that
could not be done.
