---
name: study-design-prereg-amendment-vs-fresh
description: Use when amending or superseding a pre-registration, changing the question, cohort, method or decision rule, or following up after a result is known.
---

# Amendment or fresh pre-registration

State in the opening sentence what anyone making the change had already
seen, including partial outputs, failed runs and the parent's result.
Give the parent ID, revision and date. Classify the question and the timing
separately. A new document cannot erase a look.

| Situation | Label and treatment |
| --- | --- |
| Same claim and contrast, corrected implementation before access | `amendment_before_results`. Explain the correction and repeat approval before the run. |
| Same question, revision informed by the parent's result | `amendment_after_parent_results`. Show which choices the result informed and limit the interpretation. |
| New claim, estimand or materially different outcome, exposure or unit | `fresh_pre_registration` for a prospective test on separate unseen units. Cite the parent and everything learned from it. |
| Changed analysis on units already accessed | `post_hoc_exploratory_followup`. Use this status even if the design change also has an amendment label. Preserve the original verdict. |

For example, correcting a unit conversion before access can preserve the
question. Switching to a secondary endpoint after the primary disappointed
changes the question. Report the switch on the same data as exploratory.
An independent test of that endpoint needs a fresh handoff.

## What carries forward

For each part mark inherited, revised, dropped or added. Cite unchanged
sections and give the change and reason for every other row. Cover the
question, units and exclusions, metric, model, candidate family, controls,
sensitivities, verdict rule and outputs. State whether the change narrows,
replaces or only contextualizes the earlier proposal. Identify what remains
locked. Recompute the [power floor](power-floor-acknowledgement.md) when
counts, contrast or estimator change. Revisit calibration and
[sensitivity arbitration](sensitivity-arbitration.md) when a check changes
role.

Before test access, follow `../research-handoffs/confirm.md` for a changed
Confirm. Recheck the Explore basis and units, obtain independent review of
material changes, verify fixes, refresh pins and obtain the owner's approval
of the exact revision. Record the revised decision and grant before other
writes. For an amended, already minted spec use `spec --supersedes` under
that approval. Keep all earlier specs, runs and verifications.

After access, stop and log the look even if no verdict was computed.
A changed analysis needs its own permission. A fresh Confirm also needs
independent reserved units. The kernel records the spec relationship.
The author is responsible for the timing label and its evidence.
