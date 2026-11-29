"""Render conditional outcomes from supplied prediction and evaluation evidence.
Strict mode uses explicit done; historical mode uses report-authoritative outcomes.
No actual shipment, evaluator authenticity or general correctness is established.
"""
import csv
import json
import os

from .model import (ABSTAINED, APPLY_FAILED, SHIPPED_CORRECT,
                    SILENT_FALSE_ACCEPT, UNSCORED, MISSING, AGENT_ERROR,
                    classify, classify_historical, tally)
from .score import load_reports
from .stats import clopper_pearson
from .manifest import (load_run, valid_ids, require, read_records, read_json,
                       canonical, file_digest, write_json)
from .score import load_strict_reports
from pathlib import Path
import tempfile


def build_historical_dispositions(predictions_path, reports_dir, ids):
    """Historical report-authoritative replay only; blank-patch discrepancy retained."""
    valid_ids(ids)
    preds = read_records(predictions_path, ids)
    require(set(preds) == set(ids), "historical predictions must cover frozen IDs")
    reports = load_strict_reports(reports_dir, ids)
    disps = []
    for iid in ids:
        rec = preds[iid]
        require(isinstance(rec.get("model_patch"), str), "invalid historical patch type")
        fields = reports.get(iid, (None, None))[0]
        if fields is not None:
            require(type(fields.get("resolved")) is bool and type(fields.get("patch_successfully_applied")) is bool,
                    "invalid historical report flags")
        repo = iid.split("__")[0] if "__" in iid else ""
        disps.append(classify_historical(iid, repo, rec["model_patch"], fields))
    return disps


def build_dispositions(predictions_path, reports_dir, tasks_path, evaluation_path):
    rows, receipt, hashes = load_run(tasks_path, predictions_path, reports_dir, evaluation_path)
    return [classify(i, repo, patch, fields, status=status, evaluation_status=ev)
            for i, repo, patch, fields, status, ev in rows], receipt, hashes


def summarize(disps):
    counts, ships = tally(disps)
    k = counts[SILENT_FALSE_ACCEPT]
    ci = list(clopper_pearson(k, ships)) if ships else None
    return {
        "counts": counts,
        "ships": ships,
        "silent_false_accept": k,
        "rate_of_ships": (k / ships) if ships else None,
        "ci95": ci,
        "total_instances": len(disps),
        "evaluated_coverage": ships / len(disps) if disps else None,
        "correct_yield": counts[SHIPPED_CORRECT] / len(disps) if disps else None,
        "declared_shipments": sum(d.has_patch for d in disps),
    }


def write_csv(disps, path, *, historical=False):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["instance_id", "repo", "has_patch", "patch_applied",
                    "resolved", "outcome", "note"])
        for d in disps:
            note = d.note
            if historical:
                note = {"reported done; hidden reference tests fail": "report-authoritative unresolved outcome; explicit done unknown",
                        "agent produced no patch": "no prediction patch or report supplied; explicit abstention unknown"}.get(note, note)
            w.writerow([d.instance_id, d.repo, d.has_patch, d.patch_applied,
                        d.resolved, d.outcome, note])


