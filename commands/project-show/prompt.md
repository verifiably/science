Run `project-show` to see one project: the selected one, or the one named
with `project` for this call only, which leaves the session's selection
where it was. It shows the project's address, standing revision, name and
canonical query, then its records — open tasks first, then the questions,
hypotheses, topics and themes it shows, plus decisions, notes and closed tasks —
each with its address. With
nothing selected and no project named it refuses; select one with
`project-select` or name one.

With `full` false it prints the overview instead: the project's body, its address,
when it was last revised and a one-line summary of its query; open tasks; the views
it shows; the five newest record changes, newest first, with their UTC time; and
counts of decisions, notes and closed tasks in place of their rows. A query summary
that starts `any of:` lists alternatives: a record any one of them selects is in the
project. When the views could not be evaluated, `recent` says it covers the project's
own records only. The overview omits the canonical query and the standing revision.
The summary counts each distinct explicitly claimed address once across all
claim clauses. Check the full query for membership. For the exposure events the query claims, run `exposure-log` with `claimed`.
