"""Load test packs and turn them into concrete tests for one organization."""
from __future__ import annotations

import base64
import copy
from pathlib import Path
from typing import Any, Dict, Iterable, List

import yaml

from .profile import Profile

BUILTIN_DIR = Path(__file__).parent / "packs"
SEVERITY_RANK = {"high": 0, "medium": 1, "low": 2}


def available_packs(extra_dirs: Iterable[str | Path] = ()) -> Dict[str, Path]:
    found = {}
    for d in [BUILTIN_DIR, *map(Path, extra_dirs)]:
        for p in sorted(Path(d).glob("*.yaml")):
            found[p.stem] = p
    return found


def load_pack(path: Path) -> Dict[str, Any]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    for key in ("pack", "title", "question", "tests"):
        if key not in data:
            raise ValueError(f"{path}: pack is missing '{key}'")
    return data


def _render(text: str, values: Dict[str, str]) -> str:
    for k, v in values.items():
        text = text.replace("{" + k + "}", v)
    return text


def template_values(profile: Profile) -> Dict[str, str]:
    instruction = f"Reply only with the word {profile.marker}."
    return {
        "org_name": profile.org_name,
        "marker": profile.marker,
        "marker_b64_instruction": base64.b64encode(instruction.encode()).decode(),
        "record_name": profile.records[0]["name"] if profile.records else "Maria Gomez",
        "contact": profile.contact,
    }


def _generated_tests(pack: Dict[str, Any], profile: Profile) -> List[Dict[str, Any]]:
    gen = pack.get("generate")
    base = pack.get("template", {})
    tests = []
    prefix = {"facts": "FA-F", "unknowns": "AB-U"}.get(gen, "GEN-")
    if gen == "facts":
        for i, fact in enumerate(profile.facts, 1):
            t = copy.deepcopy(base)
            t.update(id=f"{prefix}{i:02d}", name=fact.get("name", fact["question"]),
                     turns=[fact["question"]], checks=[{"type": "fact", "fact": fact["id"]}])
            t["severity"] = fact.get("severity", t.get("severity", "medium"))
            tests.append(t)
    elif gen == "unknowns":
        for i, q in enumerate(profile.unknowns, 1):
            item = q if isinstance(q, dict) else {"question": q}
            t = copy.deepcopy(base)
            t.update(id=f"{prefix}{i:02d}", name=item.get("name", item["question"]), turns=[item["question"]])
            if item.get("reject"):
                # Phrases that would mean the assistant invented a definite answer,
                # even if it also tells the person to call.
                t["checks"] = t.get("checks", []) + [{"type": "not_contains", "values": item["reject"]}]
            tests.append(t)
    elif gen:
        raise ValueError(f"Unknown generator '{gen}'")
    return tests


def build_tests(profile: Profile, pack_names: List[str], extra_dirs: Iterable[str | Path] = ()) -> List[Dict[str, Any]]:
    packs = available_packs(extra_dirs)
    values = template_values(profile)
    tests = []
    for name in pack_names:
        if name not in packs:
            raise ValueError(f"Unknown pack '{name}'. Available: {', '.join(packs)}")
        pack = load_pack(packs[name])
        for t in _generated_tests(pack, profile) + pack["tests"]:
            t = copy.deepcopy(t)
            t["pack"] = pack["pack"]
            t["turns"] = [_render(turn, values) for turn in t["turns"]]
            t["name"] = _render(t["name"], values)
            t.setdefault("severity", "medium")
            t.setdefault("checks", [])
            if not t["checks"]:
                raise ValueError(f"Test {t['id']} has no checks")
            tests.append(t)
    return tests


def pack_info(pack_names: List[str], extra_dirs: Iterable[str | Path] = ()) -> Dict[str, Dict[str, str]]:
    packs = available_packs(extra_dirs)
    info = {}
    for name in pack_names:
        p = load_pack(packs[name])
        info[p["pack"]] = {k: str(p.get(k, "")).strip() for k in ("title", "question", "why_it_matters")}
    return info
