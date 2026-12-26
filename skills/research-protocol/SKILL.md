---
name: research-protocol
description: Use when adopting or reviewing a research protocol, reusing cohorts or earlier work, explaining exclusions, reserving independent units, or deciding whether a finding can count as confirmation.
---

# Research protocol v1

Make it possible to reconstruct which choices were still open at each
look. Return a draft or gaps from the supplied account. This skill reads
no measurements, runs no commands, writes no files or records and makes
no commits. Adoption grants no access.

## Adopt the protocol

Name this version, the program revision and date, question, independent
unit, eligibility and reservation rules, and who approves changes. Append
dated amendments with what was already known. Preserve approved versions.
Keep program choices local until a pilot shows their wider value.

Before building a component, ask whether it serves a domain or all programs.
If so, the program files upstream first with **beliefs** for record kinds
and belief policy, **science** for commands and skills, or **quarry** for
resource access. A temporary implementation names the upstream task and
the release that retires it.

## Choose the next look

Follow `../research-handoffs/SKILL.md` for permissions, the unit check,
record order and receipt. Existing restrictions stand. Sketch maps without
measured values. Explore requires owner approval of the exact read list
and purpose. Definitions may evolve with a log of changes and reasons.
A new exploration needs no advance cutoff or hypothesis.

Before fixing a Probe or Confirm method, show what Explore tried, why it
transfers and which separate units remain unseen. If the basis is missing,
return to permitted exploration. Leave test units closed.

- **Probe** spends unseen units on one descriptive estimate under an
  owner-approved pre-statement. It gives no assessment.
- **Confirm** requires independent reserved units, sizing, calibration,
  independent review and owner approval of the pinned handoff. Follow
  `../research-handoffs/confirm.md` through verification.

## Check the evidence

| Program responsibility | What Science and the kernel establish |
| --- | --- |
| Read heritage without importing it. Cite earlier work and decisions it influenced. Reconstruct from source bytes, release, checksums, transformations and environment. | `source` identifies a reference. `run` captures execution inputs. Neither validates an inherited conclusion. |
| Account for prior exposure across projects, including abandoned searches and failed attempts. Mark unknowns. | `exposure-event` and `exposure-log` document declared history only. Shared worlds also require the guarded `project-claim --expected-revision` procedure in `../research-handoffs/grant.md` for attribution. |
| Record every inclusion, exclusion and deferral. | No kernel check establishes roster completeness or justifies exclusions. |
| Require positive evidence of independence before approval and again before access. | `belief` accounts for recorded lineage and overlap. Separate roots may still share participants. `reservation-head` shows declared roles. Neither proves independence or blocks access. |
| Keep description separate from confirmation. Label permitted reuse of seen units as post-look. | `assess` applies the frozen rule and `verify` checks replay. Neither establishes prospective testing. |
| Name testing families per analysis. Fix selection, thresholds and rules before seeing any test result in the family. | `spec` freezes declared inputs, method, parameters and rule bindings. Review must check timing, code pins, search completeness and multiplicity control. |
| Never delete superseded specs. Preserve runs, failures and supporting files. Disclose what was seen before each change. | `spec --supersedes` adds a frozen record referencing its predecessor. It cannot establish when results became known. |
| Treat a refusal as a finding. Stop that path and report it verbatim with the step and available invocation ID. Reconcile effects before recovery. | Science returns a code, message and data. Earlier committed acts stand. A refusal supplies no scientific verdict. |

For input declarations follow Science's
[Labels, model outputs and prior looks](https://github.com/verifiably/science/blob/main/docs/exposure-and-reservation.md#labels-model-outputs-and-prior-looks)
and the [record trail](https://github.com/verifiably/science/blob/main/docs/exposure-and-reservation.md#the-record-trail-of-a-look-and-a-test).

## Audit a proposed test

- **Roster.** Separate eligibility from ranking. For each release give the
  source, access, counts, criteria and disposition with reasons. Reconcile
  counts at each filter. Identify dropped units, samples and features and
  explain each exclusion, including changes after a look.
- **Reservation.** Compare participants, sites, dates, aliases and derived
  copies. Document known, suspected and unresolved overlap and evidence
  of disjointness. Check all governing chains, every unfiltered exposure
  page and off-world history. Resolve uncertainty before reading. Apply the
  program's versioned rule. Opening reserved units for Explore requires
  owner approval and a successor `reservation-assignment` before access.
  Revisit affected decisions when evidence changes a role.
- **Family.** List datasets, outcomes, contrasts and variants read together,
  all attempts, follow-up rule, error control and what counts for or against
  the prediction. A family chosen after seeing results stays exploratory.
  Use `../study-design/SKILL.md` for safeguards, power and amendments.

For example, a predecessor ranked windows on release A. Release B has new
sample IDs from the same clinics. Record the ranking as exposure and keep B
closed while participant overlap is unresolved. A new accession or a split
after ranking cannot restore unseen data.
