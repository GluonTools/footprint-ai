"""Tests: sessions read (each reply once), the estimate, the grid lookup, the command. No network."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import footprint_ai as tf  # noqa: E402


def reply(mid, model="claude-x", t="2026-01-05T10:00:00Z", **usage):
    u = {"input_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, "output_tokens": 0, **usage}
    return json.dumps({"type": "assistant", "timestamp": t, "requestId": "req_" + mid,
                       "message": {"id": mid, "model": model, "usage": u, "content": [{"type": "text", "text": "secret words"}]}})


class Sessions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.repo = Path("/work/my_repo.v2")
        proj = self.root / "projects" / tf.encode_project(self.repo)
        (proj / "s1" / "subagents").mkdir(parents=True)
        # a reply over two lines (same id, same usage), another reply, a line without usage, a broken line
        (proj / "s1.jsonl").write_text("\n".join([
            reply("m1", input_tokens=10, cache_read_input_tokens=1000, output_tokens=50),
            reply("m1", input_tokens=10, cache_read_input_tokens=1000, output_tokens=50),
            reply("m2", t="2026-02-01T00:00:00Z", cache_creation_input_tokens=200, output_tokens=5),
            json.dumps({"type": "user", "message": {"content": "hello"}}),
            "{not json",
        ]) + "\n")
        (proj / "s1" / "subagents" / "agent-a.jsonl").write_text(reply("m3", model="claude-small", output_tokens=7) + "\n")
        (self.root / "projects" / (tf.encode_project(self.repo) + "-sub")).mkdir()
        (self.root / "projects" / (tf.encode_project(self.repo) + "-sub") / "s2.jsonl").write_text(reply("m4", output_tokens=1) + "\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_project_folder_name(self):
        self.assertEqual(tf.encode_project(Path("/home/a/Repos/GitHub/My_App.x")), "-home-a-Repos-GitHub-My-App-x")

    def test_each_reply_counted_once_subagents_included(self):
        dirs = tf.project_dirs(self.root, [str(self.repo)], False, False)
        rs = tf.read_usage(dirs)
        self.assertEqual(sorted(r["id"] for r in rs), ["m1", "m2", "m3"])
        tot = {k: sum(r[k] for r in rs) for k in tf.TOKEN_KINDS}
        self.assertEqual(tot, {"input": 10, "cache_write": 200, "cache_read": 1000, "output": 62})

    def test_subdirs_and_period(self):
        dirs = tf.project_dirs(self.root, [str(self.repo)], False, True)
        self.assertEqual(len(dirs), 2)
        rs = tf.read_usage(dirs, since="2026-01-31")
        self.assertEqual([r["id"] for r in rs], ["m2"])

    def test_estimate(self):
        coef = {"energy_wh_per_token": {k: {"low": 0.001, "central": 0.002, "high": 0.004} for k in tf.TOKEN_KINDS},
                "pue": {"low": 1, "central": 1.5, "high": 2},
                "water_l_per_kwh": {"onsite": {"low": 1, "central": 1, "high": 1}, "offsite": {"low": 1, "central": 2, "high": 3}},
                "model_scale": {"*small*": 0}}
        rs = [{"model": "claude-x", "input": 0, "cache_write": 0, "cache_read": 500, "output": 500},
              {"model": "claude-small", "input": 0, "cache_write": 0, "cache_read": 0, "output": 1000}]
        res = tf.estimate(rs, coef, grid_g_per_kwh=500)
        self.assertEqual(res["tokens_total"], 2000)
        self.assertAlmostEqual(res["central"]["kwh"], 1000 * 0.002 * 1.5 / 1000)  # the small model weighs 0
        self.assertAlmostEqual(res["central"]["kg_co2"], res["central"]["kwh"] * 0.5)
        # cooling water on the servers' energy (kWh / PUE), the power plants' on the data centre's
        self.assertAlmostEqual(res["central"]["water_l"], res["central"]["kwh"] / 1.5 * 1 + res["central"]["kwh"] * 2)
        self.assertLess(res["low"]["kwh"], res["central"]["kwh"])
        self.assertLess(res["central"]["kwh"], res["high"]["kwh"])

    def test_default_coefficients_bracket_published_per_prompt_figures(self):
        coef, _ = tf.load_coefficients(None)
        chat = [{"model": "m", "input": 1000, "cache_write": 0, "cache_read": 0, "output": 500}]
        res = tf.estimate(chat, coef, 400)
        wh = {s: res[s]["kwh"] * 1000 / coef["pue"][s] for s in tf.SCENARIOS}
        self.assertLess(wh["low"], 0.24)   # Google 2025, median Gemini text prompt
        self.assertGreater(wh["high"], 0.3)  # Epoch AI 2025, a typical GPT-4o query

    def test_equivalents(self):
        eq = tf.load_equivalents()
        self.assertTrue({e["of"] for e in eq} == {"kg_co2", "kwh", "water_l"})
        self.assertTrue(all(e.get("icon") and e.get("short") for e in eq))  # the app's tiles
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "eq.json"
            bad.write_text('{"equivalents": [{"of": "kwh", "per": 0, "label": "x"}, {"of": "kwh", "per": 2, "label": "ok"}]}')
            self.assertEqual([e["label"] for e in tf.load_equivalents(str(bad))], ["ok"])
            bad.write_text("not json")
            self.assertEqual(tf.load_equivalents(str(bad)), [])

    def test_grid_lookup(self):
        table = [{"entity": "France", "code": "FRA", "year": 2023, "g_per_kwh": 56.0},
                 {"entity": "France", "code": "FRA", "year": 2024, "g_per_kwh": 44.0},
                 {"entity": "World", "code": "OWID_WRL", "year": 2024, "g_per_kwh": 470.0}]
        self.assertEqual(tf.grid_intensity(table, "fra")["g_per_kwh"], 44.0)
        self.assertEqual(tf.grid_intensity(table, "France", 2023)["year"], 2023)
        self.assertEqual(tf.grid_intensity(table, "World")["g_per_kwh"], 470.0)
        with self.assertRaises(SystemExit):
            tf.grid_intensity(table, "Atlantis")

    def test_command_never_prints_the_conversation(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            tf.main([str(self.repo), "--claude-dir", str(self.root), "--grid", "300", "--json", "--by", "model"])
        data = json.loads(out.getvalue())
        self.assertEqual(data["tokens_total"], 1272)
        self.assertEqual(data["grid"]["g_per_kwh"], 300)
        self.assertEqual(set(data["by_model"]), {"claude-x", "claude-small"})
        self.assertNotIn("secret", out.getvalue())
        text = io.StringIO()
        with contextlib.redirect_stdout(text):
            tf.main([str(self.repo), "--claude-dir", str(self.root), "--grid", "300"])
        self.assertIn("cache reads", text.getvalue())


class Ledger(Sessions):
    """The ledger kept in the repository: merged, kept when sessions go, read alone in CI; the badge and README block."""

    detail = ["--detail", "sessions"]

    def cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            tf.main([*args, "--claude-dir", str(self.root), "--grid", "300", *(self.detail if "--update" in args else [])])
        return out.getvalue()

    def make_repo(self, readme="# My project\n\nSome words.\n"):
        repo = Path(self.tmp.name) / "work" / "repo"
        repo.mkdir(parents=True)
        (repo / ".git").mkdir()
        (repo / "README.md").write_text(readme)
        # its sessions: the fixture's, under this repo's name
        src = self.root / "projects" / tf.encode_project(self.repo)
        src.rename(self.root / "projects" / tf.encode_project(repo))
        return repo

    def test_update_writes_ledger_badge_and_readme_without_paths_or_words(self):
        repo = self.make_repo()
        self.cli(str(repo), "--update")
        ledger = json.loads((repo / ".footprint-ai" / "ledger.json").read_text())
        self.assertEqual(sorted(ledger["sessions"]), ["agent-a", "s1"])
        self.assertEqual(ledger["sessions"]["s1"]["models"]["claude-x"]["output"], 55)
        self.assertEqual(ledger["sessions"]["s1"]["first"], "2026-01-05")
        text = (repo / ".footprint-ai" / "ledger.json").read_text()
        self.assertNotIn(self.tmp.name, text)  # no path
        self.assertNotIn("secret", text)  # no words of the conversation
        self.assertNotIn("T10:00", text)  # no time of day
        self.assertIn("<svg", (repo / ".footprint-ai" / "badge.svg").read_text())
        readme = (repo / "README.md").read_text()
        self.assertTrue(readme.startswith("# My project\n\n" + tf.MARK_START + "\n[![AI footprint](.footprint-ai/badge.svg)](.footprint-ai/SUMMARY.md)\n" + tf.MARK_END))
        summary = (repo / ".footprint-ai" / "SUMMARY.md").read_text()
        self.assertIn("about **1.3 k tokens**", summary)
        self.assertIn("| ⚡ Energy |", summary)
        self.assertIn("## What that compares to", summary)
        self.assertIn("Paris–London", summary)
        self.assertIn("| ⚡ Energy | 🫖 kettles of 1 L boiled |", summary)
        self.assertIn(tf.MARK_END + "\n\nSome words.", readme)
        # again: nothing changes (the date kept while the numbers are the same)
        before = {p: p.read_text() for p in (repo / "README.md", repo / ".footprint-ai" / "ledger.json")}
        self.cli(str(repo), "--update")
        self.assertEqual(before, {p: p.read_text() for p in before})

    def test_sessions_deleted_here_stay_in_the_ledger_and_grown_ones_grow(self):
        repo = self.make_repo()
        self.cli(str(repo), "--update")
        proj = self.root / "projects" / tf.encode_project(repo)
        (proj / "s1" / "subagents" / "agent-a.jsonl").unlink()
        with open(proj / "s1.jsonl", "a") as fh:
            fh.write(reply("m9", output_tokens=1000) + "\n")
        out = self.cli(str(repo), "--update")
        ledger = json.loads((repo / ".footprint-ai" / "ledger.json").read_text())
        self.assertIn("agent-a", ledger["sessions"])
        self.assertEqual(ledger["sessions"]["s1"]["models"]["claude-x"]["output"], 1055)
        self.assertIn("0 new, 1 grown", out)

    def test_from_ledger_alone_as_in_ci_with_usage_added_by_hand(self):
        repo = self.make_repo()
        self.cli(str(repo), "--update")
        lp = repo / ".footprint-ai" / "ledger.json"
        ledger = json.loads(lp.read_text())
        ledger["manual"].append({"label": "chats on claude.ai", "date": "2026-03-01", "model": "claude-y", "output": 1000})
        lp.write_text(json.dumps(ledger))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):  # no sessions at all (another machine)
            tf.main([str(repo), "--from-ledger", "--update", "--claude-dir", str(self.root / "nowhere"), "--grid", "300", "--json"])
        data = json.loads(out.getvalue())
        self.assertEqual(data["source"], "ledger")
        self.assertEqual(data["tokens"]["output"], 62 + 1000)
        self.assertIn("2.3 k tokens", (repo / ".footprint-ai" / "badge.svg").read_text())  # 1,272 counted + 1,000 by hand
        self.assertIn("Plus 1 entry added by hand", (repo / ".footprint-ai" / "SUMMARY.md").read_text())

    def test_check_for_ci_looks_at_the_numbers_not_the_wording(self):
        repo = self.make_repo()
        self.cli(str(repo), "--update")
        folder = repo / ".footprint-ai"
        args = [str(repo), "--from-ledger", "--update", "--check", "--claude-dir", str(self.root / "nowhere")]

        def check(*more):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                return tf.main(args + list(more)), out.getvalue() + err.getvalue()

        def changed(path, change):
            """The check's answer with `path` changed, and `path` left as the check found it."""
            before = path.read_text()
            path.write_text(change(before))
            self.assertNotEqual(path.read_text(), before)
            now = path.read_text()
            answer = check()
            self.assertEqual(path.read_text(), now)  # nothing written
            path.write_text(before)
            return answer

        def in_ledger(change):
            def f(text):
                d = json.loads(text)
                change(d)
                return json.dumps(d)
            return f

        self.assertEqual(check()[0], 0)
        ledger, summary, badge, readme = folder / "ledger.json", folder / "SUMMARY.md", folder / "badge.svg", repo / "README.md"
        self.assertEqual(changed(summary, lambda t: t.replace("Energy", "Power"))[0], 0)
        self.assertEqual(changed(readme, lambda t: t + "\nmore\n")[0], 0)
        code, said = changed(ledger, in_ledger(lambda d: d["estimate"].update(coefficients_sha256_12="older")))
        self.assertEqual(code, 0)
        self.assertIn("other coefficients", said)
        for path, change in ((summary, lambda t: t.replace("tokens:1272", "tokens:1")), (badge, lambda t: t.replace("tokens:1272", "tokens:1")),
                             (ledger, in_ledger(lambda d: d["manual"].append({"output": 5}))),
                             (ledger, in_ledger(lambda d: d["estimate"]["central"].update(kwh=99))),
                             (ledger, in_ledger(lambda d: d.pop("estimate"))),
                             (readme, lambda t: t.replace(tf.MARK_START, "").replace(tf.MARK_END, "")),
                             (readme, lambda t: t.replace(tf.MARK_END, ""))):
            code, said = changed(path, change)
            self.assertEqual(code, 1, path)
            self.assertIn("out of date", said)
        # an older check doesn't blame the files
        self.assertEqual(json.loads(ledger.read_text())["version"], tf.__version__)
        code, said = changed(ledger, in_ledger(lambda d: (d.update(version="99.0.0"), d["manual"].append({"output": 5}))))
        self.assertEqual(code, 1)
        self.assertIn("older than the 99.0.0 that wrote these files", said)
        self.assertNotIn("out of date", said)
        self.assertEqual(changed(ledger, in_ledger(lambda d: d.update(version="99.0.0")))[0], 0)
        summary.unlink()
        self.assertEqual(check()[0], 1)

    def test_the_version_changes_only_with_the_files(self):
        repo = self.make_repo()
        self.cli(str(repo), "--update")
        lp = repo / ".footprint-ai" / "ledger.json"
        lp.write_text(lp.read_text().replace(f'"version": "{tf.__version__}"', '"version": "0.0.1"'))
        before = lp.read_text()
        self.cli(str(repo), "--update")
        self.assertEqual(lp.read_text(), before)
        (lp.parent / "badge.svg").write_text("older drawing")
        self.cli(str(repo), "--update")
        self.assertEqual(json.loads(lp.read_text())["version"], tf.__version__)

    def test_check_knows_the_readme_was_left_alone_and_counts_new_replies_here(self):
        repo = self.make_repo()
        self.cli(str(repo), "--update", "--no-readme")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(tf.main([str(repo), "--from-ledger", "--update", "--check"]), 0)
            here = [str(repo), "--update", "--check", "--claude-dir", str(self.root)]
            self.assertEqual(tf.main(here), 0)
            proj = self.root / "projects" / tf.encode_project(repo.resolve())
            (proj / "late.jsonl").write_text(reply("m9", t="2027-01-01T00:00:00Z", output_tokens=9) + "\n")
            self.assertEqual(tf.main(here), 1)

    def test_readme_block_replaced_in_place_and_broken_one_refused(self):
        text = "# T\n\nintro\n\n" + tf.MARK_START + "\nold\n" + tf.MARK_END + "\n\nrest\n"
        self.assertEqual(tf.put_readme_block(text, tf.MARK_START + "\nnew\n" + tf.MARK_END),
                         "# T\n\nintro\n\n" + tf.MARK_START + "\nnew\n" + tf.MARK_END + "\n\nrest\n")
        self.assertTrue(tf.put_readme_block("no heading\n", "B").startswith("B\n"))
        with self.assertRaises(ValueError):
            tf.put_readme_block("x " + tf.MARK_END + " y " + tf.MARK_START, "B")

    def test_readme_that_talks_about_the_markers(self):
        s, e = tf.MARK_START, tf.MARK_END
        text = f"# T\n\nBetween `{s}` and `{e}`:\n\n```html\n{s}\nx\n{e}\n```\n"
        once = tf.put_readme_block(text, f"{s}\nB\n{e}")
        self.assertEqual(once, text.replace("# T\n", f"# T\n\n{s}\nB\n{e}\n", 1))
        self.assertEqual(tf.put_readme_block(once, f"{s}\nC\n{e}"), once.replace("\nB\n", "\nC\n"))

    def test_hook_installed_once(self):
        repo = self.make_repo()
        with contextlib.redirect_stdout(io.StringIO()):
            tf.main([str(repo), "--install-hook"])
        hook = repo / ".git" / "hooks" / "pre-commit"
        self.assertIn("--update --stage --quiet", hook.read_text())
        self.assertTrue(hook.stat().st_mode & 0o100)
        with self.assertRaises(SystemExit):
            tf.main([str(repo), "--install-hook"])


