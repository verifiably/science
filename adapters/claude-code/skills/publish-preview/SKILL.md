---
name: "publish-preview"
description: "Show what publishing a project's view would freeze, without writing anything."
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

Run `publish-preview` before `publish`, with the same `target` and `to`, to
see what the kernel would freeze: the selection by kind and every selected
record, whether its closure is complete, which records carry another
world's attribution, and which datasets' bytes the destination will not
carry. Both commands declare configured markerless roots as the installation's
own, including restored replicas; sharing-registry roots and roots holding a
publication marker remain carried inputs. Both read every configured mount to
classify ownership, refuse duplicate claimed carriers, and require exactly one
write mount; errors reading these inputs propagate. Kernel selection refusals
name the reason (for `closure-incomplete`, the missing records). Nothing is written.
