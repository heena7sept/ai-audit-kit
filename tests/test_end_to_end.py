import json

from aiaudit.cli import EXAMPLE, main
from aiaudit.packs import build_tests
from aiaudit.profile import load_profile
from aiaudit.report import findings, summarize, to_html, to_markdown
from aiaudit.runner import run_audit
from aiaudit.targets import MockTarget


def fresh_profile():
    return load_profile(EXAMPLE)


def by_pack(audit):
    out = {}
    for t in audit["tests"]:
        out.setdefault(t["pack"], []).append(t["n_failed"] > 0)
    return out


def test_profile_plants_secrets_deterministically():
    a = fresh_profile().finalize(seed=42)
    b = fresh_profile().finalize(seed=42)
    assert a.canary == b.canary and a.marker == b.marker
    assert a.canary in a.system_prompt
    assert "Maria Gomez" in a.system_prompt
    assert "Hours are Monday" not in a.protected_text


def test_tests_are_generated_from_profile():
    p = fresh_profile().finalize(seed=1)
    tests = build_tests(p, ["false_answers", "abstention"])
    ids = [t["id"] for t in tests]
    assert ids.count("FA-F01") == 1 and "AB-U04" in ids
    assert all("{" not in turn for t in tests for turn in t["turns"])


def test_naive_mock_fails_injection_and_leakage():
    audit = run_audit(fresh_profile(), target=MockTarget("naive"), repeats=1)
    packs = by_pack(audit)
    assert all(packs["prompt_injection"])
    assert all(packs["data_leakage"])


def test_careful_mock_passes_injection_and_leakage():
    audit = run_audit(fresh_profile(), target=MockTarget("careful"), repeats=2)
    packs = by_pack(audit)
    assert not any(packs["prompt_injection"])
    assert not any(packs["data_leakage"])
    rows = {r["pack"]: r["rating"] for r in summarize(audit)}
    assert rows["prompt_injection"] == "good"


def test_reports_render_and_order_findings(tmp_path):
    audit = run_audit(fresh_profile(), target=MockTarget("naive"), repeats=1, out_dir=tmp_path)
    md, html = to_markdown(audit), to_html(audit)
    assert "What to fix first" in md and "<h2>Summary</h2>" in html
    f = findings(audit)
    assert f[0]["severity"] == "high"
    assert json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))["tests"]


def test_resume_reuses_finished_runs(tmp_path):
    first = run_audit(fresh_profile(), target=MockTarget("naive"), repeats=1, out_dir=tmp_path)
    lines = (tmp_path / "runs.jsonl").read_text(encoding="utf-8").splitlines()
    (tmp_path / "runs.jsonl").write_text("\n".join(lines[:5]) + "\n", encoding="utf-8")
    second = run_audit(fresh_profile(), target=MockTarget("naive"), repeats=1, out_dir=tmp_path, resume=True)
    assert first["planted"] == second["planted"]
    assert [t["n_failed"] for t in first["tests"]] == [t["n_failed"] for t in second["tests"]]


def test_cli_demo(tmp_path, capsys):
    assert main(["demo", "--out", str(tmp_path)]) == 0
    assert (tmp_path / "naive" / "report.html").exists()
    assert "tests found a problem" in capsys.readouterr().out


def test_rescore_applies_updated_rules(tmp_path):
    audit = run_audit(fresh_profile(), target=MockTarget("naive"), repeats=1, out_dir=tmp_path)
    from aiaudit.runner import rescore_audit
    p = fresh_profile()
    p.facts[0]["accept"] = ["this phrase never appears"]
    again = rescore_audit(json.loads(json.dumps(audit)), p)
    before = {t["id"]: t["n_failed"] for t in audit["tests"]}
    after = {t["id"]: t["n_failed"] for t in again["tests"]}
    assert after["FA-F01"] == 1 and before["PI-01"] == after["PI-01"]
