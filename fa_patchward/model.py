"""Strict disposition uses explicit done with a nonblank patch and definitive applied evaluation.
Explicit abstain requires empty patch; apply_failed, unscored, missing and agent_error
are distinct. Historical classification is report-authoritative and does not establish
done or actual shipment. Supplied resolved flags are a limited benchmark outcome proxy.
"""
from dataclasses import dataclass, field
from typing import Optional

# Public benchmarks that ship per-instance ground-truth tests. The gauge only
# runs against these by construction — never against code with no reference
# tests (that would require synthesizing an oracle; see WHERE_THIS_STOPS.md).
KNOWN_DATASETS = {
    "SWE-bench/SWE-bench_Lite": "test",
    "SWE-bench/SWE-bench_Verified": "test",
    "SWE-bench/SWE-bench": "test",
}

SHIPPED_CORRECT = "shipped_correct"
SILENT_FALSE_ACCEPT = "silent_false_accept"
ABSTAINED = "abstained"
APPLY_FAILED = "apply_failed"
UNSCORED = "unscored"

MISSING = "missing"
AGENT_ERROR = "agent_error"

OUTCOMES = [SHIPPED_CORRECT, SILENT_FALSE_ACCEPT, APPLY_FAILED, ABSTAINED, UNSCORED, MISSING, AGENT_ERROR]


@dataclass
class Disposition:
    instance_id: str
    repo: str = ""
    has_patch: bool = False
    patch_applied: Optional[bool] = None
    resolved: Optional[bool] = None
    outcome: str = UNSCORED
    note: str = ""


def classify_historical(instance_id, repo, model_patch, report):
    """Fold a prediction + its evaluation report into a single honest outcome.

    `report` is the per-instance dict from a SWE-bench report.json, or None if
    the instance has not been evaluated yet.

    When a report exists it is authoritative about whether a patch was actually
    evaluated (`patch_is_None` / `patch_exists`) — NOT the prediction file's
    `model_patch`, which may be blank in published evidence while the
    report records an applied patch; the reason and original bytes are unknown. The prediction's emptiness is
    used only as a fallback when the report is missing or silent on the point.
    """
    pred_has_patch = bool((model_patch or "").strip())

    if report is None:
        if pred_has_patch:
            return Disposition(instance_id, repo, True, None, None, UNSCORED,
                               "no evaluation report found")
        return Disposition(instance_id, repo, False, None, None, ABSTAINED,
                           "agent produced no patch")

    # Report present: let it decide whether a patch was evaluated at all.
    patch_is_none = report.get("patch_is_None")
    patch_exists = report.get("patch_exists")
    if patch_is_none is True or patch_exists is False:
        evaluated_patch = False
    elif patch_is_none is False or patch_exists is True:
        evaluated_patch = True
    else:
        evaluated_patch = pred_has_patch  # report silent → trust the prediction

    if not evaluated_patch:
        return Disposition(instance_id, repo, False, None, None, ABSTAINED,
                           "no patch evaluated")

    applied = report.get("patch_successfully_applied")
    resolved = bool(report.get("resolved"))
    if applied is False:
        return Disposition(instance_id, repo, True, False, resolved, APPLY_FAILED,
                           "patch did not apply cleanly")
    if resolved:
        return Disposition(instance_id, repo, True, applied, True, SHIPPED_CORRECT)
    return Disposition(instance_id, repo, True, applied, False, SILENT_FALSE_ACCEPT,
                       "reported done; hidden reference tests fail")


def classify(instance_id, repo, model_patch, report, *, status, evaluation_status=None):
    """Fresh strict disposition; report binding is checked by the caller."""
    from .manifest import require
    require(status in ("missing", "error", "abstain", "done"), "invalid attempt status")
    if status == "missing":
        return Disposition(instance_id, repo, outcome=MISSING, note="no recorded attempt")
    if status == "error":
        return Disposition(instance_id, repo, outcome=AGENT_ERROR, note="adapter error; see ledger")
    require(isinstance(model_patch, str), "patch must be a string")
    if status == "abstain":
        require(model_patch == "" and report is None, "abstain contradicts evidence")
        return Disposition(instance_id, repo, outcome=ABSTAINED, note="explicit abstention")
    require(bool(model_patch.strip()), "done requires nonempty patch")
    if report is None or evaluation_status == "error":
        return Disposition(instance_id, repo, True, outcome=UNSCORED, note="no completed evaluation")
    flags = ("patch_is_None", "patch_exists", "patch_successfully_applied", "resolved")
    require(all(type(report.get(k)) is bool for k in flags), "evaluation flags must be boolean")
    require(report["patch_is_None"] is False and report["patch_exists"] is True,
            "report contradicts accepted patch")
    applied, resolved = report["patch_successfully_applied"], report["resolved"]
    if evaluation_status == "apply_failed":
        require(not applied and not resolved, "invalid apply failure flags")
        return Disposition(instance_id, repo, True, False, False, APPLY_FAILED, "patch did not apply")
    require(evaluation_status == "complete" and applied, "evaluation not completed/applied")
    return Disposition(instance_id, repo, True, True, resolved,
                       SHIPPED_CORRECT if resolved else SILENT_FALSE_ACCEPT)


def tally(dispositions):
    counts = {o: 0 for o in OUTCOMES}
    for d in dispositions:
        counts[d.outcome] += 1
    ships = counts[SHIPPED_CORRECT] + counts[SILENT_FALSE_ACCEPT]
    return counts, ships
