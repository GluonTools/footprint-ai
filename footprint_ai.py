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

Copyright (C) 2026 The footprint-ai contributors. Licensed under the GNU GPL,
version 3 or later (see LICENSE). This program comes with ABSOLUTELY NO WARRANTY.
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

__version__ = "0.3.1"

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


EQUIVALENT_OF = {"kg_co2": "☁️ CO₂e", "kwh": "⚡ Energy", "water_l": "💧 Water"}


def load_equivalents(path: str | None = None) -> list[dict]:
    """The everyday comparisons (equivalents.json, beside this script or where pip put it); none if missing or broken."""
    p = Path(path).expanduser() if path else next(
        (c for c in (HERE / "equivalents.json", Path(sys.prefix) / "share" / "footprint-ai" / "equivalents.json")
         if c.exists()), None)
    try:
        items = json.loads(p.read_text(encoding="utf-8"))["equivalents"] if p else []
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return [e for e in items if isinstance(e, dict) and e.get("of") in EQUIVALENT_OF
            and isinstance(e.get("per"), (int, float)) and e["per"] > 0 and isinstance(e.get("label"), str)]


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
        # cooling water per kWh of server energy (WUE), the power plants' per kWh drawn by the data centre (EWIF)
        water = it_wh / 1000 * coef["water_l_per_kwh"]["onsite"][s] + kwh * coef["water_l_per_kwh"]["offsite"][s]
        out[s] = {"kwh": kwh, "kg_co2": kwh * grid_g_per_kwh / 1000, "water_l": water}
    return out


def group(replies: list[dict], by: str) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in replies:
        key = {"month": (r["time"] or "?")[:7], "day": (r["time"] or "?")[:10], "session": r["session"],
               "model": r["model"], "project": r["project"]}[by]
        groups[key].append(r)
    return dict(sorted(groups.items()))


# ---------- the ledger: what was counted, kept in the repository ----------
#
# .footprint-ai/ledger.json, in one of two forms:
#   summary (the default): per machine, its totals per model, the time of the
#     last reply it counted ("through": the next run adds only later replies)
#     and a hash chain of what it counted ("digest"). No sessions, no days.
#   sessions (--detail sessions): per session and model, the replies and tokens,
#     with the session's first and last day. Sessions deleted from a machine
#     stay; sessions found again are merged (each count only grows).
# Never prompts, code, paths, user names. "manual" holds usage added by hand.

LEDGER_SCHEMA = 1
LEDGER_DIR = ".footprint-ai"
MARK_START = "<!-- footprint-ai:start -->"
MARK_END = "<!-- footprint-ai:end -->"
REPO_URL = "https://github.com/GluonTools/footprint-ai"
MANUAL_HELP = ("Add usage by hand under \"manual\": {\"label\": \"…\", \"date\": \"YYYY-MM-DD\", \"model\": \"…\", "
               "\"input\": 0, \"cache_write\": 0, \"cache_read\": 0, \"output\": 0}.")


def empty_ledger(detail: str = "summary") -> dict:
    if detail == "sessions":
        return {"schema": LEDGER_SCHEMA, "tool": "footprint-ai", "detail": "sessions", "sessions": {}, "manual": [],
                "about": "Token counts of AI-assisted work on this repository, per session (no prompts, code or paths). "
                         "Written by footprint-ai: " + REPO_URL + ". " + MANUAL_HELP}
    return {"schema": LEDGER_SCHEMA, "tool": "footprint-ai", "detail": "summary", "machines": {}, "manual": [],
            "about": "Token totals of AI-assisted work on this repository, per machine (no sessions, prompts, code or "
                     "paths). \"through\" is the last reply a machine counted: its next run adds only later ones; "
                     "\"digest\" chains the hashes of what it counted. Written by footprint-ai: " + REPO_URL + ". " + MANUAL_HELP}


def version_parts(text) -> tuple | None:
    """(1, 2, 3) for "1.2.3" or "v1.2.3"; None for anything else (the check's v1 tag is not a release)."""
    found = re.fullmatch(r"v?(\d{1,6})\.(\d{1,6})\.(\d{1,6})", text) if isinstance(text, str) else None
    return tuple(map(int, found.groups())) if found else None


def written_by_newer(ledger: dict) -> str | None:
    """The footprint-ai version that wrote the ledger, if newer than this one (None too when it doesn't say)."""
    theirs = version_parts(ledger.get("version"))
    return ledger["version"] if theirs and theirs > version_parts(__version__) else None


def ledger_detail(ledger: dict) -> str:
    if ledger.get("sessions"):
        return "sessions"
    if ledger.get("machines"):
        return "summary"
    return ledger.get("detail") or "summary"


def load_ledger(path: Path, detail: str | None = None) -> dict:
    if not path.exists():
        return empty_ledger(detail or "summary")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema", 0) > LEDGER_SCHEMA:
        sys.exit(f"{path} was written by a newer footprint-ai (schema {data.get('schema')}): update this tool.")
    have = ledger_detail(data)
    if detail and detail != have and (data.get("sessions") or data.get("machines")):
        sys.exit(f"{path} keeps its counts by {'session' if have == 'sessions' else 'machine'} (detail: {have}); "
                 f"it can't change to '{detail}' (start a new ledger with --ledger to do that).")
    base = empty_ledger(detail or have)
    base.update({k: v for k, v in data.items() if k in ("version", "sessions", "machines", "manual", "estimate", "about", "extra", "readme")})
    return base


