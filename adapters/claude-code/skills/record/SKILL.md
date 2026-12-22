---
name: "record"
description: "Show one record in full: by address, or a source by identifier."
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

Show a record with exactly one way of naming it: an address, or one or more source identifiers. `doi` takes several DOIs, such as a journal DOI and an arXiv DOI, and `provider` takes one provider identifier, such as `arxiv:2401.12345v2`; any match on any identifier a source carries is reported, each source once. No match by identifier is an answer. For a source, read `correctable here` before considering `source-correct`. On a `source` or `proposition`, `source assertions` lists stored attributed readings across configured live corpora (inert in `belief`). Use the unpinned coordination address with `revise`.

On a source, `source coreference (live evidence)` shows direct held pairs, with
stored addresses, endpoint availability, balance, distinct evidence count and
attestation addresses. Open an attestation address to inspect its actor and
grounds. Only `positive` describes an attested pair of two exact current
sources. Report `historical-redirect`, `unavailable`, `contested`,
`negative` and `unassessed` as printed. Each direct identifier match keeps its
own source report, notes and assertions. A link lets you navigate to a peer.

On an assessment, compare the spec and run exposure standings, or report why
standing is unavailable. Missing events cannot establish that data were unseen.
Use `belief` with `chain` to inspect reservation standing.