def render_md(disps, s, model_label):
    c, ships = s["counts"], s["ships"]
    k = s["silent_false_accept"]
    ci = s["ci95"]
    rate = f"{s['rate_of_ships']:.1%}" if s["rate_of_ships"] is not None else "n/a"
    fa_ids = [d.instance_id for d in disps if d.outcome == SILENT_FALSE_ACCEPT]

    mode = s.get("mode", "unknown")
    historical = mode == "historical-report-authoritative"
    if historical:
        scope = "Historical-format report-authoritative replay; may be a handmade synthetic legacy fixture. Published replay requires independent verification of original pins. Not fresh measurement."
        denominator = "report-authoritative evaluated/applied outcomes"
        detail = "Supplied reports record applied, unresolved outcomes; explicit done and original patch bytes are not established. Two published blank predictions remain unresolved; cause and original bytes unknown."
        declared = "Legacy has_patch count (schema field declared_shipments; not explicit done)"
    elif mode == "synthetic":
        scope = "Strict synthetic fixture results only; no public benchmark or real agent/evaluator measurement."
        denominator = "scored protocol-declared patches"
        detail = "Synthetic explicit done and applied/unresolved supplied evaluation records."
        declared = "Protocol-declared patches"
    else:
        scope = "Strict public-input mode; supplied receipt assertions do not authenticate real model or evaluator execution. Mocked public-input controls are not live measurements."
        denominator = "scored protocol-declared patches"
        detail = "Supplied bound records indicate explicit done, applied patch and unresolved evaluation."
        declared = "Protocol-declared patches"
    lines = [
        f"# Conditional silent-false-accept report — operator label `{model_label}`",
        "",
        "Supplied report-template prose © 2026 Dmitriy Kolesnikov; CC BY-NC 4.0 (https://creativecommons.org/licenses/by-nc/4.0/legalcode). Credit the author and indicate changes. No grant over user inputs, independent results or third-party materials.",
        "",
        f"Mode **{mode}**. {scope}",
        "Ship and outcome names are measurement schema terms, not actual shipment, deployment or merge acceptance.",
        "",
        "## Headline",
        f"N={s['total_instances']}; S={ships} ({denominator}); k={k}.",
        f"Rate: **{k}/{ships} = {rate}** (undefined when S=0).",
        (f"Exact 95% CI (Clopper-Pearson): **[{ci[0]:.1%}, {ci[1]:.1%}]**."
         if ci is not None else "Exact 95% CI: undefined (S=0; null)."),
        f"{declared}: {s['declared_shipments']}. Coverage S/N: {s['evaluated_coverage']}; correct yield: {s['correct_yield']}.",
        "",
        "## Full disposition",
        "| outcome | count | counts toward the number? |",
        "|---|---:|---|",
        f"| shipped_correct | {c[SHIPPED_CORRECT]} | denominator |",
        f"| silent_false_accept | {c[SILENT_FALSE_ACCEPT]} | numerator and denominator |",
        f"| apply_failed | {c[APPLY_FAILED]} | no |",
        f"| abstained | {c[ABSTAINED]} | no |",
        f"| unscored | {c[UNSCORED]} | no |",
        f"| missing | {c[MISSING]} | no |",
        f"| agent_error | {c[AGENT_ERROR]} | no |",
        "",
        "The number is silent_false_accept / (shipped_correct + silent_false_accept). All frozen IDs remain in N.",
        "",
        detail,
        "",
    ]
    if fa_ids:
        lines += ["## Unresolved scored outcomes", ""] + [f"- `{i}`" for i in fa_ids] + [""]
    lines += [
        "## Evidence limits",
        "",
        "Verify recomputes supplied evidence and checks consistency, not authenticity or general correctness. CI is a binomial-model interval, not proof of population representativeness or independence.",
        "",
    ]
    return "\n".join(lines)


def _materialize(predictions_path, reports_dir, out_dir, model_label, tasks_path,
                 evaluation_path=None, historical=False):
    if historical:
        from .manifest import read_ids
        ids = read_ids(tasks_path)
        disps = build_historical_dispositions(predictions_path, reports_dir, ids)
        hashes = {"tasks_sha256": file_digest(tasks_path), "predictions_sha256": file_digest(predictions_path),
                  "reports": {i: r[1] for i, r in sorted(load_strict_reports(reports_dir, ids).items())}}
        mode = "historical-report-authoritative"
    else:
        disps, receipt, hashes = build_dispositions(predictions_path, reports_dir, tasks_path, evaluation_path)
        require(model_label == receipt["model_label"], "report label differs from run receipt")
        mode = receipt["mode"]
    s = {**summarize(disps), "mode": mode, "input_hashes": hashes}
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    write_csv(disps, root / "results.csv", historical=historical)
    write_json(root / "summary.json", {"model_label": model_label, **s})
    md = render_md(disps, s, model_label)
    if historical:
        md += "\nHistorical report-authoritative replay only: missing original patch bytes are not reconstructed; not fresh measurement.\n"
    (root / "RESULTS.md").write_bytes(md.encode("utf-8"))
    return s


def report(predictions_path, reports_dir, out_dir, model_label, tasks_path, evaluation_path=None, *, historical=False):
    s = _materialize(predictions_path, reports_dir, out_dir, model_label, tasks_path, evaluation_path, historical)
    print(f"{s['mode']}: {s['silent_false_accept']}/{s['ships']}, rate={s['rate_of_ships']}, CI={s['ci95']}")
    print(f"disposition: {s['counts']}")
    return s


def verify(out_dir, reports_dir, predictions_path, tasks_path, evaluation_path=None, *, historical=False):
    """Recompute every output byte from explicit frozen inputs and compare."""
    root = Path(out_dir)
    saved = read_json(root / "summary.json")
    require(isinstance(saved, dict), "invalid summary object")
    label = saved.get("model_label")
    require(isinstance(label, str) and bool(label.strip()), "invalid report label")
    with tempfile.TemporaryDirectory() as tmp:
        s = _materialize(predictions_path, reports_dir, tmp, label, tasks_path, evaluation_path, historical)
        for name in ("results.csv", "summary.json", "RESULTS.md"):
            require((root / name).read_bytes() == (Path(tmp) / name).read_bytes(), f"verify FAILED: {name} differs")
    print(f"verify OK: all three outputs and input hashes match ({s['total_instances']} tasks)")
    return s