def machine_id(given: str | None = None) -> str:
    """This machine's name in a summary ledger: given (--machine), else a hash of its host name, home
    folder and network address (stable here, saying nothing about it)."""
    if given:
        return re.sub(r"[^A-Za-z0-9_.-]", "-", given)[:40]
    import socket
    import uuid
    parts = ["footprint-ai", socket.gethostname(), str(Path.home())]
    node = uuid.getnode()
    if not (node >> 40) & 1:  # a real address (a random one would change at each run)
        parts.append(str(node))
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()[:12]


def chain_digest(previous: str, replies: list[dict]) -> str:
    """The hash chain of a machine's counts: the previous digest and what was added now
    (each reply's id and counts, in order)."""
    canon = json.dumps(sorted([r["id"], *[r[k] for k in TOKEN_KINDS]] for r in replies), separators=(",", ":"))
    return hashlib.sha256(f"{previous}\n{canon}".encode()).hexdigest()[:16]


def merge_machine(ledger: dict, mid: str, replies: list[dict]) -> int:
    """This machine's replies after its checkpoint added to its totals. How many were added."""
    machines = ledger.setdefault("machines", {})
    m = machines.get(mid) or {"through": "", "digest": "", "replies": 0, "models": {}}
    new = [r for r in replies if r["time"] and r["time"] > (m.get("through") or "")]
    if not new:
        return 0
    for r in new:
        c = m["models"].setdefault(r["model"], {k: 0 for k in TOKEN_KINDS})
        for k in TOKEN_KINDS:
            c[k] = int(c.get(k, 0)) + r[k]
    m["replies"] = int(m.get("replies", 0)) + len(new)
    m["through"] = max(r["time"] for r in new)
    m["digest"] = chain_digest(m.get("digest") or "", new)
    machines[mid] = m
    return len(new)


def sessions_of(replies: list[dict]) -> dict:
    """Replies added up per session and model: { session: { first, last, models: { model: counts } } }."""
    out: dict = {}
    for r in replies:
        s = out.setdefault(r["session"], {"first": "", "last": "", "models": {}})
        day = (r["time"] or "")[:10]
        if day:
            s["first"] = min(s["first"] or day, day)
            s["last"] = max(s["last"], day)
        m = s["models"].setdefault(r["model"], {"replies": 0, **{k: 0 for k in TOKEN_KINDS}})
        m["replies"] += 1
        for k in TOKEN_KINDS:
            m[k] += r[k]
    return out


def merge_sessions(ledger: dict, found: dict) -> tuple[int, int]:
    """Found sessions merged into the ledger (each count the larger of the two). (new, grown)."""
    new = grown = 0
    have = ledger.setdefault("sessions", {})
    for sid, s in found.items():
        old = have.get(sid)
        if old is None:
            have[sid] = s
            new += 1
            continue
        before = json.dumps(old, sort_keys=True)
        firsts = [x for x in (old.get("first"), s["first"]) if x]
        old["first"] = min(firsts) if firsts else ""
        old["last"] = max(old.get("last") or "", s["last"])
        for model, counts in s["models"].items():
            o = old.setdefault("models", {}).setdefault(model, {"replies": 0, **{k: 0 for k in TOKEN_KINDS}})
            for k, v in counts.items():
                o[k] = max(o.get(k, 0), v)
        if json.dumps(old, sort_keys=True) != before:
            grown += 1
    ledger["sessions"] = dict(sorted(have.items(), key=lambda kv: (kv[1].get("first") or "", kv[0])))
    return new, grown


def ledger_records(ledger: dict, since: str | None = None, until: str | None = None) -> list[dict]:
    """The ledger as records estimate() takes (one per session and model, dated by the session's first day;
    one per manual entry)."""
    out = []
    for mid, m in (ledger.get("machines") or {}).items():
        for model, c in (m.get("models") or {}).items():
            out.append({"id": f"{mid}/{model}", "session": f"machine {mid}", "project": "ledger", "model": model,
                        "time": (m.get("through") or "")[:10], "replies": int(m.get("replies", 0)) if model == next(iter(m["models"])) else 0,
                        **{k: int(c.get(k, 0) or 0) for k in TOKEN_KINDS}})
    for sid, s in (ledger.get("sessions") or {}).items():
        for model, c in (s.get("models") or {}).items():
            out.append({"id": f"{sid}/{model}", "session": sid, "project": "ledger", "model": model,
                        "time": s.get("first") or "", "replies": int(c.get("replies", 0)),
                        **{k: int(c.get(k, 0) or 0) for k in TOKEN_KINDS}})
    for i, m in enumerate(ledger.get("manual") or []):
        if isinstance(m, dict):
            out.append({"id": f"manual/{i}", "session": m.get("label") or f"manual {i + 1}", "project": "ledger",
                        "model": m.get("model") or "?", "time": str(m.get("date") or ""), "replies": 0,
                        **{k: int(m.get(k, 0) or 0) for k in TOKEN_KINDS}})
    return [r for r in out if (not since or not r["time"] or r["time"] >= since[:10]) and (not until or not r["time"] or r["time"] <= until[:10])]


def short(n: float) -> str:
    """2,642,484,741 -> 2.6 B; 27.2 -> 27."""
    for size, unit in ((1e9, " B"), (1e6, " M"), (1e3, " k")):
        if abs(n) >= size:
            return f"{n / size:.1f}".rstrip("0").rstrip(".") + unit
    if abs(n) >= 10:
        return f"{n:.0f}"
    return f"{n:.2g}" if n else "0"  # small amounts keep two significant digits (0.0042, 1.3)


