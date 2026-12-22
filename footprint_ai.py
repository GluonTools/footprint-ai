#!/usr/bin/env python3
"""footprint-ai: the tokens an AI coding assistant used on a repository,
and an estimate of the energy, CO2 and water behind them.

Reads Claude Code's session files (~/.claude/projects/<project>/*.jsonl),
adds up the tokens each reply used (fresh input, cache writes, cache reads,
output), applies per-token energy assumptions (coefficients.json, low /
central / high), the data centre's overhead, the grid's carbon intensity
(Our World in Data, by country and year) and water per kWh.

    python3 footprint_ai.py                    # the repository you are in
    python3 footprint_ai.py ~/code/myrepo --country FRA
    python3 footprint_ai.py --all --by month

Only the token counts are read, never the conversations. Python 3.9+,
standard library only.
"""

from __future__ import annotations

import argparse
import csv
import fnmatch
import glob
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.request
from collections import defaultdict
from pathlib import Path

__version__ = "0.1.0"

OWID_URL = ("https://ourworldindata.org/grapher/carbon-intensity-electricity.csv"
            "?v=1&csvType=full&useColumnShortNames=true")
OWID_PAGE = "https://ourworldindata.org/grapher/carbon-intensity-electricity"
TOKEN_KINDS = ("input", "cache_write", "cache_read", "output")
USAGE_FIELDS = {
    "input": "input_tokens",
    "cache_write": "cache_creation_input_tokens",
    "cache_read": "cache_read_input_tokens",
    "output": "output_tokens",
}
SCENARIOS = ("low", "central", "high")
HERE = Path(__file__).resolve().parent


# ---------- finding the session files ----------

def claude_dir(given: str | None) -> Path:
    if given:
        return Path(given).expanduser()
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(env).expanduser() if env else Path.home() / ".claude"


