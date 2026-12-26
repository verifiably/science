---
name: study-design-power-floor-acknowledgement
description: Use when sizing a test or interpreting weak, null or boundary results, especially with subgroups, repeated measures, small samples or many comparisons.
---

# What effect can the test resolve?

Before a verdict-bearing run, compare the minimum detectable effect (MDE)
at the target power with the smallest effect that would change the decision.
Use the same units and scale for both. Give each contrast and subgroup its
own calculation. A design can detect large effects and still miss ones that
matter.

## Size the test

- Count independent units per group after planned exclusions. State the
  clustering, pairing, censoring or transition assumptions. For 800 visits
  from 15 independent participants, start with 15 participants and model
  the visits within them. Ten thousand bootstrap draws add no participants.
- Specify the estimator, variance model, effect scale, sidedness, family,
  multiplicity-adjusted threshold and target power. Give the noise source,
  uncertainty and limits of transfer. For Confirm follow
  `../research-handoffs/confirm.md` for sizing and calibration.
- Derive the MDE under that design. If an analytic calculation fails,
  simulate the full decision across plausible effects and nuisance values
  using justified noise estimates. Report the resolution and uncertainty.
  Simulation alone cannot supply the empirical noise estimate. For a
  precision goal, specify an interval-width target. For Bayesian inference
  include prior sensitivity.
- Declare in advance whether the calibrated test can support the prediction
  or only contradict it. If it can do neither, stop. Define equivalence
  bounds and the interval or test required for an absence claim in advance.

## Report what the data resolve

Reconcile actual independent counts and exclusions with the design. Report
the estimate and interval alongside the planned floor and meaningful effect.
Use the observed precision to qualify the conclusion. Never estimate power
from the observed effect to rescue a verdict.

| Result | Defensible report |
| --- | --- |
| Model or measurement checks fail | Name the failure and withhold interpretation |
| Interval includes both negligible and meaningful effects | Unresolved, even if the test is nonsignificant |
| Valid interval lies wholly inside the prespecified equivalence bounds under the approved rule | Evidence against effects of the stated magnitude |
| Directional criterion passes | Report only the claim the calibrated rule permits |

For example, with a meaningful difference of five points and an MDE of
eight, a difference near zero with an interval from −7 to +6 leaves
meaningful changes in either direction possible. More resampling cannot
settle that question. See [replicate counts](replicate-count-justification.md),
[bias and variance](bias-vs-variance-decomposition.md) and
[sensitivity arbitration](sensitivity-arbitration.md).
