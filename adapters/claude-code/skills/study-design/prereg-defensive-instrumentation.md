---
name: study-design-prereg-defensive-instrumentation
description: Use when pre-registering a test that selects a winner, depends on frozen inputs, shares features with its criterion, risks batch confounding or could return an implausibly strong result.
---

# Safeguards before a test

Design these checks on permitted Explore data, synthetic cases and allowed
metadata. Follow `../research-handoffs/SKILL.md` for the Explore basis and
access limits. Never open held units to prepare a freeze. The analysis
workflow must implement these checks. A successful `spec` alone supplies
none of them.

## Check what the contrast measures

Before freezing, cross-tab the intended biological contrast against
submission and batch, platform, library depth and cell or sample count.
Count independent units in every stratum. Inspect missingness, sparse
cells and within-stratum variation. For continuous axes compare distributions
by group. Record unavailable axes and their consequences.

For example, all cases might come from one submission and controls from
two. Check how many comparable controls remain within the first submission.
Choose an adjustment, restriction or held-out stratum in advance where the
contrast is estimable. If submission fully determines group, adjustment
cannot recover a within-submission contrast. Redesign or stop. Strong
prediction and negative controls cannot establish separation.

## Lock the inputs

1. **Universe.** Pin source versions and digests, the independent unit,
   inclusion and exclusion rules, and a canonical sorted, unique list of
   eligible IDs with its count and SHA-256. Preserve the exact bytes.
   Rederive and compare at runtime before scoring. If membership depends
   on information closed until access, freeze the permitted input roster
   and deterministic filter instead. Record and reconcile the resulting
   membership during the approved run. If the design requires a precomputed
   list that cannot be obtained within permission, stop.
2. **Candidates.** Before computing any test score, freeze every candidate
   definition, including transformations, tuning, windows and feature sets.
   Pin each snapshot by digest in a versioned manifest and pin that manifest
   in the handoff. Load only that set. Stop on missing, extra or altered
   candidates. Account for earlier searches separately.
3. **Decision.** Name the family, statistic, direction, tie handling,
   error budget, calibration, winner rule and mandatory checks. Pin workflow
   and environment separately from the spec. Test each branch on invented
   inputs before review.

## Calibrate the search that will actually run

If the test selects the best of N candidates, compare that best score with
a **best-of-N permutation null** when the null allows exchangeable units.
Freeze the permutation scheme, seed, count and tail. Preserve grouping,
pairing, blocks and repeated observations. If exchangeability fails, use
a justified alternative calibration or withhold the verdict.

For each permutation, use the same shuffle for all N, repeat every adaptive
step including fitting and selection, and retain the most extreme score in
the declared direction. For a larger-is-better score and B random shuffles,
use `(1 + count(null maxima >= observed maximum)) / (B + 1)`. Reverse the
inequality and take minima for smaller-is-better. Check resolution with
[replicate-count justification](replicate-count-justification.md).
Testing one winner frozen from a separate exploration on independent units
can be a single test. Reopening the search on those units changes the family.

## Challenge a win

If any candidate shares inputs with the scoring criterion, lock a second
score excluding **all** features derived from any candidate's inputs.
Recalibrate the search for this reduced set. Require the same candidate
to pass both rules. A primary-only win is suspect for leakage. If no
independent features remain, redesign. Even one candidate can leak.

Precommit numeric limits and actions for suspicious results. Check input
hashes and software versions before scoring. Halt on drift, collapsed null
variance, impossible metric values or separation beyond the declared ceiling.
Preserve the failure and any exposure. Audit before interpreting the result.

| First condition met | Decision |
| --- | --- |
| A runtime check trips or a required check is missing | Halt and investigate |
| Family criterion fails | Apply the calibrated negative or inconclusive rule |
| No unique winner | Report the tie under the locked rule |
| Required leakage check fails | Withhold support and report the discrepancy |
| All checks pass | Apply the approved decision for that winner |

Adapt the table to cover every outcome before access. Never move a limit
to pass a result. See [amendments](prereg-amendment-vs-fresh.md),
[sensitivity arbitration](sensitivity-arbitration.md) and
[power floors](power-floor-acknowledgement.md).
