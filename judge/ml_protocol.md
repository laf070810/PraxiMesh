# Bounded CPU model training protocol

In `python-ml-linear-v1`, learners fit an affine model in a CPU sandbox. The
controller uses the returned coefficients to predict held-out values and
compute the score. Learner code runs only in WASI. The controller never
deserializes a model or accepts a score from the learner.

The starter catalog includes `train-linear-model`. It uses the Python standard
library and lets learners choose their optimizer.

## Contract

Common immutable ProblemVersion fields remain the content owner's concern. This
module additionally requires `language="python"`,
`evaluator="python-ml-linear-v1"`, `model_kind="linear-regression-v1"`, and an
ASCII Python identifier in `function` (the supplied task uses `train`). The learner
implements `train(features, targets)` and returns exactly
`{"weights": [number, ...], "bias": number}`.

Each of 2–8 scenarios has exactly these keys:

```json
{
  "name": "public scenario name or private identifier",
  "public": true,
  "train": {"features": [[1]], "targets": [3]},
  "holdout": {"features": [[2]], "targets": [5]},
  "thresholds": {"mse": 0.001, "mae": 0.03},
  "dataset": {"id": "versioned-data", "revision": 1, "seed": 11, "digest": "64 lowercase hex"}
}
```

The shortened matrices above illustrate the structure; valid splits have 4–128
rows, 1–8 columns, and matching target counts and dimensions. The scenario set
must contain both public and hidden scenarios. Feature rows must be unique
within and across the two splits. All feature/target/model values are finite
JSON numbers of absolute value at most 1,000,000; bool is rejected. Thresholds
are finite nonnegative numbers at most 10^12. Dataset IDs are lowercase slugs,
revisions are positive 31-bit integers, and seeds are unsigned 32-bit integers;
bool is rejected in all these integer fields. Dataset (id, revision) pairs and
scenario names are unique. A complete UTF-8 JSON content item is at most 1 MB.
Source has the existing 20,000 character limit. No package upload, native model,
pickle, external file, or executable artifact is accepted.

`dataset.digest` is SHA256 of UTF-8 canonical JSON for this object:

```text
{"dataset": {"id": ..., "revision": ..., "seed": ...},
 "train": {...}, "holdout": {...}}
```

Canonicalization uses `sort_keys=True`, `ensure_ascii=False`, `allow_nan=False`,
and `separators=(",", ":")`. It excludes the digest itself. Actual rows and
labels are bound, not only the seed. Seed records provenance and is not accepted
from the learner as evidence. Thresholds and the complete contract remain bound
by the enclosing immutable ProblemVersion digest (the existing content digest
has different whitespace; do not confuse the two hashes).

## Scoring and privacy

All scenarios, including hidden ones, are validated before the first execution.
Each sandbox invocation receives only training features and targets. It receives
no holdout features/labels, expected model, threshold, dataset metadata, or name.
The host computes predictions with the validated coefficients, MSE and MAE from
the actual held-out residuals. Both error thresholds must pass. Invalid models
are `wrong_answer`; actual sandbox failures retain their failure category.
Invalid owner content or unavailable execution is a platform error and must
remain `internal_error` at the worker boundary. Lease cancellation propagates
before the next scenario. Run executes only public scenarios. Each invocation
uses a fresh guest and the existing per-call fuel/memory/output/wall-time limits;
the protocol is bounded to eight calls, and introduces no timing-based ranking.

Results retain verdict/passed/total/elapsed_ms/public_cases, adding
`assessment={kind:"linear-regression-v1", metric_version:"mse-mae-v1",
visibility:"public-cases-only"}`. Only explicitly public scenarios include
host-computed `metrics={mse,mae}` and `thresholds={mse,mae}`. No raw returned model,
training/holdout rows, hidden per-case metrics, hidden names or dataset IDs are
stored in feedback. The existing passed count can reveal a failure position as
in other evaluators; it is not a private aggregate model score. `elapsed_ms` is
diagnostic and cannot be interpreted as a fair speed rank on the shared host.

The sandbox decodes each reply with `judge.stdio.parse_output` before
constructing an execution result. Reject duplicate keys at every level,
NaN/Infinity, exponent overflow, excessive depth or node count, trailing
output and malformed envelopes. Once a permissive decoder collapses duplicate
keys into a Python dictionary, the validator can no longer detect them.

## First dataset and validation boundary

The dataset contains six deterministic scenarios, two public and four
hidden, covering one/eight dimensions, nonzero intercept, negative coefficients,
shifted/scaled inputs, and two noisy scenarios. Noisy labels use bounded fixed
LCG32 noise, with MSE≤0.003 and MAE≤0.06. Noiseless thresholds are MSE≤10^-12 and
MAE≤10^-6. The reference fits a centered least-squares system with pivoting using
only the training split. The score describes predictions on these specific held-out rows. Estimating
population risk or confidence across datasets would require a separate study.

## Testing and integration

Unit tests cover scoring, privacy and malformed inputs. The WASI tests run the
reference solution, six targeted incorrect programs and cases that exhaust
resources. They check that held-out data stays on the host and reject forged
messages. `scripts/ml_acceptance.py` records this standalone run and requires
the strict decoder.

`judge/evaluator.py` dispatches the task. `core/content.py` validates the
problem against its schema and keeps each revision and digest immutable.
`judge/sandbox.py` includes `judge/ml.py` and the shared decoder in the
policy digest. Rerun worker checks whenever that policy changes.

For Web, API and CLI changes, check the model format and host-computed MSE
and MAE on public examples. Expose only the public training and holdout rows.
Keep hidden rows and reference code private, including in exports and shared
results. Test Run and authenticated Submit separately, then check leases,
error handling, export, deletion, version and environment matching.
[Site tests](../docs/acceptance-c.md) cover the interaction with the worker.
