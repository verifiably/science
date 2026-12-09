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
- Report a refusal verbatim and stop that path. The one refusal with a way
  on is named under "A standing question".

Capture alone departs from the skill's boundaries, in four ways: it may start
with no project selected; it restores a selection it cleared; it selects a
project whose creation the person approved; and it revises a project's query
when the person approves that revision.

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
the digest. Their answer is the approval; keep their words.

    Proposal: keep as a question
    World: <the world: line of views under the selection>
    Project: <name> <pinned project address>
    Question: <the wording, exactly>
    Query: empty
    Body: <context the person wants kept, or none>
    Then: the question's body ends with a line naming the decision that
    records this approval, and the question is included under the project.

For a standing question the `Question:` line is its name and pinned address,
`Query:` and `Body:` are left out, and `Then:` reads "the question is included
under the project". A standing question that already selects records takes the
proposal under "The project's query" instead.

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
the poser only if they ask to be named. Keep the `pinned:` address the command
prints.

## A new question

With a project selected and the proposal approved:

1. `decide` records the approval, as above.
2. `question --name "<wording>" --query '{"version": "science.view-query.v1", "clauses": []}'`
   asks it, with a body that is the approved context, if any, followed by a
   last line `Approval: <pinned decision address>`.
3. `include --address <the question's address>` places it under the project;
   without it a new empty question does not appear there.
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
   clauses is placed by the rule: a project shows the question only when the
   project's query selects one of the same records. Tell the person so and go
   to "The project's query"; no inclusion is attempted.
3. `decide --name "Adopt as a question: <its name>"` records the approval.
4. `include --address <address>` places it under the project.
5. `views --kind question` lists it as `included`.

If `include` refuses with `subject-not-empty`, the question gained a record
after it was read. Report the refusal and continue with "The project's
query"; that decision then says the approved inclusion was refused.

## The project's query

This places a standing question that already selects records. It is one
proposal, with its own digest, approval and decision.

    Proposal: show a standing question under a project
    World: <world>
    Project: <name> <pinned project address>
    Question: <its name> <pinned question address>
    Current query: <the project's query, complete>
    Proposed query: <the complete query after the change>
    Then: the project's query is replaced by the proposed query.

1. `record --address <project>` gives the current query. The proposed query
   keeps every clause unchanged and adds one clause naming a record the
   question's query selects, chosen with the person:
   `{"all": [{"addresses": ["<record address>"]}]}`. The question's own query
   names the candidates.
2. Tell the person the limit before they approve. The write replaces the
   whole query and does not check that the query read in step 1 still stands,
   so a clause another session adds in between is dropped. On a world other
   sessions write to, they may prefer to keep the proposal as text and stop
   here. Nothing is then written, and the project does not show the question.
3. `decide --name "Show <question name> under <project name>"` records the
   approval. Its Focus line is the question's pinned address, and it covers
   one revision of the project's query, to the proposed text.
4. `record --address <project>` once more, immediately before the write. If
   the query differs from step 1, stop and propose again.
5. `revise --address <project> --query '<the complete proposed query>'`.
6. `record --address <project>` shows every earlier clause and the new one,
   in whatever order the store keeps them, and `views --of <question>` lists
   the project under `shows`. If it does not, the question selects nothing at
   present: say so and stop.

## No project selected

Nothing is minted, because a decision has nowhere to be recorded. Narrow and
look as above, write the proposal with `Project: none selected`, and show it
back to the person as a draft. They then do one of two things, and capture
finishes in the same conversation with a proposal that names the project.

They select an existing project: they run `project-select` themselves, or
name the project and tell you to run it. `projects` lists them. Never choose
one for them.

Or they approve creating one. The proposal gains `New project: <name>`, an
empty query and one line saying what the project is for. On approval:

1. `project --name "<name>" --query '{"version": "science.view-query.v1", "clauses": []}' --body "<what it is for>"`.
2. `project-select --target <its address>`. The approval to create the project
   covers selecting it, in this session only.
3. `decide` records the approval as the project's first decision. In place of
   the `Not retrospective` line it reads `Retrospective for the project, which
   had to exist before a decision could be recorded in it. Recorded before
   the question and its inclusion.` It covers the project as well.

Then continue at step 2 of "A new question", or step 4 of "A standing
question". For a standing question that already selects records, the new
project's query is not empty: it names one of those records from the start,
and `views --of` then lists the project with no further write.

## Close

End with the question's address and pinned address; the decision's address;
whether the project shows the question (`included`, by shared records, or not
shown and what was proposed); the proposal file's path and digest; and anything
not kept. Say how it is found again: `project-show` or `views --kind question`
under the project. Then stop. Offer a critical discussion of the question as
later work, and start no definition, reading or task unasked.
