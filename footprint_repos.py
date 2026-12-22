"""footprint-ai for several repositories: the list to keep up to date, what is
found on this machine, and the total. Used by --track, --overview, --update-all
and by the app (footprint_window.py). Standard library only.

- Tracked repositories are the ones you put on the list. Only these are ever
  written to, and nothing is ever committed.
- Everything else Claude Code was used in is shown, from its sessions, read-only.

Copyright (C) 2026 The footprint-ai contributors. GNU GPL, version 3 or later.
"""

from __future__ import annotations

import copy
import json
import os
import re
import sys
from pathlib import Path

import footprint_ai as core

FAILURES = (SystemExit, OSError, ValueError, KeyError, TypeError, AttributeError)  # one bad repository never stops the others
SKIPPED_FOLDERS = {"node_modules", "venv", "__pycache__", "site-packages"}
LOOK_DEPTH = 5


# ---------- the list ----------

def list_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    return (Path(base).expanduser() if base else Path.home() / ".config") / "footprint-ai" / "repositories.json"


def load_list() -> dict:
    """{ tracked: [paths], look_in: [paths], update_on_open: bool }"""
    out = {"tracked": [], "look_in": [], "update_on_open": True}
    path = list_path()
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            for k in ("tracked", "look_in"):
                out[k] = [str(x) for x in data.get(k) or []]
            out["update_on_open"] = bool(data.get("update_on_open", True))
        except (ValueError, AttributeError, TypeError) as e:
            sys.exit(f"{path} can't be read ({e}): fix or delete it.")
    return out


def save_list(conf: dict) -> None:
    core.write_whole(list_path(), json.dumps(conf, indent=1, ensure_ascii=False) + "\n")


def repo_root(path: Path) -> Path | None:
    """The git repository `path` is in (a worktree's .git is a file)."""
    path = path.expanduser().resolve()
    return next((p for p in (path, *path.parents) if (p / ".git").exists()), None)


def track(path: str | Path) -> Path:
    root = repo_root(Path(path))
    if root is None:
        sys.exit(f"{path} is not in a git repository.")
    conf = load_list()
    if str(root) not in conf["tracked"]:
        conf["tracked"].append(str(root))
        save_list(conf)
    return root


def untrack(path: str | Path) -> None:
    given = Path(path).expanduser().resolve()
    root = repo_root(given) or given
    conf = load_list()
    if str(root) not in conf["tracked"]:
        sys.exit(f"{root} is not on the list.")
    conf["tracked"].remove(str(root))
    save_list(conf)


def look_in(path: str | Path) -> Path:
    folder = Path(path).expanduser().resolve()
    if not folder.is_dir():
        sys.exit(f"{folder} is not a folder.")
    conf = load_list()
    if str(folder) not in conf["look_in"]:
        conf["look_in"].append(str(folder))
        save_list(conf)
    return folder


# ---------- finding repositories ----------

def session_folder(project: Path) -> Path | None:
    """The folder a project's sessions were started in. Its name can't be read back (/, - and . are all '-'),
    but the sessions say it: the first folder named in them that gives this name."""
    for f in sorted(project.glob("*.jsonl")):
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if '"cwd"' not in line:
                        continue
                    try:
                        cwd = json.loads(line).get("cwd")
                    except (ValueError, AttributeError):
                        continue
                    if isinstance(cwd, str) and core.encode_project(Path(cwd)) == project.name:
                        return Path(cwd)
        except OSError:
            continue
    return None


def repos_inside(folder: Path) -> list[Path]:
    """The git repositories in a folder (not the ones inside another repository, nor in hidden folders)."""
    found = []
    base = len(folder.parts)
    for here, dirs, files in os.walk(folder):
        if ".git" in dirs or ".git" in files:
            found.append(Path(here))
            dirs.clear()
        elif len(Path(here).parts) - base >= LOOK_DEPTH:
            dirs.clear()
        else:
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in SKIPPED_FOLDERS)
    return found


# ---------- counting ----------

class Method:
    """The coefficients and the grids, read once for all the repositories."""

    def __init__(self, claude_dir: str | None = None, coefficients: str | None = None, grid: float | None = None,
                 country: str | None = None, offline: bool = False):
        self.projects = core.claude_dir(claude_dir) / "projects"
        self.coef, self.coef_hash = core.load_coefficients(coefficients)
        self.given, self.country, self.offline = grid, country, offline
        self._table: list[dict] | None = None

    def grid(self, country: str | None = None) -> dict:
        """As --update chooses it: --grid, else the repository's country, else --country, else the USA."""
        if self.given is not None:
            return {"where": "given", "year": 0, "g_per_kwh": self.given, "source": "--grid"}
        if self._table is None:
            self._table = core.owid_table(self.offline)
        return core.grid_intensity(self._table, country or self.country or "USA")


