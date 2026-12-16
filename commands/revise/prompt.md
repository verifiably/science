Run `revise` to change a project, question, hypothesis, topic, theme, task or
decision by unpinned address; a shared view needs no selected project. An
inclusion is changed with `include`, not here. A topic must retain a non-empty body; a new query must
name at least one resolving address and have every closure anchor resolve.
Carried queries are not rechecked when renaming or editing prose. Fields not given carry over from the current revision; a
field the record's kind lacks refuses. Closing a task is `status` `done`
or `dropped`; `depends` replaces a task's dependencies and `clear_depends`
empties them. An address whose record has diverged into several standing
revisions refuses and names them; `repair` reconciles them into one, and
then every field must be given, since there is no single revision to
carry over from.

When editing from a prior read, supply `expected_revision` with the `uid` from
that same `record` result. A query replaces the entire field. Preserve every
clause outside the approved change. A stale revision refuses before writing.
Report the refusal. A new proposal requires a fresh read of the complete
record and authority for the change.
Never drop the guard or use `repair` to retry. Report the minted revision.
