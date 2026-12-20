# Keep this as a question

The ending for a person who has narrowed a thought to one question and wants
to find it again. It leaves a decision recording their approval, the question,
and the question's place under the selected project: nothing else, and no
discussion note. A definition, background reading and tasks are separate, later
work that the person may never ask for.

## Rules

- A write follows the person's approval of an exact proposal, and that
  approval is recorded first, as a `decide` in the selected project. Your own
  judgment, a reviewer's message and an approval of different text are not
  approvals. A proposal that changes after approval has a new digest: ask
  again.
- A decision is recorded after a write it covers only when the project it
  belongs in did not exist yet. It then says `Retrospective` and why.
- With no person present, write the proposal file and stop. On a world its
  operator has declared disposable, a stand-in may approve for a rehearsal;
  each decision then names the stand-in as one.
- Leave out where the question came from unless the person asks for it.
  Before including a private thought id or a quotation, ask, each time: an
  earlier yes does not carry over.
- Write proposal files in a temporary directory outside every repository.
- Report a refusal verbatim and stop that path. Follow the recovery steps
  below for a changed question or project.

Capture alone departs from the skill's boundaries, in four ways: it may start
with no project selected; it restores a selection it cleared; it selects a
project whose creation the person approved; and it revises a project's
query only at the revision the person approved.

## Narrow and look

1. Narrow the thought with the person to one question, worded as they would
   ask it, in one sentence. If it holds several, agree which one is kept now
   and name the others in the closing as not kept.
2. Look for a standing question that already asks it. `views --kind question`
   lists every standing question only while no project is selected; under a
   selection it lists the project's own. With a project selected, read the
   project's own first. Then note the selected address from `project-show`,
   run `project-select --clear`, read the listing, and restore the same project
   at once with `project-select --target <that address>`, checking
   `project-show` afterwards. Restoring the person's selection is not choosing
   a project.
3. Read each candidate with `record` and show the person its name, address
   and body. They decide whether it is their question. If it is, go to "A
   standing question"; otherwise the question is new. When one candidate
   plainly matches and the project does not show it yet, put the proposal
   that would place it in the same message, so that one answer settles both.

## The proposal

A proposal is a text file holding exactly what will be written. Write it,
compute its digest with `sha256sum`, and show the person the whole text and
the digest. Their answer is the approval; keep their words. The world is the
`world:` line that `views` prints under a selection, or with `--project <any
project>` when none is selected; in a world with no project yet, write `World:
read once the project exists` and give it in the decision.

    Proposal: keep as a question
    World: <world>
    Project: <name> <pinned project address>
    Question: <the wording, exactly>
    Query: empty
    Body: <context the person wants kept, or none>
    Then: the question's body ends with a line naming the decision that
    records this approval, and the question is included under the project.

For a standing question the `Question:` line is its name and pinned address,
`Query:` and `Body:` are left out, and `Then:` reads "the question is included
under the project". A standing question that already selects records has its
own proposal, in its section.

`Body:` is context in the person's words. A follow-on question they want
remembered may sit there as context; it is kept as a question only by its own
capture. When one answer approves several proposals, finish them one at a
time, in the order shown: each decision, then its writes, before the next
decision.

## The decision

Record the approval with `decide --name "Keep as a question: <wording>"` and
this body. A new question has no address yet, so its Focus line is the
wording; a standing question's is its pinned address, and its decision is
named as its own section says.

    Focus: <the wording, or coord:<question>@<revision>>

    World: <world>
    Not retrospective: recorded before the writes it covers.

    The poser, on <today's date, read from the clock>, in these words:
    "<their approval, verbatim>"

    Proposal: sha256 <digest>. The proposal file is not kept in the world.

    What it covers: <one question with exactly this name and an empty query,
    and its inclusion under project <pinned project address>; or: the
    inclusion of <pinned question address> under project <pinned project
    address>>. It covers no other write.

A standing question's decision adds one line after `What it covers`: `The
question was already standing; this decision does not cover asking it.` Name
the poser only if they ask to be named. Quote only their approving words:
where those carry a private thought id or a quotation they have not asked to
include, leave that part out and mark the gap `[...]`. When one answer approved
several proposals, quote the words that approve this one, mark the rest
`[...]`, and add the line `The same answer approved <n> proposals.` A stand-in's decision
reads `A stand-in for the poser (<who or what the stand-in is>), in a
rehearsal on a disposable world,` in place of `The poser,`. Keep the `pinned:`
address the command prints.

## A new question

With a project selected and the proposal approved:

1. `decide` records the approval, as above.
2. `question --name "<wording>" --query '{"version": "science.view-query.v1", "clauses": []}'`
   asks it, with a body that is the approved context, if any, followed by a
   last line `Approval: <pinned decision address>`.
3. `include --address <the question's address>` places it under the project;
   without it a new empty question does not appear there. It writes a record
   of its own and leaves the project's revision where it was.
