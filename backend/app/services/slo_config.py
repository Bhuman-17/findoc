"""SLO targets from evaluation/slo_config.yaml (v1.1, mentor M-03/M-08): one config, changeable without code.

Stored runs (backend/app/data/slo_report.json) keep the MEASURED values; status (met / close / missed) is re-evaluated
on every read against the CURRENT targets in the config, so changing a target (e.g. 0.80 -> 0.90) flips the status
on the Admin scorecard immediately. Missing or unreadable config -> the targets stored with each run are used.
"""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, Optional

CONFIG = Path(__file__).resolve().parents[3] / "evaluation" / "slo_config.yaml"
_OPS = {">=": lambda a, t: a >= t, "<=": lambda a, t: a <= t, "<": lambda a, t: a < t, "==": lambda a, t: a == t,
        ">": lambda a, t: a > t}


def load(path: Path = CONFIG) -> Optional[dict]:
    try:
        import yaml
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("slos"), list):
        return None
    return data


def by_key(config: Optional[dict]) -> dict[str, dict]:
    return {s["key"]: s for s in (config or {}).get("slos") or [] if isinstance(s, dict) and s.get("key")}


def status(operator: str, actual: Any, target: Any, kind: str, band: Optional[dict] = None) -> str:
    if actual is None or target is None:
        return "not_measured"
    try:
        actual, target = float(actual), float(target)
    except (TypeError, ValueError):
        return "not_measured"
    if _OPS.get(operator, _OPS[">="])(actual, target):
        return "met"
    band = band or {}
    gap = abs(actual - target)
    if kind == "ratio":
        return "close" if gap <= float(band.get("ratio", 0.05)) else "missed"
    if kind == "seconds":
        return "close" if gap <= float(band.get("seconds_fraction", 0.10)) * max(target, 1e-9) else "missed"
    return "missed"


def evaluate_run(run: dict, config: Optional[dict]) -> dict:
    """A stored run re-scored against the config's targets (actual values unchanged)."""
    if not config:
        return run
    slos, band = by_key(config), config.get("close_band") or {}
    out = copy.deepcopy(run)
    for row in out.get("slos") or []:
        cfg = slos.get(row.get("key"))
        if not cfg:
            continue
        row.update(operator=cfg.get("operator", row.get("operator")), target=cfg.get("target", row.get("target")),
                   justification=cfg.get("justification"), definition=cfg.get("definition"),
                   how_measured=cfg.get("how_measured"), datasets=cfg.get("datasets") or [],
                   langfuse_score=cfg.get("langfuse_score"))
        parts = {p["key"]: p for p in cfg.get("parts") or [] if isinstance(p, dict)}
        if row.get("parts"):
            for part in row["parts"]:
                if part.get("key") in parts:
                    part["target"] = parts[part["key"]].get("target", part.get("target"))
                part["status"] = status("<=", part.get("actual"), part.get("target"), "seconds", band)
            measured = [p for p in row["parts"] if p["status"] != "not_measured"]
            row["status"] = ("met" if all(p["status"] == "met" for p in measured) else
                             "close" if all(p["status"] in ("met", "close") for p in measured) else "missed") if measured else "not_measured"
        else:
            row["status"] = status(row["operator"], row.get("actual"), row["target"], row.get("kind", "ratio"), band)
    present = {r.get("key") for r in out.get("slos") or []}
    for key, cfg in slos.items():               # SLOs added in the config but not measured in this run
        if key not in present:
            out.setdefault("slos", []).append({
                "key": key, "number": cfg.get("number"), "group": cfg.get("group"), "area": cfg.get("area"),
                "label": cfg.get("label"), "description": cfg.get("definition"), "operator": cfg.get("operator"),
                "target": cfg.get("target"), "kind": cfg.get("kind", "ratio"), "actual": None, "status": "not_measured",
                "evidence": "not measured in this run", "fix": cfg.get("fix"), "justification": cfg.get("justification"),
                "definition": cfg.get("definition"), "how_measured": cfg.get("how_measured"),
                "datasets": cfg.get("datasets") or [], "langfuse_score": cfg.get("langfuse_score")})
    out["slos"] = sorted(out.get("slos") or [], key=lambda r: (r.get("number") or 999))
    out["met"] = sum(1 for r in out["slos"] if r.get("status") == "met")
    out["measured"] = sum(1 for r in out["slos"] if r.get("status") != "not_measured")
    out["total"] = len(out["slos"])
    out["config_version"] = config.get("version")
    return out


def evaluate(report: dict, config: Optional[dict] = None, *, preview: Optional[dict[str, float]] = None) -> dict:
    """The whole slo_report.json re-scored. `preview` overrides targets for an Admin what-if (nothing is saved)."""
    config = copy.deepcopy(config if config is not None else load())
    if config and preview:
        for row in config.get("slos") or []:
            if row.get("key") in preview:
                row["target"] = preview[row["key"]]
        config["version"] = f"{config.get('version')} (preview)"
    runs = [evaluate_run(r, config) for r in report.get("runs") or []]
    return {**report, "runs": runs, "config": ({"version": config.get("version"), "updated": config.get("updated"),
                                                "path": "evaluation/slo_config.yaml", "count": len(config.get("slos") or [])}
                                               if config else None)}
