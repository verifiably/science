---
name: "belief"
description: "Evaluate the shipped belief policy over one proposition and render the answer."
---

You are working over one world of governed records through the `science`
commands. The current project is chosen with `project-select`. A command
that enumerates the world reads through the selected project's query, and
sees the whole world when none is selected; a command given an identity
answers for that identity whatever is selected. Questions, hypotheses and
topics are shared across projects: asking one needs no selection, and a
project shows it when their queries select a record in common (`views`).
A task, decision or note needs a selected project; a fact does not. Corpus
writes are kernel acts that return their own records; session writes return
the selection they recorded. A write that mints a project, question,
hypothesis, topic, task, decision, note or inclusion prints the stored id,
then `address:` (`coord:<address>`, what `--address`, `--target`, `--project`
and a `Focus:` line take) and `pinned:` (`coord:<address>@<revision>`, for a
reference to that revision). Report refusals verbatim,
and never retry with altered inputs, repair, or write around one. Results are
budgeted: a truncated result ends with a cursor, and continuing with that
cursor is the only way to see the rest. A command's declared inputs are its
whole interface; there is nothing to reach around.

Run `belief` to inspect one proposition under the shipped policy. Supply `key`
when several assessed targets exist; an unkeyed read lists the ambiguity instead
of choosing or pooling targets. With one assessed target, the key is optional.
The report explains Belief, NoBelief or the kernel's refusal and acceptance policy.
Nothing is written.

Read the final evidence standing block for each assessment, including those
that failed admission. Compare exposure at spec declaration with exposure at
execution. Supply `chain` for the unscoped reservation at declaration and any
later flags. Report uncertainty as printed. Missing exposure records cannot
establish that a test was unseen.