4. `views --kind question` lists it as `included`, and `record` shows the
   body's last line.

If a step fails, report what stands and stop: the decision and any question
already minted remain. Never ask the same wording a second time, which would
mint a second question; a missing inclusion is finished with `include`.

## A standing question

1. `views --of <address>` lists the projects that show it. If the selected
   project is under `shows` or `included`, the question is already there:
   write nothing and report its address.
2. `record --address <address>` shows its query. A query with no clauses
   selects nothing, and the question is adopted by inclusion: propose that,
   if it is not done yet, and on approval take the next steps. A query with
   clauses is placed by the rule, and the next section applies; no inclusion
   is attempted.
3. `decide --name "Adopt as a question: <its name>"` records the approval.
4. `include --address <address>` places it under the project.
5. `views --kind question` lists it as `included`.

If `include` refuses with `subject-not-empty`, the question gained a record
after it was read. Report the refusal and stop: the decision stands and names
the question. The next section says what would place it, as a new proposal.

## A standing question that selects records

The rule places such a question: a project shows it only when the project's
query selects one of the same records. Before proposing a revision,
check that `revise` accepts `--expected-revision`. If unavailable, stop with
the draft. Never substitute an unguarded write.

    Proposal: adopt a standing question that selects records
    World: <world>
    Project: <name> <pinned project address>
    Question: <its name> <pinned question address>
    Current query: <the project's query, complete>
    Proposed query: <the complete query after the change>
    Then: record the approval and revise the project query only if the
    project still stands at the revision above.

1. `record --address <project>` gives the current query, the project's
   `pinned:` address and its `uid:`. Use that same read for all three.
   Follow every continuation and stop if the query is incomplete.
   Keep every clause unchanged and add one clause naming a record the
   question's query selects, chosen with the person:
   `{"all": [{"addresses": ["<record address>"]}]}`. Check that the record
   resolves with `record` and satisfies the question's query. Exclude exposure
   events because naming one would claim it. If no record is known, stop
   with a draft and explain what is missing. Show the complete proposal
   and its digest for approval.
2. `decide --name "Adopt as a question: <its name>"` records the approval.
   Use the question's pinned address for Focus. Keep the standing
   question's line and replace the coverage paragraph with
   `What it covers: one revision of the query of project <pinned project
   address>, to: <the proposed query, complete>. It covers no other write.`
3. `revise --address <project> --expected-revision <approved project uid> --query '<the complete proposed query>'`.
   Use the unpinned project address and the uid from step 1. On
   `stale-revision` the decision stands but the revision did not land.
   Check visibility again. If still missing, read the new project, rebuild
   the proposal and get fresh approval before another decision and write.
   Use a new invocation id for the new revision.
4. `record --address <project>` shows every earlier clause and the new one,
   in whatever order the store keeps them, and `views --of <question>` lists
   the project under `shows`. If either check fails, report both results and stop.

## No project selected

Nothing is minted, because a decision has nowhere to be recorded. Narrow and
look as above, write the proposal with `Project: none selected`, and show it
back to the person as a draft. They then do one of two things, and capture
finishes in the same conversation with a proposal that names the project.

They select an existing project themselves, with `project-select`; `projects`
lists them. Never choose one for them, and never run the selection for them.

Or they approve creating one. The proposal gains `New project: <name>`, the
project's query and one line saying what the project is for. The query is
empty, with one exception: for a standing question that selects records it
names one of those records, chosen as in step 1 of that section, so that the
new project shows the question from the start. Use the same candidate checks
and stop with the draft if none qualifies. Omit `Current query:` for a new
project and say in `Then:` that the project is created with this query,
selected and its creation recorded retrospectively. On approval:

1. `project --name "<name>" --query '<the proposed query>' --body "<what it is for>"`.
   The empty query is `{"version": "science.view-query.v1", "clauses": []}`.
2. `project-select --target <its address>`. The approval to create the project
   covers selecting it, in this session only.
3. `decide` records the approval as the project's first decision. In place of
   the `Not retrospective` line it reads `Retrospective for the project, which
   had to exist before a decision could be recorded in it. Recorded before
   every other write it covers.` Its `What it covers` names the project and
   its query first, then whatever else the proposal holds.

Then continue at step 2 of "A new question", or step 4 of "A standing
question". For a standing question that selects records nothing more is
written: `views --of <question>` lists the new project under `shows`.

## Close

End with the question's address and pinned address; the decision's address;
whether the project shows the question (`included`, by shared records, or not
shown and which query would show it); the proposal file's path and digest; and
anything not kept. With more than one question kept, give these for each. Say how it is found again: `project-show` or `views --kind question`
under the project. Then stop. Offer, as later work, a small map of what is known and
where to start (`../seed-question/SKILL.md`) or a critical discussion of the question.
Start no definition, reading or task unasked.