def count_repo(repo: Path, m: Method) -> dict:
    """A tracked repository's ledger with this machine's new replies added, in memory: what --update would write."""
    opts = core.repo_options(repo)
    names = [core.encode_project(p) for p in (repo, *(Path(p) for p in opts.get("also", [])))]
    dirs = [d for n in dict.fromkeys(names) if (d := m.projects / n).is_dir()]
    replies = core.read_usage(dirs)
    path = Path(opts["ledger"]).expanduser() if opts.get("ledger") else repo / core.LEDGER_DIR / "ledger.json"
    exists = path.exists()
    ledger = core.load_ledger(path, opts.get("detail"))
    before = sum(r["replies"] for r in core.ledger_records(ledger))
    core.count_into_ledger(ledger, replies, opts.get("machine"))
    records = core.ledger_records(ledger)
    grid = m.grid(opts.get("country"))
    return {"opts": opts, "dirs": dirs, "ids": {r["id"] for r in replies}, "ledger_path": path, "exists": exists,
            "ledger": ledger, "records": records, "grid": grid, "res": core.ledger_estimate(records, m.coef, grid),
            "pending": sum(r["replies"] for r in records) - before}


def by_model(records: list[dict]) -> dict[str, int]:
    out = {k: sum(r[t] for r in rs for t in core.TOKEN_KINDS) for k, rs in core.group(records, "model").items()}
    return dict(sorted(((k, v) for k, v in out.items() if v), key=lambda kv: -kv[1]))


def nothing(m: Method) -> dict:
    return core.estimate([], m.coef, 0)


def add_up(results: list[dict], m: Method) -> dict:
    """Estimates added (each keeps its own grid)."""
    out = nothing(m)
    for r in results:
        out["tokens_total"] += r["tokens_total"]
        out["replies"] += r["replies"]
        for k in core.TOKEN_KINDS:
            out["tokens"][k] += r["tokens"][k]
        for s in core.SCENARIOS:
            for k in out[s]:
                out[s][k] += r[s][k]
    return out


HOOK_SAYS = {"missing": ("Hook broken", "Its commit hook runs a copy of footprint-ai that is no longer there"),
             "old": ("Old hook", "Its commit hook runs an older version of footprint-ai"),
             "other": ("Other hook", "Its commit hook runs another copy of footprint-ai, not older than this one")}


