"""Run your agent, ungated, over the frozen task set -> predictions.jsonl.

The gauge does not know how your agent works. It talks to it through one tiny
contract (your adapter). For each task the gauge writes a JSON record to the
adapter's stdin and reads one JSON line from its stdout:

  in  -> {"instance_id", "repo", "base_commit", "problem_statement", ...}
         (strict solver allowlist; no reference tests)
  out <- {"instance_id": "...", "model_patch": "<unified diff, or empty>", "status": "done|abstain"}

Only explicit abstain with an empty patch counts as abstention. Crashes, timeouts,
and malformed output are recorded separately in the attempt ledger.

Ungated by design: accepted predictions are recorded, not shipped or deployed.
One attempt per frozen ID; no retries. Evaluator operation is separate.
"""
import json
import subprocess
from pathlib import Path

from .manifest import (SOLVER_FIELDS, canonical, digest, file_digest, load_frozen,
                       parse, patch_digest, require, write_json)

_PASS_FIELDS = SOLVER_FIELDS


def run(tasks_path, adapter_cmd, out_path, model_label, *, run_id, timeout=1800):
    """One attempt per frozen task; predictions and attempt ledger are separate."""
    ids, tasks, selection, selection_sha = load_frozen(tasks_path)
    require(isinstance(run_id, str) and bool(run_id.strip()), "run ID required")
    require(type(timeout) is int and timeout > 0, "positive timeout required")
    require(bool(adapter_cmd) and isinstance(model_label, str) and bool(model_label.strip()), "agent and label required")
    out_path = Path(out_path)
    ledger = Path(str(out_path) + ".attempts.jsonl")
    receipt = Path(str(out_path) + ".run.json")
    require(not any(p.exists() for p in (out_path, ledger, receipt)), "run evidence exists; refusing overwrite")
    with out_path.open("xb") as out, ledger.open("xb") as log:
        for task in tasks:
            iid = task["instance_id"]
            patch, note = _invoke(adapter_cmd, task, timeout)
            status = "error" if note else ("done" if patch.strip() else "abstain")
            rec = {"instance_id": iid, "model_name_or_path": model_label, "model_patch": patch}
            # Errors are not predictions; an explicit abstain is an empty prediction.
            if status != "error":
                out.write(canonical(rec)); out.flush()
            log.write(canonical({"instance_id": iid, "run_id": run_id, "attempt": 1,
                                 "status": status, "note": note,
                                 "task_sha256": digest(canonical(task)),
                                 "patch_sha256": patch_digest(patch) if status != "error" else None}))
            log.flush()
            print(f"  {iid:40s} {status} {note}")
    write_json(receipt, {"schema": 1, "run_id": run_id, "mode": selection["mode"],
                         "selection_sha256": selection_sha, "predictions_sha256": file_digest(out_path),
                         "attempts_sha256": file_digest(ledger), "source": "adapter",
                         "adapter_sha256": digest(canonical(adapter_cmd)), "timeout": timeout,
                         "model_label": model_label, "attempt_policy": "one-per-task"})
    print(f"wrote {out_path}, {ledger}, {receipt}")


def _invoke(adapter_cmd, task, timeout):
    """Return (exact patch string, error note); no implicit abstain on errors."""
    try:
        proc = subprocess.run(adapter_cmd, input=canonical(task), capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "", "error:timeout"
    except (OSError, ValueError) as e:
        return "", f"error:launch:{type(e).__name__}"
    if proc.returncode != 0:
        return "", f"error:exit{proc.returncode}"
    try:
        data = parse(proc.stdout.decode("utf-8"))
        if not isinstance(data, dict) or set(data) != {"instance_id", "model_patch", "status"}:
            raise ValueError("adapter schema")
        if data["instance_id"] != task["instance_id"] or not isinstance(data["model_patch"], str):
            raise ValueError("adapter ID or patch type")
        patch = data["model_patch"]
        if not ((data["status"] == "done" and patch.strip()) or
                (data["status"] == "abstain" and patch == "")):
            raise ValueError("adapter status/patch mismatch")
        patch.encode("utf-8")
    except (UnicodeError, ValueError, TypeError):
        return "", "error:invalid-output"
    return patch, ""