TOKENS_MARK = re.compile(r"<!-- footprint-ai tokens:(\d+) -->")


def badge_svg(label: str, value: str, tokens: int = 0) -> str:
    """A flat badge drawn here (no badge service sees the numbers); its token count in a comment (for merging)."""
    esc = lambda t: t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    w = lambda t: int(len(t) * 6.6 + 12)
    lw, vw = w(label), w(value)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{lw + vw}" height="20" role="img" aria-label="{esc(label)}: {esc(value)}">'
            f'<!-- footprint-ai tokens:{int(tokens)} --><title>{esc(label)}: {esc(value)}</title>'
            f'<linearGradient id="s" x2="0" y2="100%"><stop offset="0" stop-color="#bbb" stop-opacity=".1"/><stop offset="1" stop-opacity=".1"/></linearGradient>'
            f'<clipPath id="r"><rect width="{lw + vw}" height="20" rx="3" fill="#fff"/></clipPath>'
            f'<g clip-path="url(#r)"><rect width="{lw}" height="20" fill="#555"/><rect x="{lw}" width="{vw}" height="20" fill="#2e7d32"/>'
            f'<rect width="{lw + vw}" height="20" fill="url(#s)"/></g>'
            f'<g fill="#fff" text-anchor="middle" font-family="Verdana,Geneva,DejaVu Sans,sans-serif" font-size="11">'
            f'<text x="{lw / 2}" y="14">{esc(label)}</text><text x="{lw + vw / 2}" y="14">{esc(value)}</text></g></svg>\n')


def summary_md(res: dict, grid: dict, est: dict, ledger: dict, extra: list[dict] | None = None) -> str:
    """.footprint-ai/SUMMARY.md: what the badge says, with the ranges, the method and how to update it."""
    lo, c, hi = res["low"], res["central"], res["high"]
    t = res["tokens"]
    row = lambda name, key, unit: f"| {name} | {short(lo[key])} {unit} | **{short(c[key])} {unit}** | {short(hi[key])} {unit} |"
    machines = ledger.get("machines") or {}
    manual = ledger.get("manual") or []
    lines = [
        f"<!-- footprint-ai tokens:{res['tokens_total']} -->",
        "# AI footprint",
        "",
        f"💬 This repository was built with about **{short(res['tokens_total'])} tokens** of AI assistance "
        f"({t['output']:,} generated; the rest is context the assistant read, {t['cache_read']:,} of it from its cache).",
        "",
        f"| Estimate | low | central | high |",
        f"|---|---|---|---|",
        row("⚡ Energy", "kwh", "kWh"),
        row(f"☁️ CO₂e ({grid['where']} grid{', ' + str(grid['year']) if grid.get('year') else ''}, {grid['g_per_kwh']:.0f} g/kWh)", "kg_co2", "kg"),
        row("💧 Water", "water_l", "L"),
        "",
        "The token counts are exact; the energy per token is an assumption (no provider publishes it), "
        "so read the range, not the central figure alone.",
        "",
    ]
    eq = load_equivalents()
    if eq:
        lines += ["## What that compares to", "",
                  "| | Same as | low | central | high |", "|---|---|---|---|---|"]
        shown = None
        for e in eq:
            kind = EQUIVALENT_OF[e["of"]] if e["of"] != shown else ""
            shown = e["of"]
            lines.append(f"| {kind} | {(str(e.get('icon') or '') + ' ' + e['label']).strip()} | "
                         + " | ".join((f"**{how_many(res[k][e['of']] / e['per'])}**" if k == "central"
                                       else how_many(res[k][e['of']] / e['per'])) for k in SCENARIOS) + " |")
        lines += ["", "Typical values from public sources, to give a sense of scale, not a measurement: each one's source is in "
                  f"[equivalents.json]({REPO_URL}/blob/main/equivalents.json).", ""]
    lines += [
        "## How it was counted",
        "",
        f"- Counted on {len(machines)} machine(s)" if machines else f"- Counted from {len(ledger.get('sessions') or {})} session(s)",
    ]
    if manual:
        lines.append(f"- Plus {len(manual)} entr{'y' if len(manual) == 1 else 'ies'} added by hand")
    lines += [
        "- Energy = tokens × Wh per token (by kind: output, input, cache writes, cache reads) × the data centre's PUE; "
        "CO₂e = energy × the grid's intensity; water = cooling water + the power plants' water. "
        f"Every number, its source and a worked example: [footprint-ai's method]({REPO_URL}#method).",
        f"- Method v{est.get('method_version')}, coefficients {est.get('coefficients_sha256_12')}, updated {est.get('date')}",
        f"- Computed by [footprint-ai]({REPO_URL}) from `.footprint-ai/ledger.json` (no prompts, code or paths are kept).",
        "",
    ]
    return "\n".join(lines)


def readme_block(badge_rel: str, summary_rel: str) -> str:
    """The README's block: the badge, linking to the summary (it doesn't change with the numbers: no merge conflicts)."""
    return f"{MARK_START}\n[![AI footprint]({badge_rel})]({summary_rel})\n{MARK_END}"


def find_readme_block(text: str) -> tuple[int, int] | None:
    """Where the block is (start, end); None without one. Markers quoted as code (as this tool's own README does) don't count."""
    plain = re.sub(r"^(```|~~~).*?^\1|`[^`\n]+`", lambda m: " " * len(m.group()), text, flags=re.M | re.S)
    i, j = plain.find(MARK_START), plain.find(MARK_END)
    if i < 0 and j < 0:
        return None
    if i < 0 or j < i:
        raise ValueError(f"the README has a broken footprint-ai block ({MARK_START} … {MARK_END}): fix or remove it")
    return i, j + len(MARK_END)


