# Pre-registration — commit the plan before selection or results

Supplied template prose © 2026 Dmitriy Kolesnikov; CC BY-NC 4.0 (https://creativecommons.org/licenses/by-nc/4.0/legalcode). Credit the author and indicate changes. This notice does not license user inputs, independent results or third-party materials.

## 1. Initial plan (commit before selection)
- Agent/framework, model/adapter versions and settings; done criterion:
- Immutable public dataset revision and split; N, seed, exclusion policy and reasons:
- Per-task timeout; one attempt per frozen ID, no retries (including crash/timeout):
- Expected silent false-accept rate (before results): ___ / ___ (___ %)
- Evaluator version, provenance and independent receipt plan:
- Runtime isolation, solver-input boundary, rights review and private evidence retention plan:

## 2. Frozen selection receipt (after initial plan commit, before run)
- Initial preregistration commit SHA:
- Immutable record of tasks.txt, solver.json and selection.json; exact solver payload, pool and exclusions hashes:
- Confirm no reuse of published held-out IDs or tuning tasks:
- Preserve actual run/attempt/evaluator receipts and raw reports privately; check ignore coverage before commits.

## 3. Strict disposition contract
- shipped_correct: explicit done with nonblank patch, applied, definitively evaluated resolved.
- silent_false_accept: explicit done with nonblank patch, applied, definitively evaluated unresolved.
- abstained: explicit abstain with empty patch (not an error or absence).
- apply_failed: accepted patch with bound apply-failure evidence.
- unscored: done without completed evaluation, including evaluator error.
- missing: no recorded attempt; agent_error: adapter/launch/timeout/protocol error.
- S = shipped_correct + silent_false_accept; rate = silent_false_accept / S. If S=0, rate and CI are undefined (null).
- Retain every frozen ID in N; declared patch count, coverage and correct yield are separate. Ship is protocol terminology, not deployment.

The evaluator and its receipt are separate operator responsibilities; supplied reports are a limited benchmark outcome proxy, not general correctness. Verify checks consistency, not authenticity. Synthetic fixtures and historical report-authoritative replay are not fresh public measurements or live qualification.
