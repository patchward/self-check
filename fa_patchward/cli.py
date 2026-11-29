"""fa-patchward CLI.

    fa-patchward select   freeze the task set you will measure yourself on
    fa-patchward run      run your agent (ungated) over it -> predictions.jsonl
    fa-patchward report   score supplied evaluator outcomes (limited proxy)
    fa-patchward verify   recompute outputs from supplied evidence (consistency check)

Commit the initial plan before selection; freeze selection separately before run.
One attempt per frozen ID, no retries. Explicit done/abstain only; errors are separate.
The operator separately qualifies the evaluator and supplies actual bound receipts.
No evaluator automation, live qualification or authenticity guarantee. See README.md.
"""
import argparse
import shlex

from . import report as report_mod
from . import run as run_mod
from . import scaffold as scaffold_mod
from . import select as select_mod


def main(argv=None):
    p = argparse.ArgumentParser(prog="fa-patchward", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    ini = sub.add_parser("init", help="scaffold an adapter + pre-registration here")
    ini.add_argument("--dir", default=".")

    sel = sub.add_parser("select", help="freeze a task set")
    sel.add_argument("--dataset", default="SWE-bench/SWE-bench_Lite")
    sel.add_argument("--split", default=None)
    sel.add_argument("--n", type=int, default=50)
    sel.add_argument("--seed", type=int, default=50)
    sel.add_argument("--exclude", default=None,
                     help="file of instance ids to exclude (e.g. tuning tasks)")
    sel.add_argument("--from-ids", default=None,
                     help="use this id file verbatim instead of sampling")
    sel.add_argument("--out", default="frozen")
    sel.add_argument("--revision", help="immutable dataset commit SHA")
    sel.add_argument("--preregistration-commit", help="immutable preregistration commit SHA")
    sel.add_argument("--synthetic", action="store_true", help="ID-only smoke fixture, never public measurement")

    r = sub.add_parser("run", help="run your agent ungated over the task set")
    r.add_argument("--tasks", default="frozen/tasks.txt")
    r.add_argument("--agent", required=True,
                   help="adapter command, e.g. 'python adapters/noop_agent.py'")
    r.add_argument("--out", default="predictions.jsonl")
    r.add_argument("--label", default="my-agent")
    r.add_argument("--run-id", required=True)
    r.add_argument("--timeout", type=int, default=1800)

    rep = sub.add_parser("report", help="score predictions -> your number")
    rep.add_argument("--predictions", default="predictions.jsonl")
    rep.add_argument("--reports", required=True,
                     help="dir of SWE-bench report.json (from the harness)")
    rep.add_argument("--tasks", required=True,
                     help="restrict/report over exactly this id set")
    rep.add_argument("--label", default="my-agent")
    rep.add_argument("--out", default="report")

    v = sub.add_parser("verify", help="recompute the number from raw reports")
    v.add_argument("--report-dir", default="report")
    v.add_argument("--reports", required=True)
    v.add_argument("--predictions", default="predictions.jsonl")
    v.add_argument("--tasks", required=True)
    for parser in (rep, v):
        parser.add_argument("--evaluation", help="separate evaluator binding receipt")
        parser.add_argument("--historical", action="store_true", help="historical-format report-authoritative replay; not fresh measurement")

    args = p.parse_args(argv)

    try:
        if args.cmd == "init":
            scaffold_mod.init(args.dir)
        elif args.cmd == "select":
            if args.from_ids:
                select_mod.from_ids(args.from_ids, args.out, synthetic=args.synthetic,
                                    dataset=args.dataset, revision=args.revision, split=args.split,
                                    preregistration_commit=args.preregistration_commit, exclude_path=args.exclude)
            else:
                if args.synthetic:
                    p.error("synthetic mode requires --from-ids")
                select_mod.seeded_sample(args.dataset, args.n, args.seed, args.out,
                                         exclude_path=args.exclude, split=args.split,
                                         revision=args.revision, preregistration_commit=args.preregistration_commit)
        elif args.cmd == "run":
            run_mod.run(args.tasks, shlex.split(args.agent), args.out, args.label,
                        run_id=args.run_id, timeout=args.timeout)
        elif args.cmd in ("report", "verify"):
            if bool(args.evaluation) == args.historical:
                p.error("choose --evaluation for strict measurement or --historical for legacy replay")
            if args.cmd == "report":
                report_mod.report(args.predictions, args.reports, args.out, args.label,
                                  args.tasks, args.evaluation, historical=args.historical)
            else:
                report_mod.verify(args.report_dir, args.reports, args.predictions,
                                  args.tasks, args.evaluation, historical=args.historical)
    except (ValueError, OSError, TypeError, KeyError) as exc:
        p.exit(2, f"fa-patchward: {exc}\n")


if __name__ == "__main__":
    main()