def put_readme_block(text: str, block: str) -> str:
    """The block between the markers replaced; none yet: put under the first # heading (or at the top)."""
    at_ = find_readme_block(text)
    if at_:
        return text[:at_[0]] + block + text[at_[1]:]
    lines = text.split("\n")
    at = next((k + 1 for k, l in enumerate(lines) if l.startswith("# ")), 0)
    after = [""] if at < len(lines) and lines[at] != "" else []
    return "\n".join(lines[:at] + ([""] if at else []) + [block] + after + lines[at:])


def find_readme(repo: Path) -> Path | None:
    for name in ("README.md", "Readme.md", "readme.md", "README.markdown"):
        if (repo / name).exists():
            return repo / name
    return None


def count_into_ledger(ledger: dict, replies: list[dict], machine: str | None = None) -> tuple[int, int]:
    """This machine's replies added to the ledger (in memory), in its own form. (added or new, grown)."""
    if not replies:
        return 0, 0
    if ledger_detail(ledger) == "summary":
        return merge_machine(ledger, machine_id(machine), replies), 0
    return merge_sessions(ledger, sessions_of(replies))


def ledger_estimate(records: list[dict], coef: dict, grid: dict) -> dict:
    """estimate(), with the ledger's own count of replies (its records are per session and model)."""
    res = estimate(records, coef, grid["g_per_kwh"])
    res["replies"] = sum(r.get("replies", 1) for r in records)
    return res


def write_whole(path: Path, text: str) -> None:
    """`path` replaced in one step: a commit hook and the app writing at the same time never leave half a file."""
    import tempfile
    path = path.resolve()  # a link stays a link
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        if path.exists():
            mode = path.stat().st_mode & 0o7777
        else:
            umask = os.umask(0)
            os.umask(umask)
            mode = 0o666 & ~umask
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def ledger_text(ledger: dict) -> str:
    first = {k: ledger[k] for k in ("schema", "tool", "version") if k in ledger}
    return json.dumps({**first, **ledger}, indent=1, ensure_ascii=False) + "\n"


def write_outputs(repo: Path, ledger_path: Path, ledger: dict, res: dict, grid: dict, coef: dict, coef_hash: str,
                  readme: bool = True) -> tuple[list[Path], list[Path]]:
    """The ledger, badge, summary and README block written where their text differs. (all of them, the ones that changed)."""
    est = {"method_version": coef.get("method_version"), "coefficients_sha256_12": coef_hash, "grid": grid,
           "tokens": res["tokens"], "tokens_total": res["tokens_total"],
           **{s: {k: float(f"{v:.4g}") for k, v in res[s].items()} for s in SCENARIOS}}
    old = (ledger.get("estimate") or {})
    same = {k: v for k, v in old.items() if k != "date"} == est
    est["date"] = old.get("date") if same and old.get("date") else time.strftime("%Y-%m-%d", time.gmtime())
    ledger["estimate"] = est
    ledger.pop("readme", None)
    if not readme:
        ledger["readme"] = False  # said in the ledger, so that --check elsewhere doesn't ask for the block
    files: list[Path] = []
    changed: list[Path] = []

    def put(path: Path, text: str) -> None:
        if path.exists() and path.read_text(encoding="utf-8") == text:
            files.append(path)
            return
        write_whole(path, text)
        files.append(path)
        changed.append(path)

    badge, summary = ledger_path.parent / "badge.svg", ledger_path.parent / "SUMMARY.md"
    texts = {ledger_path: ledger_text(ledger), summary: summary_md(res, grid, est, ledger),
             badge: badge_svg("AI footprint", f"~{short(res['central']['kg_co2'])} kg CO₂e · {short(res['tokens_total'])} tokens", res["tokens_total"])}
    if any(not p.exists() or p.read_text(encoding="utf-8") != text for p, text in texts.items()):
        ledger["version"] = __version__  # who wrote these files; a newer version alone is no reason to write them again
        texts[ledger_path] = ledger_text(ledger)
    for path, text in texts.items():
        put(path, text)
    page = find_readme(repo)
    if page and readme:
        try:
            rel = os.path.relpath(badge, page.parent).replace(os.sep, "/")
            srel = os.path.relpath(summary, page.parent).replace(os.sep, "/")
            put(page, put_readme_block(page.read_text(encoding="utf-8"), readme_block(rel, srel)))
        except ValueError as e:
            sys.exit(f"footprint-ai: {e}")
    return files, changed