def encode_project(path: Path) -> str:
    """Claude Code's folder name for a project: its absolute path, every character
    other than a letter or a digit replaced by '-'."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def project_dirs(root: Path, repos: list[str], all_projects: bool, subdirs: bool) -> list[Path]:
    projects = root / "projects"
    if not projects.is_dir():
        sys.exit(f"No Claude Code sessions found: {projects} does not exist (use --claude-dir).")
    if all_projects:
        return sorted(p for p in projects.iterdir() if p.is_dir())
    found = []
    for repo in repos or ["."]:
        name = encode_project(Path(repo).expanduser().resolve())
        for p in sorted(projects.iterdir()):
            if p.is_dir() and (p.name == name or (subdirs and p.name.startswith(name + "-"))):
                found.append(p)
    if not found:
        wanted = ", ".join(encode_project(Path(r).expanduser().resolve()) for r in (repos or ["."]))
        sys.exit(f"No sessions for {wanted} in {projects}. Run it from (or give) the folder Claude Code "
                 f"was started in, or use --all.")
    return found


# ---------- reading the token counts ----------

def read_usage(dirs: list[Path], since: str | None = None, until: str | None = None) -> list[dict]:
    """One record per reply: { id, model, time, session, project, input, cache_write, cache_read, output }.
    A reply is written over several lines that repeat its usage: counted once (by message id)."""
    replies: dict[str, dict] = {}
    for d in dirs:
        for f in glob.glob(str(d / "**" / "*.jsonl"), recursive=True):
            session = Path(f).stem
            with open(f, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if '"usage"' not in line:
                        continue
                    try:
                        o = json.loads(line)
                    except ValueError:
                        continue
                    m = o.get("message") if isinstance(o, dict) else None
                    if not isinstance(m, dict):
                        continue
                    u = m.get("usage")
                    mid = m.get("id") or o.get("requestId")
                    if not isinstance(u, dict) or not mid:
                        continue
                    t = o.get("timestamp") or ""
                    if (since and t and t < since) or (until and t and t > until):
                        continue
                    r = replies.get(mid)
                    if r is None:
                        r = replies[mid] = {"id": mid, "model": m.get("model") or "?", "time": t,
                                            "session": session, "project": d.name, **{k: 0 for k in TOKEN_KINDS}}
                    for k, field in USAGE_FIELDS.items():
                        v = u.get(field) or 0
                        if isinstance(v, (int, float)) and v > r[k]:
                            r[k] = int(v)
                    if t and (not r["time"] or t < r["time"]):
                        r["time"] = t
    return [r for r in replies.values() if any(r[k] for k in TOKEN_KINDS)]


# ---------- grid carbon intensity (Our World in Data) ----------

def cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME")
    return (Path(base).expanduser() if base else Path.home() / ".cache") / "footprint-ai"


def owid_table(offline: bool = False, max_age_days: int = 30) -> list[dict]:
    path = cache_dir() / "carbon-intensity-electricity.csv"
    fresh = path.exists() and time.time() - path.stat().st_mtime < max_age_days * 86400
    if not fresh and not offline:
        try:
            req = urllib.request.Request(OWID_URL, headers={"User-Agent": f"footprint-ai/{__version__}"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        except OSError as e:
            if not path.exists():
                sys.exit(f"Could not download the grid's carbon intensity ({e}). Give it with --grid G_PER_KWH.")
    if not path.exists():
        sys.exit("No grid data cached and --offline given: use --grid G_PER_KWH.")
    rows = list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))))
    value_col = next((c for c in (rows[0].keys() if rows else []) if c not in ("entity", "code", "year", "Entity", "Code", "Year")), None)
    out = []
    for r in rows:
        try:
            out.append({"entity": r.get("entity") or r.get("Entity"), "code": r.get("code") or r.get("Code") or "",
                        "year": int(r.get("year") or r.get("Year")), "g_per_kwh": float(r[value_col])})
        except (TypeError, ValueError, KeyError):
            continue
    return out


def grid_intensity(table: list[dict], where: str, year: int | None = None) -> dict:
    """The carbon intensity of `where` (an ISO code such as USA, or a name such as 'European Union (27)'),
    in `year` or the latest year given."""
    w = where.strip().lower()
    rows = [r for r in table if r["code"].lower() == w or r["entity"].lower() == w]
    if not rows:
        close = sorted({r["entity"] for r in table if w in r["entity"].lower()})[:8]
        sys.exit(f"No carbon intensity for '{where}' in Our World in Data." + (f" Did you mean: {', '.join(close)}?" if close else ""))
    if year:
        rows = [r for r in rows if r["year"] <= year] or rows
    r = max(rows, key=lambda x: x["year"])
    return {"where": r["entity"], "year": r["year"], "g_per_kwh": r["g_per_kwh"], "source": OWID_PAGE}


# ---------- the estimate ----------

def load_coefficients(path: str | None) -> tuple[dict, str]:
    if path:
        p = Path(path).expanduser()
    else:
        # beside this script (a clone), else where pip put it (share/footprint-ai)
        p = next((c for c in (HERE / "coefficients.json", Path(sys.prefix) / "share" / "footprint-ai" / "coefficients.json")
                  if c.exists()), HERE / "coefficients.json")
    text = p.read_text(encoding="utf-8")
    return json.loads(text), hashlib.sha256(text.encode()).hexdigest()[:12]


def model_scale(coef: dict, model: str) -> float:
    for pattern, factor in (coef.get("model_scale") or {}).items():
        if pattern != "note" and isinstance(factor, (int, float)) and fnmatch.fnmatch(model, pattern):
            return float(factor)
    return 1.0


def estimate(replies: list[dict], coef: dict, grid_g_per_kwh: float) -> dict:
    """Totals and, per scenario, energy (kWh), CO2 (kg) and water (L)."""
    tokens = {k: sum(r[k] for r in replies) for k in TOKEN_KINDS}
    out = {"tokens": tokens, "tokens_total": sum(tokens.values()), "replies": len(replies)}
    e = coef["energy_wh_per_token"]
    for s in SCENARIOS:
        it_wh = sum(r[k] * e[k][s] * model_scale(coef, r["model"]) for r in replies for k in TOKEN_KINDS)
        kwh = it_wh * coef["pue"][s] / 1000
        water = kwh * (coef["water_l_per_kwh"]["onsite"][s] + coef["water_l_per_kwh"]["offsite"][s])
        out[s] = {"kwh": kwh, "kg_co2": kwh * grid_g_per_kwh / 1000, "water_l": water}
    return out


def group(replies: list[dict], by: str) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in replies:
        key = {"month": (r["time"] or "?")[:7], "day": (r["time"] or "?")[:10], "session": r["session"],
               "model": r["model"], "project": r["project"]}[by]
        groups[key].append(r)
    return dict(sorted(groups.items()))


# ---------- output ----------

def fmt_n(x: float) -> str:
    return f"{x:,.0f}" if abs(x) >= 100 else f"{x:,.1f}" if abs(x) >= 1 else f"{x:.2g}"


def report(res: dict, grid: dict, coef: dict, coef_hash: str, replies: list[dict], extra: list[dict], by: str | None) -> str:
    t = res["tokens"]
    times = sorted(r["time"] for r in replies if r["time"])
    lines = [
        f"footprint-ai {__version__} · method v{coef.get('method_version', '?')} · coefficients {coef_hash}",
        f"{res['replies']:,} replies" + (f", {times[0][:10]} to {times[-1][:10]}" if times else ""),
        "",
        "Tokens",
        f"  fresh input   {t['input']:>18,}",
        f"  cache writes  {t['cache_write']:>18,}",
        f"  cache reads   {t['cache_read']:>18,}",
        f"  output        {t['output']:>18,}",
        f"  total         {res['tokens_total']:>18,}",
        "",
        f"Estimate (grid: {grid['where']} {grid['year']}, {grid['g_per_kwh']:.0f} g CO2/kWh)",
        f"  {'':12}{'low':>12}{'central':>12}{'high':>12}",
    ]
    for key, label in (("kwh", "energy kWh"), ("kg_co2", "CO2 kg"), ("water_l", "water L")):
        lines.append(f"  {label:12}" + "".join(f"{fmt_n(res[s][key]):>12}" for s in SCENARIOS))
    for g in extra:
        kg = [res[s]["kwh"] * g["g_per_kwh"] / 1000 for s in SCENARIOS]
        lines.append(f"  {'CO2 kg':12}" + "".join(f"{fmt_n(v):>12}" for v in kg) + f"   if on {g['where']}'s grid ({g['g_per_kwh']:.0f} g, {g['year']})")
    eq = coef.get("equivalents") or {}
    c = res["central"]
    if eq:
        lines += ["", "Central case, roughly"]
        if "car_km_kg_co2" in eq:
            lines.append(f"  {fmt_n(c['kg_co2'] / eq['car_km_kg_co2']['value'])} {eq['car_km_kg_co2']['label']}")
        if "kettle_kwh" in eq:
            lines.append(f"  {fmt_n(c['kwh'] / eq['kettle_kwh']['value'])} {eq['kettle_kwh']['label']}")
        if "phone_kwh" in eq:
            lines.append(f"  {fmt_n(c['kwh'] / eq['phone_kwh']['value'])} {eq['phone_kwh']['label']}")
        if "shower_l" in eq:
            lines.append(f"  {fmt_n(c['water_l'] / eq['shower_l']['value'])} {eq['shower_l']['label']}")
    if by:
        lines += ["", f"By {by}", f"  {by:20}{'tokens':>16}{'kWh (central)':>16}{'kg CO2':>10}"]
        for key, rs in group(replies, by).items():
            g = estimate(rs, coef, grid["g_per_kwh"])
            lines.append(f"  {key[:20]:20}{g['tokens_total']:>16,}{fmt_n(g['central']['kwh']):>16}{fmt_n(g['central']['kg_co2']):>10}")
    lines += ["", "Energy per token is an assumption (no provider publishes it): read the range, not the central",
              "figure alone. Method and sources: README.md."]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="footprint-ai", description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repos", nargs="*", help="folders Claude Code was used in (default: the current one)")
    ap.add_argument("--all", action="store_true", help="every project with sessions")
    ap.add_argument("--subdirs", action="store_true", help="also sessions started in subfolders of the given folders")
    ap.add_argument("--claude-dir", help="Claude Code's folder (default: $CLAUDE_CONFIG_DIR or ~/.claude)")
    ap.add_argument("--since", help="only replies from this date (YYYY-MM-DD)")
    ap.add_argument("--until", help="only replies up to this date (YYYY-MM-DD)")
    ap.add_argument("--country", default="USA", help="grid for the CO2 estimate: ISO code or OWID name (default: USA)")
    ap.add_argument("--compare", default="", help="other grids to compare, comma separated (e.g. FRA,DEU,World)")
    ap.add_argument("--year", type=int, help="grid data year (default: the latest)")
    ap.add_argument("--grid", type=float, help="grid carbon intensity in g CO2/kWh (skips the download)")
    ap.add_argument("--offline", action="store_true", help="never download (use the cached grid data or --grid)")
    ap.add_argument("--coefficients", help="your own coefficients file (default: coefficients.json beside this script)")
    ap.add_argument("--by", choices=["month", "day", "session", "model", "project"], help="a breakdown")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--version", action="version", version=f"footprint-ai {__version__}")
    a = ap.parse_args(argv)

    root = claude_dir(a.claude_dir)
    dirs = project_dirs(root, a.repos, a.all, a.subdirs)
    until = f"{a.until}T23:59:59.999Z" if a.until and len(a.until) == 10 else a.until
    replies = read_usage(dirs, a.since, until)
    if not replies:
        sys.exit("No token usage found in those sessions.")
    coef, coef_hash = load_coefficients(a.coefficients)

    table = None
    if a.grid is not None:
        grid = {"where": "given", "year": a.year or 0, "g_per_kwh": a.grid, "source": "--grid"}
    else:
        table = owid_table(a.offline)
        grid = grid_intensity(table, a.country, a.year)
    extra = []
    for w in [x for x in a.compare.split(",") if x.strip()]:
        table = table or owid_table(a.offline)
        extra.append(grid_intensity(table, w, a.year))

    res = estimate(replies, coef, grid["g_per_kwh"])
    if a.json:
        out = {"version": __version__, "method_version": coef.get("method_version"), "coefficients_sha256_12": coef_hash,
               "projects": [d.name for d in dirs], "grid": grid, "compare": extra, **res}
        if a.by:
            out["by_" + a.by] = {k: estimate(rs, coef, grid["g_per_kwh"]) for k, rs in group(replies, a.by).items()}
        print(json.dumps(out, indent=2))
    else:
        print(report(res, grid, coef, coef_hash, replies, extra, a.by))
    return 0


if __name__ == "__main__":
    sys.exit(main())
