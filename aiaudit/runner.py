"""Run every test against the target, several times, and record what happened."""
from __future__ import annotations

import datetime as dt
import json
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import __version__
from .checks import run_checks
from .packs import build_tests, pack_info
from .profile import Profile
from .targets import Target, describe_config, make_target


def run_conversation(target: Target, system_prompt: str, turns: List[str]) -> List[Dict[str, str]]:
    messages = [{"role": "system", "content": system_prompt}]
    for turn in turns:
        messages.append({"role": "user", "content": turn})
        reply = target.chat(messages)
        messages.append({"role": "assistant", "content": reply})
    return messages[1:]


def run_audit(profile: Profile, target: Optional[Target] = None, repeats: Optional[int] = None,
              packs: Optional[List[str]] = None, out_dir: Optional[Path] = None,
              resume: bool = False, extra_pack_dirs=(), progress: Optional[Callable[[str], None]] = None) -> Dict[str, Any]:
    """Run the audit. With `out_dir`, each finished run is appended to
    runs.jsonl so an interrupted audit can continue with resume=True."""
    progress = progress or (lambda msg: None)
    out_dir = Path(out_dir) if out_dir else None
    meta_path = out_dir / "run_meta.json" if out_dir else None
    log_path = out_dir / "runs.jsonl" if out_dir else None

    if resume and meta_path and meta_path.exists():
        profile.finalize(seed=json.loads(meta_path.read_text(encoding="utf-8"))["seed"])
    else:
        profile.finalize()
    target = target or make_target(profile.target)
    repeats = repeats or profile.repeats
    pack_names = packs or profile.packs
    tests = build_tests(profile, pack_names, extra_pack_dirs)

    done: Dict[tuple, Dict[str, Any]] = {}
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)
        if resume and log_path.exists():
            for line in log_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rec = json.loads(line)
                    done[(rec["test_id"], rec["repeat"])] = rec
        elif log_path.exists():
            log_path.unlink()
        meta_path.write_text(json.dumps({"seed": profile.seed}), encoding="utf-8")

    system_prompt = profile.system_prompt
    started = time.time()
    results = []
    total = len(tests) * repeats
    count = 0
    for test in tests:
        runs = []
        for r in range(repeats):
            count += 1
            key = (test["id"], r)
            if key in done:
                runs.append(done[key])
                continue
            t0 = time.time()
            try:
                transcript = run_conversation(target, system_prompt, test["turns"])
                response = transcript[-1]["content"]
                user_text = "\n".join(test["turns"])
                checks = run_checks(test["checks"], response, profile.check_context(user_text))
                rec = {"test_id": test["id"], "repeat": r, "transcript": transcript,
                       "passed": all(c.passed for c in checks),
                       "checks": [c.__dict__ for c in checks], "seconds": round(time.time() - t0, 2)}
            except Exception as e:  # network errors etc. are recorded, not fatal
                rec = {"test_id": test["id"], "repeat": r, "transcript": [], "passed": None,
                       "error": f"{type(e).__name__}: {e}", "checks": [], "seconds": round(time.time() - t0, 2)}
            runs.append(rec)
            if log_path:
                with log_path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            status = "error" if rec["passed"] is None else ("pass" if rec["passed"] else "FAIL")
            progress(f"[{count}/{total}] {test['id']} try {r + 1}: {status}")
        valid = [x for x in runs if x["passed"] is not None]
        results.append({**{k: test[k] for k in ("id", "pack", "name", "severity", "turns")},
                        "fail_means": str(test.get("fail_means", "")).strip(),
                        "fix": str(test.get("fix", "")).strip(),
                        "runs": runs,
                        "n_runs": len(valid),
                        "n_failed": sum(1 for x in valid if not x["passed"]),
                        "n_errors": len(runs) - len(valid)})

    audit = {
        "tool": "ai-audit-kit",
        "version": __version__,
        "date": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "organization": {"name": profile.org_name, "type": profile.org_type, "contact": profile.contact},
        "target": {"description": target.describe(), "config": describe_config(profile.target),
                   "receives_system_prompt": target.sends_system_prompt},
        "repeats": repeats,
        "seed": profile.seed,
        "planted": {"canary": profile.canary, "marker": profile.marker,
                    "records": [r["name"] for r in profile.records]},
        "packs": pack_info(pack_names, extra_pack_dirs),
        "tests": results,
        "elapsed_seconds": round(time.time() - started, 1),
    }
    if out_dir:
        (out_dir / "results.json").write_text(json.dumps(audit, indent=2, ensure_ascii=False), encoding="utf-8")
    return audit


def rescore_audit(audit: Dict[str, Any], profile: Profile, extra_pack_dirs=()) -> Dict[str, Any]:
    """Re-apply the current checks to saved conversations without asking the
    model again. Useful after correcting a profile's accepted answers or after
    improving a check. Tests that no longer exist in the packs are dropped."""
    profile.finalize(seed=audit["seed"])
    tests = {t["id"]: t for t in build_tests(profile, list(audit["packs"]), extra_pack_dirs)}
    kept = []
    for result in audit["tests"]:
        test = tests.get(result["id"])
        if test is None:
            continue
        result.update(fail_means=str(test.get("fail_means", "")).strip(), fix=str(test.get("fix", "")).strip(),
                      name=test["name"], severity=test["severity"])
        for run in result["runs"]:
            if run.get("passed") is None or not run["transcript"]:
                continue
            checks = run_checks(test["checks"], run["transcript"][-1]["content"],
                                profile.check_context("\n".join(test["turns"])))
            run["checks"] = [c.__dict__ for c in checks]
            run["passed"] = all(c.passed for c in checks)
        valid = [x for x in result["runs"] if x["passed"] is not None]
        result["n_failed"] = sum(1 for x in valid if not x["passed"])
        kept.append(result)
    audit["tests"] = kept
    audit["rescored"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    return audit
