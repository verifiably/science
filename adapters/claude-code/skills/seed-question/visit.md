# Outline, permission, batches and receipt

## The outline

Write it as a file, compute its digest with `sha256sum`, and show the person the whole
text and the digest. Their answer is the approval; keep their words. A changed outline
has a new digest: ask again.

    Sketch outline: <task>
    Question: <wording> <coord:<question>@<revision>>
    World: <world, or files only>
    Project: <name> <pinned project address>
    Why now: <what the person wants to decide or know>
    Passes: <definition | world | data | literature | framing, those agreed>
    Sources and caps: <each catalog or index; queries, titles and texts at most>
    Not read: measured values; <reserved or closed data near this question, with
      aliases>; <text the program's policy closes>
    Checked: <the unit check: chains, assignment addresses, UTC time>
    Readers: <who may read what; a separate reader only where required>
    Writes: <each kind, with its count or bound, the receipt included>
    Limits: <time, compute, spend>
    Ends: <the earliest of a stated limit, a change of stage, the task closing>

**Capture and a visit together.** When the question is not kept yet, show the exact
capture proposal and this outline in one message, each with its digest. One answer may
approve both if it says so. Then capture first, with its own narrow decision; put the
question's pinned address beside the outline when recording the grant, which is a second
`decide`, before any look it covers. An answer that approves the wording only ends there.

## The grant

On a shared world, record the permission with `decide --name "Grant: Sketch visit,
<task>"` and the body in `../research-handoffs/grant.md`, with these lines:

    Stage entry: Sketch, entered <UTC time, read from the clock>
    Handoff: sha256 <digest> (Sketch outline). The file is kept at <location>.
    Reads: <the outline's sources, caps and exclusions>
    Inputs to hold: none
    Writes: <the outline's kinds and bounds; each exposure event's claim in the
      project's query; the closing receipt>

Keep the `pinned:` address it prints: every event cites it. The grant covers only what
it names. A reservation, a release, any other change to a project's or the question's
query, and a private origin each need their own explicit words. A later visit needs a
new grant. On the same task it adds `, visit <n>`, counting from 2, to the grant's name
and to the receipt's.

**Shared-world amendments.**
Any approval given during the visit is a new `decide`, recorded before the act it
covers: a wider outline, a reservation, a query change. It quotes the owner, names the
grant it adds to and the digest of what was approved, and goes under `Amendments` in the
receipt. Revise no decision.

Off a shared world, record each approval on the task, in the owner's words, with the
digest. Even on a disposable world, record reservation approval with `decide` in that
world before reserving, as [passes.md](passes.md) specifies. If rehearsing the shared
route, also follow the grant and amendment rules above and say who stands in for
the owner.

## Batches

Fix a batch's bounds before looking. One batch is one observer's compatible looks under
one question, one permission, one channel and one purpose. Two observers make two
events, prior knowledge included. Start a new one when any of
these differs, when the effect or a restriction differs, at a pre-statement or a spec,
and before using one search to choose the next.

Write the account as the work proceeds: who and when, the exact queries and choices,
the sources and units reached, how many candidates were returned, shown and considered
and which, what found nothing, what was abandoned, and why anything was followed. Say
whether a look read catalog entries, titles, abstracts or full text.

On a world each batch is one `exposure-event`, whose own command guidance gives the
payload's rules. Its `evidence` carries the pinned question, and the pinned grant where one
was recorded. With no grant, put the task and the outline's digest in the account. The
`read` channel names at least one `source:` or `dataset:` subject, so mint or find those
records first. A look whose hits or files have no record, or a search that found
nothing, goes on the `knowledge` channel with no subjects and its whole account. Units
are listed only where a look reached them. The effect follows the program's rule for
that kind of look, whoever made it; where the rule is silent, write `exposing`. Prior
knowledge of a result and a screening reader's reading are `exposing`.

    {"schema_version": 1, "title": "<what was looked at, and when>",
     "facet": {"channel": "read", "subjects": ["source:<digest>"], "units": [],
               "effect": "<exposing, or non-exposing under the program's rule>",
               "class": "<catalog-metadata | title-search | abstract | full-text>",
               "account": "<the batch account>",
               "observer": "<person or model>", "observed_at": "<UTC second or day>",
               "propositions": [],
               "evidence": ["coord:<question>@<revision>", "coord:<grant>@<revision>"]}}

Sort `subjects` and `evidence`. On a shared world claim and verify each event by
"Claim each event" in `../research-handoffs/grant.md`. Until that check passes, use
nothing from the batch outside it, and start no further look.

## An interrupted visit

Follow "Resume an interrupted claim" in `../research-handoffs/grant.md`. Read the whole
unfiltered `exposure-log`, match the evidence tokens and the account, and use the
original event even if another project already claims it. If the grant has ended, if two
events could be the one, or if a check fails, stop and report; repair needs new
permission. A look that was never recorded is reported as missing: a record written
later cannot show when it happened.

After the grant has ended, a repair is a later visit. Ask for it with the ordinary
outline: `Passes: none; repair and close`, no sources, and under `Writes` the missing
claim, by its event's address, and the receipt. Its grant's `Earlier work` line names
the event and the visit that recorded it, and ends "this grant covers its claim and
the receipt only". Its receipt closes both visits, giving `Grant` and `Ended by` once
for each, as "Close the visit" in `../research-handoffs/grant.md` says. Other unfinished
visits met on the way are not yours to repair: list each under `Outstanding` with its
owner, and tell the person.

## The receipt

Close with `note --name "Visit closed: Sketch, <task>"` in the grant's project, checking
`project-show` first; for files only, the same text goes on the task. Put sources and
datasets it relies on in `about`.

    Focus: coord:<question>@<revision>

    Grant: <pinned grant address, or where the approval is recorded>
    Amendments: <pinned addresses, or none>
    Ended by: <the next choice is clear | the repair is done | a stated limit | a
      change of stage | the task closing | interrupted after <UTC time of its last
      record>; closed by this receipt>
    Earlier visits: <pinned receipts still standing, and each statement of theirs
      this visit settles, corrects or overtakes, quoted; or none>
    Supersedes: <pinned address of the receipt this replaces, with every change of
      wording; or none>

    What we know: <short, each statement with its source and how deeply it was read>
    What could be examined: <candidates, true units, limits, overlap, role>
    Passes: <each pass run: what it looked for, counts, what it found, what it set
      aside and why; each pass not run: not run>
    Not reached: <articles, most useful first: identifier, why it matters, barrier,
      what was read instead>
    Deferred: <what waits on a decision, and whose>
    Reservation: <assignment address | considered and declined, because | not
      considered>
    Records:
      - <address> <kind>: <what it is>; claimed: yes | already claimed | repaired |
        outstanding | n/a
        Verified project: <coord:<root>@<revision> from the matching reads for a verified event, otherwise n/a>
    Outstanding: <each obligation, with its owner; or none>
    Next: <one action, why it matters, what it needs, who decides>

The receipt adds the map to the one in `../research-handoffs/grant.md`; write no second
receipt. List every event, those with no subjects included. A capture on its own needs
no receipt: its decision and question are the record.
