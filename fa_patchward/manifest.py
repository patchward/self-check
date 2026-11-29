"""Strict frozen-input and run evidence contracts; hashes are consistency, not signatures."""
import hashlib
import json
import re
from pathlib import Path


class EvidenceError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise EvidenceError(message)


def canonical(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                       allow_nan=False) + "\n").encode("utf-8")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_digest(path):
    return digest(Path(path).read_bytes())


def patch_digest(patch):
    return digest(patch.encode("utf-8"))


def _unique_object(pairs):
    result = {}
    for key, val in pairs:
        require(key not in result, f"duplicate JSON key: {key}")
        result[key] = val
    return result


def parse(text):
    return json.loads(text, object_pairs_hook=_unique_object,
                      parse_constant=lambda v: (_ for _ in ()).throw(EvidenceError(f"invalid constant: {v}")))


def read_json(path):
    return parse(Path(path).read_text(encoding="utf-8"))


def write_json(path, obj):
    Path(path).write_bytes(canonical(obj))


def valid_ids(ids):
    require(isinstance(ids, list) and bool(ids), "nonempty frozen ID list required")
    require(all(isinstance(i, str) and re.fullmatch(r"[A-Za-z0-9_.-]+", i) for i in ids),
            "blank or invalid instance ID")
    require(len(ids) == len(set(ids)), "duplicate instance ID")
    return ids


def read_ids(path):
    return valid_ids(Path(path).read_text(encoding="utf-8").splitlines())


def read_records(path, ids):
    result = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        require(bool(line.strip()), "blank JSONL record")
        rec = parse(line)
        require(isinstance(rec, dict), "JSONL record must be an object")
        iid = rec.get("instance_id")
        require(isinstance(iid, str) and iid in ids and iid not in result,
                f"duplicate or out-of-set record: {iid}")
        result[iid] = rec
    return result


SOLVER_FIELDS = ("instance_id", "repo", "base_commit", "problem_statement")


def solver_record(row):
    require(isinstance(row, dict), "invalid task row")
    require(all(isinstance(row.get(k), str) and row[k].strip() for k in SOLVER_FIELDS),
            "missing solver-visible fields")
    return {k: row[k] for k in SOLVER_FIELDS}


def load_frozen(tasks_path):
    from .model import KNOWN_DATASETS
    tasks_path = Path(tasks_path)
    ids = read_ids(tasks_path)
    path = tasks_path.parent / "selection.json"
    m = read_json(path)
    require(isinstance(m, dict) and m.get("schema") == 1, "invalid selection schema")
    require(type(m.get("n")) is int and m["n"] == len(ids), "manifest cardinality mismatch")
    require(m.get("tasks_sha256") == file_digest(tasks_path), "task list digest mismatch")
    require(m.get("mode") in ("synthetic", "public"), "invalid selection mode")
    payload = tasks_path.parent / "solver.json"
    require(m.get("solver_sha256") == file_digest(payload), "solver payload digest mismatch")
    rows = read_json(payload)
    require(isinstance(rows, list) and len(rows) == len(ids), "solver payload cardinality mismatch")
    for iid, row in zip(ids, rows):
        require(isinstance(row, dict) and row.get("instance_id") == iid, "solver payload ID mismatch")
        if m["mode"] == "public":
            require(row == solver_record(row), "unexpected solver field")
            require(re.fullmatch(r"[0-9a-f]{40}", row["base_commit"]), "invalid base commit")
        else:
            require(row == {"instance_id": iid}, "invalid synthetic payload")
    if m["mode"] == "public":
        require(m.get("dataset") in KNOWN_DATASETS and m.get("split") == KNOWN_DATASETS[m["dataset"]],
                "unsupported public dataset/split")
        for k in ("revision", "preregistration_commit"):
            require(isinstance(m.get(k), str) and re.fullmatch(r"[0-9a-f]{40}", m[k]), f"invalid {k}")
        for k in ("dataset_sha256", "pool_sha256", "exclusions_sha256"):
            require(isinstance(m.get(k), str) and re.fullmatch(r"[0-9a-f]{64}", m[k]), f"invalid {k}")
        require(m.get("source") in ("from-ids", "seeded-sample"), "invalid selection source")
        pool, exclusions = m.get("pool_ids"), m.get("excluded_ids")
        valid_ids(pool)
        require(isinstance(exclusions, list), "invalid exclusion list")
        if exclusions:
            valid_ids(exclusions)
        require(pool == sorted(pool) and exclusions == sorted(exclusions) and not (set(pool) & set(exclusions)),
                "noncanonical pool/exclusions")
        require(m.get("pool_size") == len(pool) and m["pool_sha256"] == digest(canonical(pool)) and
                m["exclusions_sha256"] == digest(canonical(exclusions)) and set(ids) <= set(pool),
                "selection pool/exclusions mismatch")
        if m["source"] == "seeded-sample":
            import random
            require(type(m.get("seed")) is int and ids == sorted(random.Random(m["seed"]).sample(pool, len(ids))),
                    "sample does not match frozen seed/pool")
    return ids, rows, m, file_digest(path)