class Summary(Ledger):
    """The summary ledger (the default): totals and a checkpoint per machine, no sessions."""
    detail = []

    # the per-session checks (inherited) don't apply; the others run on a summary ledger too
    test_update_writes_ledger_badge_and_readme_without_paths_or_words = None
    test_sessions_deleted_here_stay_in_the_ledger_and_grown_ones_grow = None

    def ledger(self, repo):
        return json.loads((repo / ".footprint-ai" / "ledger.json").read_text())

    def test_totals_per_machine_no_sessions_no_days(self):
        repo = self.make_repo()
        out = self.cli(str(repo), "--update", "--machine", "laptop")
        led = self.ledger(repo)
        self.assertEqual(led["detail"], "summary")
        self.assertNotIn("sessions", led)
        m = led["machines"]["laptop"]
        self.assertEqual(m["replies"], 3)
        self.assertEqual(m["models"]["claude-x"]["output"], 55)
        self.assertEqual(m["through"], "2026-02-01T00:00:00Z")
        self.assertEqual(len(m["digest"]), 16)
        text = (repo / ".footprint-ai" / "ledger.json").read_text()
        for private in ("s1", "agent-a", "m1", self.tmp.name):
            self.assertNotIn('"' + private, text)
        self.assertIn("3 replies added", out)

    def test_only_what_comes_after_the_checkpoint_is_added(self):
        repo = self.make_repo()
        self.cli(str(repo), "--update", "--machine", "laptop")
        first = self.ledger(repo)["machines"]["laptop"]
        out = self.cli(str(repo), "--update", "--machine", "laptop")
        self.assertIn("0 replies added", out)
        self.assertEqual(self.ledger(repo)["machines"]["laptop"], first)
        proj = self.root / "projects" / tf.encode_project(repo)
        (proj / "s1" / "subagents" / "agent-a.jsonl").unlink()  # deleted here: still counted
        with open(proj / "s1.jsonl", "a") as fh:
            fh.write(reply("m9", t="2026-03-01T00:00:00Z", output_tokens=1000) + "\n")
        self.cli(str(repo), "--update", "--machine", "laptop")
        m = self.ledger(repo)["machines"]["laptop"]
        self.assertEqual(m["replies"], 4)
        self.assertEqual(m["models"]["claude-x"]["output"], 1055)
        self.assertEqual(m["models"]["claude-small"]["output"], 7)
        self.assertEqual(m["through"], "2026-03-01T00:00:00Z")
        self.assertNotEqual(m["digest"], first["digest"])

    def test_machines_add_up_and_a_moved_repository_keeps_its_history(self):
        repo = self.make_repo()
        self.cli(str(repo), "--update", "--machine", "laptop")
        # the repository moved: its old sessions are under the old path, a new one under the new
        new = Path(self.tmp.name) / "work" / "moved"
        new.mkdir()
        (new / ".git").mkdir()
        (new / "README.md").write_text("# Moved\n")
        (repo / ".footprint-ai").rename(new / ".footprint-ai")
        nproj = self.root / "projects" / tf.encode_project(new)
        nproj.mkdir()
        (nproj / "s5.jsonl").write_text(reply("m5", t="2026-04-01T00:00:00Z", output_tokens=100) + "\n")
        self.cli(str(new), "--update", "--machine", "laptop", "--also", str(repo))
        self.cli(str(new), "--update", "--machine", "desktop", "--also", str(repo))
        led = self.ledger(new)
        self.assertEqual(led["machines"]["laptop"]["models"]["claude-x"]["output"], 155)
        self.assertEqual(led["machines"]["desktop"]["replies"], 4)  # another machine: everything it sees
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            tf.main([str(new), "--from-ledger", "--grid", "300", "--json"])
        self.assertEqual(json.loads(out.getvalue())["tokens"]["output"], 162 + 162)

    def test_a_ledger_keeps_its_form(self):
        repo = self.make_repo()
        self.cli(str(repo), "--update")
        with self.assertRaises(SystemExit):
            tf.main([str(repo), "--update", "--detail", "sessions", "--claude-dir", str(self.root), "--grid", "300"])

    def test_branches_that_both_updated_merge_without_conflict(self):
        """git's merge driver: the later checkpoint per machine, the larger badge and summary."""
        tmp = Path(self.tmp.name)
        led = lambda through, out, manual=(): {"schema": 1, "detail": "summary", "manual": list(manual), "estimate": {"tokens_total": out},
                                              "machines": {"laptop": {"through": through, "digest": through, "replies": 1, "models": {"m": {"output": out}}}}}
        base, ours, theirs = tmp / "b.json", tmp / "o.json", tmp / "t.json"
        base.write_text(json.dumps(led("2026-01-01", 10)))
        ours.write_text(json.dumps(led("2026-01-05", 50, [{"label": "a"}])))
        theirs.write_text(json.dumps({**led("2026-01-09", 90, [{"label": "b"}]),
                                      "machines": {**led("2026-01-09", 90)["machines"], "desktop": {"through": "2026-01-02", "models": {}}}}))
        self.assertEqual(tf.main(["--merge-driver", str(base), str(ours), str(theirs), ".footprint-ai/ledger.json"]), 0)
        merged = json.loads(ours.read_text())
        self.assertEqual(merged["machines"]["laptop"]["through"], "2026-01-09")
        self.assertIn("desktop", merged["machines"])
        self.assertEqual([m["label"] for m in merged["manual"]], ["a", "b"])
        self.assertEqual(merged["estimate"]["tokens_total"], 90)
        bo, bt = tmp / "o.svg", tmp / "t.svg"
        bo.write_text(tf.badge_svg("AI footprint", "small", 100))
        bt.write_text(tf.badge_svg("AI footprint", "large", 200))
        self.assertEqual(tf.main(["--merge-driver", str(base), str(bo), str(bt), ".footprint-ai/badge.svg"]), 0)
        self.assertIn("large", bo.read_text())

    def test_hook_installs_the_merge_driver(self):
        repo = self.make_repo()
        import subprocess
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        with contextlib.redirect_stdout(io.StringIO()):
            tf.main([str(repo), "--install-hook"])
        self.assertIn(".footprint-ai/ledger.json merge=footprint-ai", (repo / ".gitattributes").read_text())
        driver = subprocess.run(["git", "-C", str(repo), "config", "merge.footprint-ai.driver"], capture_output=True, text=True).stdout
        self.assertIn("--merge-driver %O %A %B %P", driver)

    def test_hook_carries_also_and_branch(self):
        repo = self.make_repo()
        with contextlib.redirect_stdout(io.StringIO()):
            tf.main([str(repo), "--install-hook", "--also", "/old/place", "--hook-branch", "main"])
        hook = (repo / ".git" / "hooks" / "pre-commit").read_text()
        self.assertIn("--also /old/place", hook)
        self.assertIn('= main ] || exit 0', hook)


if __name__ == "__main__":
    unittest.main()
