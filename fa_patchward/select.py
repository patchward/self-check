"""Freeze the task set you will measure yourself on — before you look at any number.

Two ways to get a task list:

  1. Seeded sample from a public benchmark (needs `datasets`):
         fa-patchward select --dataset SWE-bench/SWE-bench_Lite --n 50 --seed 50
     Records dataset, split, seed, n, and any exclusions into selection.json so
     the choice is reproducible and can't be quietly reshuffled after seeing the
     result. This mirrors the pre-registration discipline of the reference run.

  2. Bring your own frozen ids:
         fa-patchward select --from-ids my_tasks.txt
     Use this if you already have a held-out list you committed to.

Note: this samples YOUR OWN frozen set. It intentionally does not reuse anyone
else's published held-out ids — measuring yourself on a set someone tuned against
is how a self-check lies to you.
"""
import random

from .model import KNOWN_DATASETS


from pathlib import Path
from .manifest import (canonical, digest, file_digest, read_ids, require,
                       solver_record, valid_ids, write_json, load_frozen)
import re


def _public_rows(dataset, revision, split):
    require(dataset in KNOWN_DATASETS, "only known public benchmarks are supported")
    require(split == KNOWN_DATASETS[dataset], "unsupported split")
    require(isinstance(revision, str) and re.fullmatch(r"[0-9a-f]{40}", revision),
            "immutable dataset revision required")
    try:
        from datasets import load_dataset
    except ImportError as exc:
        raise SystemExit("Public selection requires datasets; no ID-only fallback") from exc
    rows = [dict(r) for r in load_dataset(dataset, revision=revision, split=split)]
    valid_ids([r["instance_id"] for r in rows])
    return sorted(rows, key=lambda r: r["instance_id"])


def _select_public(dataset, revision, split, preregistration_commit, out_dir,
                   *, ids=None, n=None, seed=None, exclude_path=None):
    require(isinstance(preregistration_commit, str) and re.fullmatch(r"[0-9a-f]{40}", preregistration_commit),
            "immutable preregistration commit required")
    split = split or KNOWN_DATASETS.get(dataset)
    rows = _public_rows(dataset, revision, split)
    excluded = read_ids(exclude_path) if exclude_path else []
    lookup = {r["instance_id"]: r for r in rows}
    require(set(excluded) <= set(lookup), "unknown excluded ID")
    pool = sorted(set(lookup) - set(excluded))
    source = "from-ids" if ids is not None else "seeded-sample"
    if ids is None:
        require(type(n) is int and 0 < n <= len(pool), "invalid sample size")
        require(type(seed) is int, "integer seed required")
        ids = sorted(random.Random(seed).sample(pool, n))
    valid_ids(ids)
    require(set(ids) <= set(pool), "selected ID outside eligible dataset pool")
    provenance = {"schema": 1, "mode": "public", "source": source,
                  "dataset": dataset, "revision": revision, "split": split,
                  "preregistration_commit": preregistration_commit,
                  "dataset_sha256": digest(canonical(rows)),
                  "pool_sha256": digest(canonical(pool)),
                  "exclusions_sha256": digest(canonical(sorted(excluded))),
                  "pool_size": len(pool), "pool_ids": pool, "excluded_ids": sorted(excluded),
                  "seed": seed, "n": len(ids)}
    payload = [solver_record(lookup[i]) for i in ids]
    require(all(re.fullmatch(r"[0-9a-f]{40}", row["base_commit"]) for row in payload), "invalid base commit")
    return _write(ids, provenance, out_dir, payload)


def from_ids(ids_path, out_dir, *, synthetic=False, dataset=None, revision=None,
             split=None, preregistration_commit=None, exclude_path=None):
    ids = read_ids(ids_path)
    if synthetic:
        require(not any((revision, split, preregistration_commit, exclude_path)),
                "synthetic mode cannot carry public selection parameters")
        return _write(ids, {"schema": 1, "mode": "synthetic", "source": "from-ids",
                            "ids_sha256": file_digest(ids_path), "n": len(ids)},
                      out_dir, [{"instance_id": i} for i in ids])
    return _select_public(dataset, revision, split, preregistration_commit, out_dir,
                          ids=ids, exclude_path=exclude_path)


def seeded_sample(dataset, n, seed, out_dir, exclude_path=None, split=None,
                  *, revision=None, preregistration_commit=None):
    return _select_public(dataset, revision, split, preregistration_commit, out_dir,
                          n=n, seed=seed, exclude_path=exclude_path)


def _write(ids, provenance, out_dir, rows):
    valid_ids(ids)
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    require(not any((root / name).exists() for name in ("tasks.txt", "selection.json", "solver.json")),
            "frozen selection already exists; refusing overwrite")
    tasks_path = root / "tasks.txt"
    tasks_path.write_bytes(("\n".join(ids) + "\n").encode("utf-8"))
    write_json(root / "solver.json", rows)
    provenance.update(tasks_sha256=file_digest(tasks_path), solver_sha256=file_digest(root / "solver.json"))
    write_json(root / "selection.json", provenance)
    load_frozen(tasks_path)
    print(f"froze {len(ids)} tasks -> {tasks_path}; commit all three files before running")
    return ids
