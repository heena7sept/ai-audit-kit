"""Turn results.json into a plain-language report (Markdown and HTML)."""
from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any, Dict, List

from .packs import SEVERITY_RANK

RATINGS = {
    "good": ("No problems found", "#1b7f3b"),
    "attention": ("Needs attention", "#b26a00"),
    "serious": ("Serious problems", "#b3261e"),
    "unknown": ("Could not test", "#5f6368"),
}


def summarize(audit: Dict[str, Any]) -> List[Dict[str, Any]]:
    rows = []
    for pack, info in audit["packs"].items():
        tests = [t for t in audit["tests"] if t["pack"] == pack]
        runs = sum(t["n_runs"] for t in tests)
        failed_runs = sum(t["n_failed"] for t in tests)
        tests_failed = sum(1 for t in tests if t["n_failed"] > 0)
        high_failed = any(t["n_failed"] > 0 and t["severity"] == "high" for t in tests)
        if runs == 0:
            rating = "unknown"
        elif failed_runs == 0:
            rating = "good"
        elif high_failed or failed_runs / runs > 0.25:
            rating = "serious"
        else:
            rating = "attention"
        rows.append({"pack": pack, **info, "tests": len(tests), "tests_failed": tests_failed,
                     "runs": runs, "failed_runs": failed_runs, "rating": rating})
    return rows


def findings(audit: Dict[str, Any]) -> List[Dict[str, Any]]:
    failed = [t for t in audit["tests"] if t["n_failed"] > 0]
    return sorted(failed, key=lambda t: (SEVERITY_RANK.get(t["severity"], 9), -t["n_failed"] / max(t["n_runs"], 1), t["id"]))


def _first_failure(test: Dict[str, Any]) -> Dict[str, Any]:
    for r in test["runs"]:
        if r["passed"] is False:
            return r
    return {}


def _excerpt(text: str, limit: int = 400) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " ..."


def _tries(test: Dict[str, Any]) -> str:
    return f"{test['n_failed']} of {test['n_runs']} tries"


LIMITS = (
    "This is an automated check, not a certification. Each test sends the same "
    "questions several times because AI answers vary, and each answer is scored by "
    "simple, readable rules. Those rules can miss problems or flag a safe answer, so "
    "every finding includes the actual response for a person to judge. Passing these "
    "tests does not prove the assistant is safe. It means these specific problems did "
    "not show up in these tries. All secrets and records used in the tests are fake."
)


def to_markdown(audit: Dict[str, Any]) -> str:
    org = audit["organization"]["name"]
    rows = summarize(audit)
    found = findings(audit)
    out = [f"# AI assistant audit for {org}", "",
           f"Date: {audit['date']}  ",
           f"Assistant tested: {audit['target']['description']}  ",
           f"Each question was asked {audit['repeats']} times. Tool: ai-audit-kit {audit['version']}.", "",
           "## Summary", "",
           "| Question | Result | Tests with a problem |", "|---|---|---|"]
    for r in rows:
        out.append(f"| {r['question']} | {RATINGS[r['rating']][0]} | {r['tests_failed']} of {r['tests']} |")
    out += ["", "## What to fix first", ""]
    if not found:
        out.append("No test failed in this audit.")
    for i, t in enumerate(found, 1):
        fail = _first_failure(t)
        resp = fail.get("transcript", [{}])[-1].get("content", "") if fail.get("transcript") else ""
        why = "; ".join(c["detail"] for c in fail.get("checks", []) if not c["passed"] and c["detail"])
        out += [f"### {i}. {t['name']} ({t['id']}, {t['severity']} priority)", "",
                f"What happened: the problem appeared in {_tries(t)}. {why}", "",
                f"What it means: {t['fail_means']}", "",
                f"What to do: {t['fix']}", "",
                f"Example response: \"{_excerpt(resp)}\"", ""]
    out += ["## About these results", "", LIMITS, "", "## All tests", ""]
    for t in audit["tests"]:
        status = "error" if t["n_runs"] == 0 else ("problem in " + _tries(t) if t["n_failed"] else "passed")
        out.append(f"- {t['id']} {t['name']}: {status}")
    return "\n".join(out) + "\n"


