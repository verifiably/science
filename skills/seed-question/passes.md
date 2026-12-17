# The passes

Each pass is optional and may be repeated on a later visit. Before any pass: the
permission covers it, the caps are set, and the unit check below is done for the units
it may touch. After any pass: its batches are recorded, and claimed on a shared world;
its writes read back; the project still shows the question (`views --of <question>`).

## The check before a look

Catalog titles, abstracts and sample tables can all reach a protected cohort. For each
unit the pass may touch, run "The unit check" in `../research-handoffs/SKILL.md` before
permission is given and again just before the look, on every route: governing chains,
the program's rules, aliases, overlapping samples, derived copies, sibling tasks and
the whole unfiltered `exposure-log`. An unresolved hold stops that look. Metadata the
program closes stays closed, even in Sketch.

## Definition

Offer the readings the question allows, what the person already knows or expects, and
what stays open. Keep every definition provisional: it can change after reading, and no
quantity, parameter or note is required. Write a `note` only if the person wants one.

Record prior knowledge that bears on the question as an `exposure-event` on the
`knowledge` channel, even if this pass is skipped. If the question narrows to a
different one, that one has its own address and names its parent: capture it under
`../discuss/question-capture.md`, and check that the permission covers the new focus.

## World

Find questions, sources, datasets and propositions that bear on this one: `views` and
`project-show` for the project's own, `record` with an identifier or an address for the
rest. Link to them from the map by address, and name the gaps.

Prefer linking to revising. Changing which records the question or the project selects
is a separate change: it needs explicit scope, a guarded write (`revise` with
`--expected-revision`) and the project to show the question afterwards. If placement
would lapse, leave the change proposed.

## Data

Read catalog entries and sample metadata only. Measured values stay closed to Sketch,
even for an open unit. For each promising source record what it covers, the number of
true units (donors, sites, epochs) and how that is known, what could not be
established, and possible overlap with data the project already uses. Use `source` with
the accession, or `dataset-declare` when the digests are known; declaring holds no bytes.

Draw no holdout by default. If a test that needs independent data is in view and data
are scarce, offer a reservation from metadata while nothing has been read. If it is
considered and declined, say why in the receipt.

### Reserving from metadata

1. State the eligibility criteria and when they were chosen, before reading counts.
   If counts came first, say so.
2. Search for aliases of each unit: parent and member series, the project id, and the
   same samples under other accessions; then up to ten title candidates per unit, by
   the depositing group or consortium with the tissue.
3. Establish shared identity only by donor identifiers with a verified common meaning,
   a documented crosswalk, or explicit provenance in the deposits. Matching age, sex or
   counts can flag a candidate. It never establishes one.
4. Keep every unresolved match protected, like a reserved unit, until the owner decides.
5. Show the roster: criteria, true unit, identifiers and aliases, overlap evidence,
   rule, the role of each unit, release conditions and who can release. Reserving needs
   the owner's explicit approval of that roster; a grant that does not name it does not
   cover it.
6. `source` or `dataset-declare` for each unit and alias that has no record, then
   `reservation-assignment` with record units. A later change is a successor that
   leaves every other hold in place. Never infer a release.

## Literature

Agree the queries and caps first. Titles are looks: count those returned and those
shown, and record the search even when it finds nothing useful.

Before searching or opening text, check what may reach each reader, titles included.
Ordinary mapping needs no clearance per article and no separate reader. Where the
program restricts indirect exposure, or a reserved cohort could appear, follow
[screening.md](screening.md) instead.

Read by the rules of `../research-topic/SKILL.md` and `../research-paper/SKILL.md`:
identity confirmed before citing, exact bytes, stated depth. Those skills also mint
sources, notes and topics as they go. Use their writing steps only for the kinds and
counts the permission names. For each work used, record its `source`, what was
actually read, what its authors report (as a report), its limits, and the cohorts it
uses where known.

Keep a list of articles that could not be reached, most useful first: title and
identifiers, why it matters, what blocked access, what was read instead. List
deliberate deferrals separately; they wait for a decision, not for access.

Log relevant recollection and possible training exposure as `knowledge`, marking what
is unknown. No log can list what a model learned, and an empty log proves nothing.

## Framing

Name one first action: why it matters, what it needs, what is missing, who can decide
it. Add others only if they help the person choose. Suggest tasks in the receipt; mint a
`task` only within the permission, with its dependencies, and name any owner outside
the project. Say which leads were set aside and why. A small map lives in the receipt
itself; write no separate note for it.