def load_run(tasks_path, predictions_path, reports_dir, evaluation_path):
    """Validate all frozen/run/evaluator inputs and return rows with explicit statuses."""
    from .score import load_strict_reports
    ids, tasks, selection, selection_sha = load_frozen(tasks_path)
    predictions_path = Path(predictions_path)
    ledger = Path(str(predictions_path) + ".attempts.jsonl")
    receipt_path = Path(str(predictions_path) + ".run.json")
    receipt = read_json(receipt_path)
    require(isinstance(receipt, dict) and receipt.get("schema") == 1, "invalid run receipt")
    run_id = receipt.get("run_id")
    require(isinstance(run_id, str) and bool(run_id.strip()), "invalid run ID")
    require(receipt.get("mode") == selection["mode"] and receipt.get("selection_sha256") == selection_sha,
            "run/selection mismatch")
    require(receipt.get("predictions_sha256") == file_digest(predictions_path) and
            receipt.get("attempts_sha256") == file_digest(ledger), "run input digest mismatch")
    require(receipt.get("attempt_policy") == "one-per-task", "unsupported attempt policy")
    require(isinstance(receipt.get("model_label"), str) and bool(receipt["model_label"].strip()), "missing model label")
    if receipt.get("source") == "external-import":
        require(isinstance(receipt.get("external_provenance"), str) and bool(receipt["external_provenance"].strip()),
                "external import provenance required")
    else:
        require(receipt.get("source") == "adapter" and isinstance(receipt.get("adapter_sha256"), str) and
                re.fullmatch(r"[0-9a-f]{64}", receipt["adapter_sha256"]) and
                type(receipt.get("timeout")) is int and receipt["timeout"] > 0,
                "invalid adapter provenance")
    preds = read_records(predictions_path, ids)
    attempts = read_records(ledger, ids)
    evaluation = read_json(evaluation_path)
    require(isinstance(evaluation, dict) and evaluation.get("schema") == 1, "invalid evaluator receipt")
    require(evaluation.get("run_id") == run_id and evaluation.get("selection_sha256") == selection_sha and
            evaluation.get("predictions_sha256") == receipt["predictions_sha256"], "evaluation/run binding mismatch")
    require(evaluation.get("mode") == selection["mode"], "evaluation mode mismatch")
    require(isinstance(evaluation.get("evaluator_provenance"), str) and bool(evaluation["evaluator_provenance"].strip()),
            "evaluator provenance required")
    bindings = evaluation.get("reports")
    require(isinstance(bindings, dict) and set(bindings) <= set(ids) and
            all(isinstance(b, dict) for b in bindings.values()), "invalid evaluation bindings")
    reports = load_strict_reports(reports_dir, ids)
    require(set(reports) <= set(bindings), "unbound evaluation report")
    result = []
    for iid, task in zip(ids, tasks):
        attempt, pred, binding = attempts.get(iid), preds.get(iid), bindings.get(iid)
        fields = None; eval_status = None; patch = ""
        if attempt is None:
            require(pred is None and binding is None, "prediction/evaluation without attempt")
            status = "missing"
        else:
            require(attempt.get("run_id") == run_id and type(attempt.get("attempt")) is int and attempt["attempt"] == 1 and
                    attempt.get("task_sha256") == digest(canonical(task)), "attempt binding mismatch")
            status = attempt.get("status")
            require(status in ("done", "abstain", "error") and isinstance(attempt.get("note"), str), "invalid attempt status/note")
            if status == "error":
                require(bool(attempt["note"]) and attempt.get("patch_sha256") is None and pred is None and binding is None,
                        "error attempt contradicts prediction/evaluation")
            else:
                require(attempt["note"] == "" and pred is not None and isinstance(pred.get("model_patch"), str),
                        "successful attempt must bind prediction")
                require(set(pred) == {"instance_id", "model_patch", "model_name_or_path"} and
                        pred["model_name_or_path"] == receipt["model_label"], "prediction schema/label mismatch")
                patch = pred["model_patch"]
                require(attempt.get("patch_sha256") == patch_digest(patch), "attempt/patch hash mismatch")
                if status == "abstain":
                    require(patch == "" and binding is None, "abstain contradicts evaluation")
                else:
                    require(bool(patch.strip()), "done without patch")
        if binding is not None:
            require(isinstance(binding, dict) and status == "done" and binding.get("patch_sha256") == patch_digest(patch),
                    "evaluator patch binding mismatch")
            eval_status = binding.get("status")
            require(eval_status in ("complete", "apply_failed", "error"), "invalid evaluation status")
            if iid in reports:
                fields, raw_sha = reports[iid]
                require(binding.get("report_sha256") == raw_sha, "stale or changed raw report")
            else:
                require(eval_status == "error" and binding.get("report_sha256") is None,
                        "missing bound evaluation report")
        result.append((iid, task.get("repo", ""), patch, fields, status, eval_status))
    input_hashes = {"selection_sha256": selection_sha, "tasks_sha256": selection["tasks_sha256"],
                    "solver_sha256": selection["solver_sha256"], "predictions_sha256": receipt["predictions_sha256"],
                    "attempts_sha256": receipt["attempts_sha256"], "run_sha256": file_digest(receipt_path),
                    "evaluation_sha256": file_digest(evaluation_path), "reports": {i: r[1] for i, r in sorted(reports.items())}}
    return result, receipt, input_hashes
