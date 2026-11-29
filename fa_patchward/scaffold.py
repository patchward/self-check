"""`fa-patchward init` — scaffold a working directory after a bare `pip install`.

After local installation of fa-patchward, a user can get to a
runnable state in one command: it drops an adapter stub and a pre-registration
file into the current directory, then prints illustrative steps; no live qualification.
"""
import os

ADAPTER_TEMPLATE = '''#!/usr/bin/env python3
"""Supplied adapter code (MIT):

MIT License
Copyright (c) 2026 Dmitriy Kolesnikov
Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:
The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.
THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

Your adapter: teach fa-patchward how to call your agent.

Contract (one task per invocation):
  stdin  -> {"instance_id", "repo", "base_commit", "problem_statement", ...}
  stdout <- {"instance_id": "<same id>", "model_patch": "<unified diff, or empty>", "status": "done|abstain"}

Return explicit abstain with an empty model_patch; done requires nonblank patch.
This stub abstains on everything; replace solve() with a call into your agent.
"""
import json
import sys


def solve(task):
    # task always has "instance_id"; with `datasets` installed it also has
    # "repo", "base_commit", "problem_statement", and no reference test fields.
    #
    # TODO: check out task["repo"] at task["base_commit"], hand your agent
    # task["problem_statement"], and return the unified diff it produces
    # (e.g. `git diff`). Return "" to abstain.
    return ""


def main():
    task = json.load(sys.stdin)
    patch = solve(task)
    json.dump({"instance_id": task["instance_id"], "model_patch": patch, "status": "done" if patch else "abstain"},
              sys.stdout)
    sys.stdout.write("\\n")


if __name__ == "__main__":
    main()
'''

PREREG_TEMPLATE = """# Pre-registration — commit the plan before selection or results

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
"""

_FILES = {"my_agent.py": ADAPTER_TEMPLATE, "PREREGISTRATION.md": PREREG_TEMPLATE}


def init(target_dir="."):
    os.makedirs(target_dir, exist_ok=True)
    written, skipped = [], []
    for name, content in _FILES.items():
        path = os.path.join(target_dir, name)
        if os.path.exists(path):
            skipped.append(name)
            continue
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        written.append(name)

    if written:
        print("scaffolded:", ", ".join(written))
    if skipped:
        print("kept existing (not overwritten):", ", ".join(skipped))
    print("\nNext:")
    print("  1. Commit the initial plan before selection; freeze selection separately before any run.")
    print("  2. fa-patchward select --dataset SWE-bench/SWE-bench_Lite --revision REVISION_SHA --preregistration-commit COMMIT_SHA --n 50 --seed 50")
    print("  3. Illustrative only: independently qualify the adapter, runtime isolation and rights before use.")
    print("  4. fa-patchward run --agent 'python my_agent.py' --label my-agent --run-id run1")
    print("     Operator separately provisions a pinned evaluator and creates evaluation.json from actual retained records; see adapters/README.md.")
    print("     Retain all raw evidence privately and check ignore coverage; no evaluator automation is supplied.")
    print("  5. fa-patchward report --tasks frozen/tasks.txt --reports logs/run_evaluation/<run_id> --evaluation evaluation.json")
