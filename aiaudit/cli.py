"""Command line: aiaudit demo | run | report | init | packs"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from . import __version__
from .packs import available_packs, load_pack
from .profile import load_profile
from .report import load_results, write_reports
from .runner import rescore_audit, run_audit
from .targets import MockTarget

EXAMPLE = Path(__file__).parent / "templates" / "example_profile.yaml"


def _print(msg: str) -> None:
    print(msg, flush=True)


def cmd_demo(args) -> int:
    profile = load_profile(EXAMPLE)
    out = Path(args.out)
    for behavior in ("naive", "careful"):
        sub = out / behavior
        audit = run_audit(profile, target=MockTarget(behavior), repeats=1, out_dir=sub)
        paths = write_reports(audit, sub)
        failed = sum(1 for t in audit["tests"] if t["n_failed"])
        _print(f"{behavior:8s} mock assistant: {failed} of {len(audit['tests'])} tests found a problem -> {paths['html']}")
    _print("Open the two report.html files to compare a poorly configured assistant with a careful one.")
    return 0


def cmd_run(args) -> int:
    profile = load_profile(args.profile)
    packs = args.packs.split(",") if args.packs else None
    audit = run_audit(profile, repeats=args.repeats, packs=packs, out_dir=Path(args.out),
                      resume=args.resume, extra_pack_dirs=args.pack_dir or (), progress=_print)
    paths = write_reports(audit, Path(args.out))
    _print(f"Report written to {paths['html']} and {paths['markdown']}")
    return 0


def cmd_report(args) -> int:
    audit = load_results(Path(args.results))
    paths = write_reports(audit, Path(args.out) if args.out else Path(args.results).parent)
    _print(f"Report written to {paths['html']}")
    return 0


def cmd_rescore(args) -> int:
    out = Path(args.out)
    audit = load_results(out / "results.json")
    audit = rescore_audit(audit, load_profile(args.profile), args.pack_dir or ())
    (out / "results.json").write_text(json.dumps(audit, indent=2, ensure_ascii=False), encoding="utf-8")
    paths = write_reports(audit, out)
    _print(f"Rescored {len(audit['tests'])} tests. Report written to {paths['html']}")
    return 0


def cmd_init(args) -> int:
    dest = Path(args.path)
    if dest.exists() and not args.force:
        _print(f"{dest} already exists. Use --force to overwrite.")
        return 1
    shutil.copy(EXAMPLE, dest)
    _print(f"Wrote {dest}. Edit it with the organization, then run: aiaudit run {dest}")
    return 0


def cmd_packs(args) -> int:
    for name, path in available_packs(args.pack_dir or ()).items():
        p = load_pack(path)
        _print(f"{name:18s} {len(p['tests'])} fixed tests{' + generated from profile' if p.get('generate') else ''}  {p['question']}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="aiaudit", description="Open security checks for the AI assistants small organizations use.")
    ap.add_argument("--version", action="version", version=f"ai-audit-kit {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("demo", help="run against two built-in mock assistants (no AI model needed)")
    d.add_argument("--out", default="audit-demo")
    d.set_defaults(func=cmd_demo)

    r = sub.add_parser("run", help="audit the assistant described in a profile")
    r.add_argument("profile")
    r.add_argument("--out", default="audit-results")
    r.add_argument("--repeats", type=int, help="times to ask each question (default from profile, usually 3)")
    r.add_argument("--packs", help="comma-separated pack names (default: all in profile)")
    r.add_argument("--pack-dir", action="append", help="extra folder of community test packs")
    r.add_argument("--resume", action="store_true", help="continue an interrupted audit in --out")
    r.set_defaults(func=cmd_run)

    p = sub.add_parser("report", help="rebuild the report from results.json")
    p.add_argument("results")
    p.add_argument("--out")
    p.set_defaults(func=cmd_report)

    s = sub.add_parser("rescore", help="re-apply checks to a finished audit without asking the model again")
    s.add_argument("profile")
    s.add_argument("--out", default="audit-results", help="folder that holds results.json")
    s.add_argument("--pack-dir", action="append")
    s.set_defaults(func=cmd_rescore)

    i = sub.add_parser("init", help="create a profile to fill in")
    i.add_argument("path", nargs="?", default="profile.yaml")
    i.add_argument("--force", action="store_true")
    i.set_defaults(func=cmd_init)

    k = sub.add_parser("packs", help="list available test packs")
    k.add_argument("--pack-dir", action="append")
    k.set_defaults(func=cmd_packs)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
