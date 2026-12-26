---
name: seed-question
description: Use when a person asks what is already known, what data exist or where to start on a question their science project keeps, when they come back to settle one uncertain part of that map, or when a Sketch visit needs its outline, grant, passes, receipt or a cold resume.
---

# Seed a question

Make a small map around a question the project already keeps: what is known, what
could be examined, what is missing, and a useful next action. This is work in the
Sketch stage. It reads no measured values, tests nothing and adds nothing to
`belief`. Every pass is optional, and so is the whole skill: keeping the question
can complete Sketch by itself.

## Start here

| The person says | Do |
| --- | --- |
| "Keep this question." | Follow `../discuss/question-capture.md` and stop. |
| "What could we start with?" | Offer one small visit, below. |
| "That dataset seems promising." | Return for just the unresolved part, as a new visit. |
| "Let's choose a cutoff." | Leave pilot eligibility to the next visit. Follow “Leaving Sketch” below. |
| "Let's look at the values." | Close the visit. Follow `../research-handoffs/SKILL.md`. |

The skill starts from an addressed question. If the question is not kept yet, capture
it first; when the person wants both at once, one answer can approve both, as
[visit.md](visit.md) says. Approval of a wording alone ends at capture.

## Boundaries and preconditions

Write world records only through the science commands named here, by their
declaration names. Revise no record except a project's or the question's query: the
project's to claim an exposure event, either one to make a change the permission
spells out. Supersede a reservation
assignment only as [passes.md](passes.md) says.
Outlines, batch accounts and drafts are files where the task keeps its analysis,
never in the science repository; commit nothing. Keep stage declarations and decisions
made off a shared world on the visit's task in the workspace's tracker.
Reservation approval also needs a pinned `decide` in the world where the units are reserved.

Before the first look or write, check that science commands are reachable and, on a
world, that `project-show` shows the intended project and the `world:` line `views`
prints names the intended world. If not, stop with a plain message and ask the person
to run `project-select`; never select a project yourself. On a shared world, check
that `project-claim` accepts `--expected-revision` for event claims. Stop if
unavailable. Separately approved general query changes still require guarded
`revise` with `--expected-revision`. If the
visit includes literature or a catalog quarry serves, check that `quarry` runs,
without locating or installing it.

Read the workspace's exposure policy in its agent guide or protocol before any title,
abstract or catalog page. Where the program restricts indirect exposure, articles
follow [screening.md](screening.md). If the question came from a private thought, leave that
origin out. Before including a private thought id or a quotation from one, ask, each
time; mark text you left out.

With no person present, write the outline and stop. Your own judgment, a reviewer's
message and an approval of different text are not approvals. On a disposable world a
stand-in may approve for a rehearsal; every decision then says so.

## The visit

    visit = open ; pass* ; close
    pass  = check ; (look ; record ; claim on a shared world ; verify)* ;
            summarize ; write what is covered ; check the result

1. **Declare the stage** once on the task, as `../research-handoffs/SKILL.md` says:
   `research stage: Sketch — <reason>`. Resume from the task's own note.
2. **Read the thread back** with the reading order in [resume.md](resume.md). Include
   the notes other sessions left on the project and the task since the last visit;
   nothing announces them.
3. **Agree a small outline** from the template in [visit.md](visit.md): the passes, the
   sources to search, the caps and the end. A good default is what the project already
   knows, one catalog query and one literature query, at most ten titles each, and two
   abstracts if the policy permits them.
4. **Get permission** for the whole visit at once. On a shared world that is one
   `decide` grant; [visit.md](visit.md) gives its body. Within its bounds ask for
   nothing more per pass, per batch or at the close.
5. **Run the passes** agreed, from [passes.md](passes.md), in any order. After each,
   check its writes and that the project still shows the question.
6. **Stop** when the next useful choice is clear, leaving room within the allowance to
   record the last batch and close.
7. **Close** with one receipt covering every pass, from [visit.md](visit.md).

If the person asks for a review, have the reviewer check the combined map once and verify
the corrections with you. Sketch needs none by default.

| Pass | Answers | May read | Leaves |
| --- | --- | --- | --- |
| Definition | What could the question mean? | The conversation, the world | Alternative readings, all provisional |
| World | What does the project already hold? | World records | Useful addresses, and gaps |
| Data | What could be examined? | Catalog and sample metadata | Candidates, limits, possible overlap; on request, a reservation |
| Literature | What has been reported? | Titles, then text the policy permits | Sources, what was read, cohort use, articles not reached |
| Framing | What would be worth doing first? | What the visit found | A first action, what it needs, who decides |

## Seven laws

1. **Approve before effects.** Nothing is looked at or written before the permission
   that covers it, except that a new project precedes its own first decision. The stage
   note, the thread readback and the unit check are preparation and need no grant.
   Preparation reads records about data, never its pages or files.
   Reading world records is not a look at data and mints no event. A record that
   reports results on protected data is closed like its article. List what mattered in
   the receipt. If a record reveals a result on possible test units, list the result
   and the units in the receipt for the next unit check.
2. **Account for every look** in its batch before using it outside that batch.
3. **Respect existing roles**, aliases included. A correction never opens a unit.
   Closed means no command reads the contents: not a count, a search or a conversion,
   even when its output is discarded.
4. **Keep the program's readers separate** wherever its rules require it.
5. **Leave the question recoverable** after each pass, from the world alone.
6. **Supersede by name.** A replacement names the old record at its pinned address,
   lists every change of wording, not only those of substance, and says which record
   is current. The current one must be findable from the thread.
7. **Verify each claim** in the intended project before relying on the event. Recover
   the original event once; never mint it again.

## Routes

- **Shared world:** any world its operator has not declared disposable. One bounded
  grant covers one visit on one task.
- **Disposable world:** no grant. Keep the same accounts and limits, and close a visit
  with the same receipt as a `note`. Save its events before it is discarded.
- **Files only:** no world write. Batch accounts and the receipt go with the task. A file
  draft has no world address, and a cold resume from the world cannot find it.
  Copying held datasets out of a shared world needs no shared-world grant on this
  route, under the export rule in `../research-handoffs/SKILL.md` ("Which world"):
  the unit check and the owner's approval of an outline that names each export come
  first, each export enters the batch account, and measured values in the copy stay
  closed.

## Leaving Sketch

Close Sketch before choosing pilot inclusion rules or cutoffs for real data,
even before opening a table. Follow the pickup rules in
`../research-handoffs/SKILL.md`. A new pilot starts in Explore. Preserve a
continuing study's protocol. Probe and Confirm each need an Explore basis
on separate comparable units. A catalog or map alone cannot supply it.
If preparation is missing, propose a return to Explore on permitted data
or leave the freeze pending. Start no new visit unasked.

Carry forward the history of looks and prior knowledge. Permission ends with the
visit. Choose the destination's handoff in
`../research-handoffs/SKILL.md`: Explore writes its own read list, Probe its
pre-statement, Confirm its reviewed and sized handoff. Say what this visit saw that
bears on it, and which published results on candidate test units are already known.
Include results learned from world records and the units they concern, even when
unpublished. Carry them from the receipt into the next unit check.
Write no holdback statement for Explore. If only one dataset exists and a test on it is
foreseen, say so now: it is split before any value is read, or an independent test will
need new data.

## Close and report

End with the question's address, the receipt's address, what each pass found, what was
left out and why, articles that could not be reached, and the next action with who
decides it. Start no further stage, pass or task unasked.