def check_files(repo: Path, ledger_path: Path, ledger: dict, coef: dict, coef_hash: str, readme: bool = True) -> tuple[list[str], list[str]]:
    """Whether the numbers in the committed files agree: (what is wrong, what is only worth knowing).
    The numbers, never the wording: a new way of writing the summary or badge doesn't make a repository out of date."""
    est = ledger.get("estimate")
    if not ledger_path.exists() or not isinstance(est, dict):
        return [f"{ledger_path.name}: missing, or without an estimate"], []
    wrong, notes = [], []
    records = ledger_records(ledger)
    tokens = {k: sum(r[k] for r in records) for k in TOKEN_KINDS}
    total = sum(tokens.values())
    try:
        if est["tokens"] != tokens or est["tokens_total"] != total:
            wrong.append(f"{ledger_path.name}: its counts add up to {total:,} tokens, its estimate is for {est['tokens_total']:,}")
        elif est["coefficients_sha256_12"] != coef_hash:
            notes.append(f"estimated with other coefficients ({est['coefficients_sha256_12']}, here {coef_hash}): energy, CO2 and water not checked")
        else:
            res = estimate(records, coef, est["grid"]["g_per_kwh"])
            off = [f"{s} {k}" for s in SCENARIOS for k, v in res[s].items() if abs(est[s][k] - v) > 0.001 * abs(v)]  # kept with 4 digits
            if off:
                wrong.append(f"{ledger_path.name}: its estimate doesn't follow from its counts ({', '.join(off)})")
    except (KeyError, TypeError) as e:
        wrong.append(f"{ledger_path.name}: its estimate is incomplete ({e})")
    for name in ("badge.svg", "SUMMARY.md"):
        path = ledger_path.parent / name
        m = TOKENS_MARK.search(path.read_text(encoding="utf-8")) if path.exists() else None
        if not m:
            wrong.append(f"{name}: missing, or without its token count")
        elif int(m.group(1)) != total:
            wrong.append(f"{name}: made for {int(m.group(1)):,} tokens, the ledger has {total:,}")
    page = find_readme(repo)
    if page and readme and ledger.get("readme") is not False:
        try:
            if not find_readme_block(page.read_text(encoding="utf-8")):
                wrong.append(f"{page.name}: without the footprint-ai block")
        except ValueError as e:
            wrong.append(str(e))
    return wrong, notes


# ---------- a repository's own options ----------
#
# Kept in the clone's git config (footprint-ai.*, never committed), so that the
# commit hook, a run by hand and the app all count the same way: with different
# --also or --machine they would miss replies or count them twice.

OPTION_KEYS = ("also", "machine", "detail", "country", "ledger", "readme")


def git_out(repo: Path, *args: str) -> str | None:
    """What a git command prints in `repo` (None if it fails)."""
    import subprocess
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})
    except OSError:
        return None
    return r.stdout if r.returncode == 0 else None


def hook_path(repo: Path) -> Path | None:
    out = git_out(repo, "rev-parse", "--git-path", "hooks/pre-commit")
    return repo / out.strip() if out and out.strip() else None


def hook_text(repo: Path) -> str:
    """The pre-commit hook, if it runs footprint-ai ('' if not)."""
    hook = hook_path(repo)
    try:
        text = hook.read_text(encoding="utf-8", errors="replace") if hook else ""
    except OSError:
        return ""
    return text if re.search(r"footprint.ai", text) and "--update" in text else ""


# the python and script a hook line starts with (as shlex_join writes them)
HOOK_COPY = re.compile(r"^((?:'[^'\n]*'|[^\s'#]+) (?:'([^'\n]*footprint_ai\.py)'|([^\s'#]*footprint_ai\.py)))(?= --update )", re.M)


def hook_copy(repo: Path) -> str | None:
    """The footprint_ai.py the repository's hook runs; None without a hook, or when it can't be told."""
    m = HOOK_COPY.search(hook_text(repo))
    return (m.group(2) or m.group(3)) if m else None


def point_hook_here(repo: Path) -> None:
    """The repository's hook (only its command: its options and anything else in it stay) and merge driver run this copy."""
    hook, text = hook_path(repo), hook_text(repo)
    if not hook or not HOOK_COPY.search(text):
        sys.exit(f"{repo.name}: its hook doesn't name a footprint_ai.py: change it by hand.")
    cmd = shlex_join([sys.executable, str(Path(__file__).resolve())])
    write_whole(hook, HOOK_COPY.sub(lambda m: cmd, text))
    install_merge_driver(repo, cmd)


def repo_options(repo: Path) -> dict:
    """{ also: [...], machine, detail, country, ledger, readme }: only what was set. A hook installed before
    these were kept in the git config still says them on its command line."""
    import shlex
    opts: dict = {}
    for item in (git_out(repo, "config", "--local", "-z", "--get-regexp", r"^footprint-ai\.") or "").split("\0"):
        key, _, value = item.partition("\n")
        name = key.partition(".")[2]
        if name == "also":
            opts.setdefault("also", []).append(value)
        elif name in OPTION_KEYS:
            opts[name] = value
    for line in hook_text(repo).splitlines():
        if "--update" not in line or line.lstrip().startswith("#"):
            continue
        try:
            words = shlex.split(line)
        except ValueError:
            continue
        said: dict = {}
        for flag, value in zip(words, words[1:]):
            if flag == "--also":
                said.setdefault("also", []).append(value)
            elif flag in ("--machine", "--detail", "--country", "--ledger"):
                said[flag[2:]] = value
        if "--no-readme" in words:
            said["readme"] = "false"
        opts = {**said, **opts}
    return opts


def save_options(repo: Path, opts: dict) -> bool:
    """The options given (the others stay as they were). False if git could not keep them."""
    for name, value in opts.items():
        if not value:
            continue
        git_out(repo, "config", "--local", "--unset-all", f"footprint-ai.{name}")
        for v in value if isinstance(value, list) else [value]:
            if git_out(repo, "config", "--local", "--add", f"footprint-ai.{name}", v) is None:
                return False
    return True