def hook_state(copy_path: str | None) -> str | None:
    """What to say about the copy a hook runs: None (this one, or it can't be told), or a key of HOOK_SAYS."""
    if not copy_path or Path(copy_path).resolve() == Path(core.__file__).resolve():
        return None
    try:
        text = Path(copy_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "missing"
    m = re.search(r'^__version__ = "(\d+)\.(\d+)\.(\d+)"', text, re.M)
    return "other" if m and tuple(map(int, m.groups())) >= tuple(map(int, core.__version__.split("."))) else "old"


def tracked_row(repo: Path, m: Method) -> tuple[dict, dict | None]:
    row = {"path": str(repo), "name": repo.name, "tracked": True, "repository": True, "res": nothing(m), "models": {},
           "pending": 0, "counted": None, "machines": 0, "manual": 0, "hook": False, "hook_copy": None, "hook_state": None, "uncommitted": False, "error": None}
    if not (repo / ".git").exists():
        row["error"] = "Not found: moved, deleted or on a disk that isn't connected"
        return row, None
    try:
        c = count_repo(repo, m)
    except FAILURES as e:
        row["error"] = str(e) or type(e).__name__
        return row, None
    ledger = c["ledger"]
    row.update(res=c["res"], models=by_model(c["records"]), pending=c["pending"], grid=c["grid"],
               counted=(ledger.get("estimate") or {}).get("date"), machines=len(ledger.get("machines") or {}),
               manual=len(ledger.get("manual") or []), hook=bool(core.hook_text(repo)), hook_copy=core.hook_copy(repo),
               uncommitted=bool((core.git_out(repo, "status", "--porcelain", "--", core.LEDGER_DIR) or "").strip()))
    row["hook_state"] = hook_state(row["hook_copy"])
    return row, c


def overview(m: Method) -> dict:
    """{ tracked: [rows], other: [rows], unused: [paths], total, tracked_total, other_total, overlap }. Writes nothing.
    tracked: the whole ledgers (every machine, and what was added by hand) with this machine's new replies.
    other: this machine's sessions in any other place, each reply once."""
    conf = load_list()
    tracked, used, seen = [], set(), set()
    for p in conf["tracked"]:
        repo = Path(p)
        row, c = tracked_row(repo, m)
        tracked.append(row)
        if c:
            used.update(c["dirs"])
            seen |= c["ids"]
        else:  # its sessions are its own even when its ledger can't be read
            used.add(m.projects / core.encode_project(repo))

    other = []
    for d in sorted(m.projects.iterdir()) if m.projects.is_dir() else []:
        if not d.is_dir() or d in used:
            continue
        replies = [r for r in core.read_usage([d]) if r["id"] not in seen]
        if not replies:
            continue
        seen |= {r["id"] for r in replies}
        folder = session_folder(d)
        there = folder is not None and folder.is_dir()
        is_repo = there and (folder / ".git").exists()
        row = {"path": str(folder) if folder else None, "name": folder.name if folder else d.name, "tracked": False,
               "repository": is_repo, "there": there, "models": by_model(replies), "ledger_tokens": None,
               "last": max(r["time"] for r in replies)[:10], "grid": m.grid(),
               "res": core.estimate(replies, m.coef, m.grid()["g_per_kwh"])}
        other.append(row)

    known = {r["path"] for r in tracked + other}
    unused = []
    for folder in conf["look_in"]:
        for repo in repos_inside(Path(folder)):
            if str(repo) not in known:
                known.add(str(repo))
                unused.append({"path": str(repo), "name": repo.name, "tracked": False, "repository": True, "ledger_tokens": None})
    for row in other + unused:
        if row["repository"]:
            row["ledger_tokens"] = committed_tokens(Path(row["path"]))
    for rows in (tracked, other):
        rows.sort(key=lambda r: -r["res"]["tokens_total"])
    unused.sort(key=lambda r: (not r["ledger_tokens"], r["name"].lower()))
    mine, rest = add_up([r["res"] for r in tracked], m), add_up([r["res"] for r in other], m)
    return {"tracked": tracked, "other": other, "unused": unused, "tracked_total": mine, "other_total": rest,
            "total": add_up([mine, rest], m), "method_version": m.coef.get("method_version"), "coefficients_sha256_12": m.coef_hash,
            # usage added by hand may describe sessions that are still here, in another folder
            "overlap": sum(r["manual"] for r in tracked) if other else 0}


def committed_tokens(repo: Path) -> int | None:
    """What an untracked repository's own ledger says (shown, never added to the total: it may be other people's)."""
    try:
        est = json.loads((repo / core.LEDGER_DIR / "ledger.json").read_text(encoding="utf-8"))["estimate"]
        return int(est["tokens_total"])
    except FAILURES:
        return None


# ---------- updating ----------

def merging(repo: Path) -> bool:
    """Whether git is in the middle of something there: its files are not ours to touch."""
    out = core.git_out(repo, "rev-parse", "--absolute-git-dir")
    return bool(out) and any((Path(out.strip()) / n).exists() for n in
                             ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply"))


def update_repo(repo: Path, m: Method) -> dict:
    """--update for one repository, never committing. { path, state: updated|current|empty|failed, message, files }"""
    out = {"path": str(repo), "state": "failed", "message": "", "files": []}
    try:
        if not (repo / ".git").exists():
            out["message"] = "not found"
            return out
        if merging(repo):
            out["message"] = "a merge or rebase is in progress: finish it first"
            return out
        c = count_repo(repo, m)
        if not c["records"]:
            return {**out, "state": "empty", "message": "no usage found yet"}
        _, changed = core.write_outputs(repo, c["ledger_path"], copy.deepcopy(c["ledger"]), c["res"], c["grid"], m.coef,
                                           m.coef_hash, readme=c["opts"].get("readme") != "false")
    except FAILURES as e:
        return {**out, "message": str(e) or type(e).__name__}
    if not changed:
        return {**out, "state": "current", "message": "already up to date"}
    return {**out, "state": "updated", "message": f"{c['pending']:,} new replies", "files": [str(p) for p in changed]}


def update_all(m: Method) -> list[dict]:
    return [update_repo(Path(p), m) for p in load_list()["tracked"]]


# ---------- the command ----------

def print_overview(o: dict) -> None:
    head = f"{'tokens':>10}{'kWh':>9}{'kg CO2e':>9}{'water L':>9}"

    def line(name: str, res: dict, note: str = "") -> str:
        c = res["central"]
        return (f"  {name[:34]:34}{core.short(res['tokens_total']):>10}{core.fmt_n(c['kwh']):>9}{core.fmt_n(c['kg_co2']):>9}"
                f"{core.fmt_n(c['water_l']):>9}{'  ' + note if note else ''}")

    print(f"{'Tracked repositories (central estimate)':36}{head}")
    for r in o["tracked"]:
        notes = [r["error"]] if r["error"] else [n for n in (
            f"{r['pending']:,} replies to add" if r["pending"] else "", "" if r["hook"] else "no hook",
            HOOK_SAYS[r["hook_state"]][0].lower() if r["hook_state"] else "",
            "not committed" if r["uncommitted"] else "") if n]
        print(line(r["name"], r["res"], "; ".join(notes)))
    if not o["tracked"]:
        print("  none yet: footprint-ai --track REPO")
    print(f"\n{'Other sessions on this machine':36}{head}")
    for r in o["other"]:
        print(line(r["name"], r["res"], (r["path"] or "") + ("" if r["repository"] else " (not a repository)")))
    if o["unused"]:
        print("\nRepositories without sessions here: " + ", ".join(r["name"] for r in o["unused"]))
    t = o["total"]
    print(f"\n{'Total':36}{head}\n{line('central', t)}")
    print("  low to high: " + ", ".join(f"{core.short(t['low'][k])} to {core.short(t['high'][k])} {u}" for k, u in
                                         (("kwh", "kWh"), ("kg_co2", "kg CO2e"), ("water_l", "L of water"))))
    if o["overlap"]:
        print(f"  {o['overlap']} entries added by hand are in the tracked repositories: if their sessions are also "
              "listed under \"Other\", they count twice in the total.")


def command(a) -> int:
    """--track, --untrack, --look-in, --update-all, --overview (in that order when given together)."""
    if a.all or a.update or a.install_hook or a.from_ledger or a.check or a.by or a.since or a.until or a.year:
        sys.exit("--track, --untrack, --look-in, --overview and --update-all can't be combined with --all, --update, "
                 "--install-hook, --from-ledger, --check, --by, --since, --until or --year.")
    if a.track and a.untrack:
        sys.exit("--track or --untrack, not both.")
    given = core.given_options(a)
    if any(given.values()) and not a.track and set(k for k, v in given.items() if v) - {"country"}:
        sys.exit("--also, --machine, --detail, --ledger and --no-readme belong to a repository: give them with --track REPO.")
    if a.repos and not (a.track or a.untrack):
        sys.exit("--overview and --update-all take the list, not folders: add one with --track REPO.")
    say = (lambda *x: None) if a.quiet else print
    if (a.also or a.machine or a.ledger) and len(a.repos) > 1:
        sys.exit("--also, --machine and --ledger belong to one repository: track them one at a time.")
    for p in (a.repos or ["."]) if a.track else []:
        root = repo_root(Path(p))
        if root and not core.save_options(root, given):
            sys.exit(f"footprint-ai: could not keep the options in {root}'s git config.")
        say(f"Tracked: {track(p)}")
    for p in (a.repos or ["."]) if a.untrack else []:
        untrack(p)
        say(f"No longer tracked (its files stay): {p}")
    for p in a.look_in:
        say(f"Repositories inside {look_in(p)} are now shown.")
    if not (a.update_all or a.overview):
        return 0
    m = Method(a.claude_dir, a.coefficients, a.grid, a.country, a.offline)
    failed = False
    if a.update_all:
        results = update_all(m)
        failed = any(r["state"] == "failed" for r in results)
        for r in results:
            if r["state"] == "failed":
                print(f"{r['path']}: not updated: {r['message']}", file=sys.stderr)
            elif not (a.quiet or a.json):
                print(f"{r['path']}: {r['message']}")
        if not results:
            say("Nothing is tracked yet: footprint-ai --track REPO")
        if a.json and not a.overview:
            print(json.dumps(results, indent=2))
    if a.overview:
        o = overview(m)
        if a.json:
            print(json.dumps(o, indent=2, ensure_ascii=False))
        else:
            print_overview(o)
    return 1 if failed else 0