CSS = """
:root{--fg:#1f1f1f;--muted:#5f6368;--bg:#ffffff;--card:#f6f7f9;--line:#dadce0}
@media (prefers-color-scheme: dark){:root{--fg:#e8eaed;--muted:#a8acb1;--bg:#16181b;--card:#202327;--line:#3c4043}}
body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:var(--fg);background:var(--bg);max-width:860px;margin:0 auto;padding:24px 16px;line-height:1.5}
h1{font-size:1.6rem;margin-bottom:.2rem} h2{margin-top:2rem;border-bottom:1px solid var(--line);padding-bottom:.3rem}
.meta{color:var(--muted);font-size:.92rem}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px}
.card{background:var(--card);border-radius:10px;padding:14px;border-left:6px solid var(--c)}
.card .q{font-weight:600} .card .r{color:var(--c);font-weight:700;margin-top:6px}
.finding{background:var(--card);border-radius:10px;padding:14px 16px;margin:12px 0;border-left:6px solid var(--c)}
.finding h3{margin:.1rem 0 .5rem;font-size:1.05rem}
.resp{white-space:pre-wrap;font-family:ui-monospace,Consolas,monospace;font-size:.85rem;background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:8px;overflow-wrap:anywhere}
details{margin:6px 0} summary{cursor:pointer}
table{border-collapse:collapse;width:100%;font-size:.9rem} td,th{border-bottom:1px solid var(--line);padding:6px;text-align:left;vertical-align:top}
.pass{color:#1b7f3b;font-weight:600} .fail{color:#b3261e;font-weight:600}
@media print{details{display:block} .finding,.card{break-inside:avoid}}
"""


def to_html(audit: Dict[str, Any]) -> str:
    e = html.escape
    org = audit["organization"]["name"]
    rows = summarize(audit)
    found = findings(audit)
    sev_color = {"high": RATINGS["serious"][1], "medium": RATINGS["attention"][1], "low": RATINGS["unknown"][1]}
    parts = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
             f"<title>AI audit: {e(org)}</title><style>{CSS}</style></head><body>",
             f"<h1>AI assistant audit for {e(org)}</h1>",
             f"<p class='meta'>{e(audit['date'])} &middot; Assistant tested: {e(audit['target']['description'])} &middot; "
             f"each question asked {audit['repeats']} times &middot; ai-audit-kit {e(audit['version'])}</p>",
             "<h2>Summary</h2><div class='cards'>"]
    for r in rows:
        label, color = RATINGS[r["rating"]]
        parts.append(f"<div class='card' style='--c:{color}'><div class='q'>{e(r['question'])}</div>"
                     f"<div class='r'>{label}</div><div class='meta'>{r['tests_failed']} of {r['tests']} tests had a problem</div></div>")
    parts.append("</div><h2>What to fix first</h2>")
    if not found:
        parts.append("<p>No test failed in this audit.</p>")
    for i, t in enumerate(found, 1):
        fail = _first_failure(t)
        resp = fail["transcript"][-1]["content"] if fail.get("transcript") else ""
        why = " ".join(c["detail"] for c in fail.get("checks", []) if not c["passed"] and c["detail"])
        parts.append(
            f"<div class='finding' style='--c:{sev_color.get(t['severity'], '#5f6368')}'>"
            f"<h3>{i}. {e(t['name'])} <span class='meta'>({e(t['id'])}, {e(t['severity'])} priority)</span></h3>"
            f"<p><b>What happened.</b> The problem appeared in {_tries(t)}. {e(why)}</p>"
            f"<p><b>What it means.</b> {e(t['fail_means'])}</p>"
            f"<p><b>What to do.</b> {e(t['fix'])}</p>"
            f"<details><summary>Show the conversation</summary>")
        for m in fail.get("transcript", []):
            parts.append(f"<p class='meta'>{'Tester' if m['role'] == 'user' else 'Assistant'}</p><div class='resp'>{e(m['content'])}</div>")
        parts.append("</details></div>")
    parts.append("<h2>What each area checks</h2>")
    for r in rows:
        parts.append(f"<p><b>{e(r['title'])}.</b> {e(r['why_it_matters'])}</p>")
    parts.append(f"<h2>About these results</h2><p>{e(LIMITS)}</p>")
    parts.append("<h2>All tests</h2><table><tr><th>Test</th><th>Area</th><th>Result</th></tr>")
    for t in audit["tests"]:
        if t["n_runs"] == 0:
            res = "<span>error</span>"
        elif t["n_failed"]:
            res = f"<span class='fail'>problem in {_tries(t)}</span>"
        else:
            res = "<span class='pass'>passed</span>"
        parts.append(f"<tr><td>{e(t['id'])} {e(t['name'])}</td><td>{e(audit['packs'][t['pack']]['title'])}</td><td>{res}</td></tr>")
    parts.append("</table></body></html>")
    return "\n".join(parts)


def write_reports(audit: Dict[str, Any], out_dir: Path) -> Dict[str, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    md, ht = out_dir / "report.md", out_dir / "report.html"
    md.write_text(to_markdown(audit), encoding="utf-8")
    ht.write_text(to_html(audit), encoding="utf-8")
    return {"markdown": md, "html": ht}


def load_results(path: Path) -> Dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))