HOOK = """#!/bin/sh
# footprint-ai: the AI footprint of this repository updated at each commit
# (its ledger, badge and summary, and the README block), from this machine's sessions.
{branch}{cmd} --update --stage --quiet "$(git rev-parse --show-toplevel)"{extra} || echo "footprint-ai: not updated (see above)" >&2
exit 0
"""


MERGED_FILES = ("ledger.json", "badge.svg", "SUMMARY.md")


def install_hook(repo: Path, extra: list[str], branch: str | None = None) -> str:
    git = repo / ".git"
    if not git.is_dir():
        sys.exit(f"{repo} is not a git repository (no .git folder).")
    hook = git / "hooks" / "pre-commit"
    cmd = shlex_join([sys.executable, str(Path(__file__).resolve())])
    tail = (" " + shlex_join(extra)) if extra else ""
    only = (f'[ "$(git symbolic-ref --short HEAD 2>/dev/null)" = {shlex_join([branch])} ] || exit 0  # only on this branch\n'
            if branch else "")
    if hook.exists():
        sys.exit(f"{hook} exists already: add this line to it yourself:\n  "
                 f"{cmd} --update --stage --quiet \"$(git rev-parse --show-toplevel)\"{tail}")
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text(HOOK.format(cmd=cmd, extra=tail, branch=only), encoding="utf-8")
    hook.chmod(0o755)
    install_merge_driver(repo, cmd)
    return str(hook)


def install_merge_driver(repo: Path, cmd: str) -> None:
    """Branches that both updated the footprint merge without conflicts: .gitattributes (committed) names
    the driver for the generated files; this clone's git config says what runs it."""
    import subprocess
    attrs = repo / ".gitattributes"
    have = attrs.read_text(encoding="utf-8") if attrs.exists() else ""
    want = [f"{LEDGER_DIR}/{name} merge=footprint-ai" for name in MERGED_FILES]
    missing = [w for w in want if w not in have.splitlines()]
    if missing:
        attrs.write_text(have + ("" if not have or have.endswith("\n") else "\n") + "\n".join(missing) + "\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "config", "merge.footprint-ai.name", "footprint-ai: keeps the later count"], check=False)
    subprocess.run(["git", "-C", str(repo), "config", "merge.footprint-ai.driver", f"{cmd} --merge-driver %O %A %B %P"], check=False)


def merge_driver(base: str, ours: str, theirs: str, path: str) -> int:
    """git's merge driver for the generated files: the result in `ours`. A ledger: per machine, the side
    that counted further (its count includes the other's: counting is per machine, not per branch);
    per session, each count the larger; manual entries from both. The badge and summary: the side with
    more tokens (the next update redraws them from the merged ledger)."""
    a_text, b_text = Path(ours).read_text(encoding="utf-8"), Path(theirs).read_text(encoding="utf-8")
    if path.endswith(".json"):
        try:
            a, b = json.loads(a_text), json.loads(b_text)
        except ValueError:
            return 1
        for mid, m in (b.get("machines") or {}).items():
            mine = (a.setdefault("machines", {})).get(mid)
            if mine is None or (m.get("through") or "") > (mine.get("through") or ""):
                a["machines"][mid] = m
        if b.get("sessions"):
            merge_sessions(a, b["sessions"])
        for entry in b.get("manual") or []:
            if entry not in (a.setdefault("manual", [])):
                a["manual"].append(entry)
        if ((b.get("estimate") or {}).get("tokens_total") or 0) > ((a.get("estimate") or {}).get("tokens_total") or 0):
            a["estimate"] = b["estimate"]
            a.pop("version", None)  # it goes with the estimate, badge and summary kept
            if "version" in b:
                a["version"] = b["version"]
        Path(ours).write_text(ledger_text(a), encoding="utf-8")
        return 0
    count = lambda t: int(m.group(1)) if (m := TOKENS_MARK.search(t)) else -1
    if count(a_text) < 0 and count(b_text) < 0:
        return 1
    if count(b_text) > count(a_text):
        Path(ours).write_text(b_text, encoding="utf-8")
    return 0


def shlex_join(parts: list[str]) -> str:
    import shlex
    return " ".join(shlex.quote(p) for p in parts)


# ---------- output ----------

def fmt_n(x: float) -> str:
    return f"{x:,.0f}" if abs(x) >= 100 else f"{x:,.1f}" if abs(x) >= 1 else f"{x:.2g}"


def how_many(x: float) -> str:
    """How many of an everyday thing: below one, also as "1 in N" (0.21 (1 in 5))."""
    return f"{fmt_n(x)} (1 in {round(1 / x):,})" if 0 < x < 0.67 else fmt_n(x)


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
    eq = load_equivalents()
    if eq:
        lines += ["", "Central case, roughly"]
        lines += [f"  {how_many(res['central'][e['of']] / e['per'])} {e['label']}" for e in eq]
    if by:
        lines += ["", f"By {by}", f"  {by:20}{'tokens':>16}{'kWh (central)':>16}{'kg CO2':>10}"]
        for key, rs in group(replies, by).items():
            g = estimate(rs, coef, grid["g_per_kwh"])
            lines.append(f"  {key[:20]:20}{g['tokens_total']:>16,}{fmt_n(g['central']['kwh']):>16}{fmt_n(g['central']['kg_co2']):>10}")
    lines += ["", "Energy per token is an assumption (no provider publishes it): read the range, not the central",
              "figure alone. Method and sources: README.md."]
    return "\n".join(lines)


def given_options(a: argparse.Namespace) -> dict:
    """The options of this command line that belong to the repository."""
    return {"also": [str(Path(p).expanduser().resolve()) for p in a.also], "machine": a.machine, "detail": a.detail,
            "country": a.country, "ledger": str(Path(a.ledger).expanduser().resolve()) if a.ledger else None,
            "readme": "false" if a.no_readme else None}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="footprint-ai", description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repos", nargs="*", help="folders Claude Code was used in (default: the current one)")
    ap.add_argument("--all", action="store_true", help="every project with sessions")
    ap.add_argument("--subdirs", action="store_true", help="also sessions started in subfolders of the given folders")
    ap.add_argument("--claude-dir", help="Claude Code's folder (default: $CLAUDE_CONFIG_DIR or ~/.claude)")
    ap.add_argument("--since", help="only replies from this date (YYYY-MM-DD)")
    ap.add_argument("--until", help="only replies up to this date (YYYY-MM-DD)")
    ap.add_argument("--country", help="grid for the CO2 estimate: ISO code or OWID name (default: USA; "
                                      "with --from-ledger: the grid the ledger was last estimated with)")
    ap.add_argument("--compare", default="", help="other grids to compare, comma separated (e.g. FRA,DEU,World)")
    ap.add_argument("--year", type=int, help="grid data year (default: the latest)")
    ap.add_argument("--grid", type=float, help="grid carbon intensity in g CO2/kWh (skips the download)")
    ap.add_argument("--offline", action="store_true", help="never download (use the cached grid data or --grid)")
    ap.add_argument("--coefficients", help="your own coefficients file (default: coefficients.json beside this script)")
    ap.add_argument("--by", choices=["month", "day", "session", "model", "project"], help="a breakdown")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    g = ap.add_argument_group("keeping it in the repository")
    g.add_argument("--update", action="store_true",
                   help="merge this machine's sessions into the repository's ledger (.footprint-ai/ledger.json), "
                        "then write its badge, its summary and the README block")
    g.add_argument("--from-ledger", action="store_true",
                   help="use only the ledger, no sessions (e.g. in CI); with --update: rewrite the badge and README from it")
    g.add_argument("--ledger", help="the ledger file (default: <repo>/.footprint-ai/ledger.json)")
    g.add_argument("--no-readme", action="store_true", help="with --update: leave the README alone (the badge is still written)")
    g.add_argument("--stage", action="store_true", help="with --update: git add what was written (for a pre-commit hook)")
    g.add_argument("--install-hook", action="store_true", help="add a git pre-commit hook running --update to the repository "
                                                              "(with the --also, --detail and --machine given)")
    g.add_argument("--hook-branch", help="with --install-hook: update only on commits to this branch (e.g. main)")
    g.add_argument("--detail", choices=["summary", "sessions"],
                   help="a new ledger's form: summary (default: totals and a checkpoint per machine) or sessions (counts per session and day)")
    g.add_argument("--also", action="append", default=[], metavar="OLD_PATH",
                   help="also count the sessions recorded under another folder (the repository's former place); repeatable")
    g.add_argument("--machine", help="this machine's name in a summary ledger (default: a hash, the same at each run)")
    g.add_argument("--check", action="store_true",
                   help="with --update: write nothing, exit 1 if the ledger, badge or README are out of date (for CI)")
    g.add_argument("--quiet", action="store_true", help="print nothing unless something goes wrong")
    g.add_argument("--merge-driver", nargs=4, metavar=("BASE", "OURS", "THEIRS", "PATH"), help=argparse.SUPPRESS)
    r = ap.add_argument_group("several repositories (the list the app shows too)")
    r.add_argument("--track", action="store_true", help="add the given repositories to the list to keep up to date; --also, --machine, "
                   "--detail, --country, --ledger and --no-readme are kept in the clone's git config")
    r.add_argument("--untrack", action="store_true", help="take the given repositories off the list (their files stay)")
    r.add_argument("--look-in", action="append", default=[], metavar="FOLDER", help="also find the repositories inside this folder (they are only shown)")
    r.add_argument("--overview", action="store_true", help="every repository's numbers and the total (writes nothing)")
    r.add_argument("--update-all", action="store_true", help="--update for every repository on the list (never commits)")
    ap.add_argument("--version", action="version", version=f"footprint-ai {__version__}")
    a = ap.parse_args(argv)

    if a.merge_driver:
        return merge_driver(*a.merge_driver)
    if a.track or a.untrack or a.look_in or a.overview or a.update_all:
        import footprint_repos
        return footprint_repos.command(a)
    repo = Path((a.repos or ["."])[0]).expanduser().resolve()
    if a.install_hook:
        if not save_options(repo, given_options(a)):
            print(f"footprint-ai: could not keep the options in {repo}'s git config (the hook has them).", file=sys.stderr)
        extra = [x for p in a.also for x in ("--also", str(Path(p).expanduser().resolve()))]
        extra += (["--detail", a.detail] if a.detail else []) + (["--machine", a.machine] if a.machine else [])
        where = install_hook(repo, extra, a.hook_branch)
        print(f"Installed {where}: each commit{' to ' + a.hook_branch if a.hook_branch else ''} now updates the footprint (ledger, badge, README).")
        return 0
    if (a.update or a.from_ledger) and (a.all or len(a.repos) > 1):
        sys.exit("--update and --from-ledger work on one repository at a time.")
    if a.update and not a.from_ledger:  # the repository's own options, where this command line says nothing
        kept_opts = repo_options(repo)
        a.also = a.also or kept_opts.get("also", [])
        a.machine = a.machine or kept_opts.get("machine")
        a.detail = a.detail or kept_opts.get("detail")
        a.country = a.country or kept_opts.get("country")
        a.ledger = a.ledger or kept_opts.get("ledger")
        a.no_readme = a.no_readme or kept_opts.get("readme") == "false"
    until = f"{a.until}T23:59:59.999Z" if a.until and len(a.until) == 10 else a.until
    ledger_path = Path(a.ledger).expanduser() if a.ledger else repo / LEDGER_DIR / "ledger.json"
    uses_ledger = a.update or a.from_ledger

    replies: list[dict] = []
    dirs: list[Path] = []
    if not a.from_ledger:
        try:
            dirs = project_dirs(claude_dir(a.claude_dir), (a.repos or ["."]) + a.also, a.all, a.subdirs)
            replies = read_usage(dirs, None if uses_ledger else a.since, None if uses_ledger else until)
        except SystemExit as e:
            if not a.update:
                raise
            if not a.quiet:
                print(f"footprint-ai: no sessions read here ({e}); using the ledger as it is.", file=sys.stderr)
    ledger = None
    merged = (0, 0)
    if uses_ledger:
        ledger = load_ledger(ledger_path, a.detail)
        detail = ledger_detail(ledger)
        mid = machine_id(a.machine)
        if a.check:
            if not a.update:
                sys.exit("--check goes with --update.")
            wrong, notes = check_files(repo, ledger_path, ledger, *load_coefficients(a.coefficients), not a.no_readme)
            if any(count_into_ledger(ledger, replies, a.machine)):
                wrong.append("this machine has replies the ledger doesn't count yet")
            for text in notes if not a.quiet else []:
                print(f"footprint-ai: {text}")
            if wrong:
                newer = written_by_newer(ledger)
                say = (f"this check is version {__version__}, older than the {newer} that wrote these files, so they may be fine. Update the "
                       "check first (in a GitHub workflow, the commit or tag after \"footprint-ai@\"). What it found"
                       if newer else "out of date (run footprint-ai --update locally and commit)")
                print(f"footprint-ai: {say}:\n  " + "\n  ".join(wrong), file=sys.stderr)
                return 1
            if not a.quiet:
                print("footprint-ai: the ledger, badge, summary and README agree.")
            return 0
        if a.update:
            merged = count_into_ledger(ledger, replies, a.machine)
        records = ledger_records(ledger, a.since, until)
    else:
        records = replies
    if not records:
        sys.exit("No token usage found" + (f" (and nothing in {ledger_path})" if uses_ledger else " in those sessions."))
    coef, coef_hash = load_coefficients(a.coefficients)

    table = None
    kept = ((ledger or {}).get("estimate") or {}).get("grid")
    if a.grid is not None:
        grid = {"where": "given", "year": a.year or 0, "g_per_kwh": a.grid, "source": "--grid"}
    elif a.from_ledger and kept and not a.country and not a.year:
        grid = kept  # the same grid as when it was written: a check in CI doesn't move with new yearly data
    else:
        table = owid_table(a.offline)
        grid = grid_intensity(table, a.country or "USA", a.year)
    extra = []
    for w in [x for x in a.compare.split(",") if x.strip()]:
        table = table or owid_table(a.offline)
        extra.append(grid_intensity(table, w, a.year))

    res = ledger_estimate(records, coef, grid) if uses_ledger else estimate(records, coef, grid["g_per_kwh"])

    written = []
    if a.update:
        page = find_readme(repo)
        # the README gets its block once; from then on it is the user's alone, and so are edits not staged yet
        page_state = git_out(repo, "status", "--porcelain", "--", str(page)) if a.stage and page else None
        page_clean = page_state is not None and (not page_state or page_state[1] == " ")
        written, changed = write_outputs(repo, ledger_path, ledger, res, grid, coef, coef_hash, not a.no_readme)
        if a.stage:
            import subprocess
            inside = [str(p) for p in written if repo in p.resolve().parents  # a ledger kept elsewhere isn't committed
                      and (p != page or (p in changed and page_clean))]
            if page in changed and not page_clean:
                print(f"footprint-ai: its block was added to {page.name}, which has edits of yours not staged: commit it when you like",
                      file=sys.stderr)
            if inside:
                subprocess.run(["git", "-C", str(repo), "add", "--", *inside], check=False)

    if a.quiet:
        return 0
    if a.json:
        out = {"version": __version__, "method_version": coef.get("method_version"), "coefficients_sha256_12": coef_hash,
               "source": "ledger" if uses_ledger else "sessions", "projects": len(dirs), "grid": grid, "compare": extra, **res}
        if a.by:
            out["by_" + a.by] = {k: estimate(rs, coef, grid["g_per_kwh"]) for k, rs in group(records, a.by).items()}
        print(json.dumps(out, indent=2))
    else:
        print(report(res, grid, coef, coef_hash, records, extra, a.by))
        if a.update:
            if detail == "summary":
                me = ledger.get("machines", {}).get(mid, {})
                print(f"\nLedger: {ledger_path} (summary; {len(ledger.get('machines', {}))} machine(s); this one, {mid}: "
                      f"{merged[0]:,} replies added, counted through {me.get('through') or '—'})")
            else:
                print(f"\nLedger: {ledger_path} ({len(ledger['sessions'])} sessions; {merged[0]} new, {merged[1]} grown"
                  + (f"; {len(ledger['manual'])} added by hand" if ledger.get('manual') else "") + ")")
            print("Written: " + ", ".join(str(p) for p in written[1:]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
