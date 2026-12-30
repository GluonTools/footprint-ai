"""Tests: the list of repositories, the total, updating them, and living with the commit hook. No network."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import footprint_ai as tf  # noqa: E402
import footprint_repos as fr  # noqa: E402
import footprint_updates as fu  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.claude = self.root / "claude"
        (self.claude / "projects").mkdir(parents=True)
        env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.root / "conf"), "XDG_CACHE_HOME": str(self.root / "cache"),
                                           "CLAUDE_CONFIG_DIR": str(self.claude), "GIT_CONFIG_GLOBAL": os.devnull, "FOOTPRINT_NO_UPDATE_CHECK": "1"})
        env.start()
        self.addCleanup(env.stop)

    def git(self, repo, *args):
        return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
                              check=True, capture_output=True, text=True).stdout

    def repo(self, name):
        r = self.root / "code" / name
        r.mkdir(parents=True)
        self.git(r, "init", "-q", "-b", "main")
        (r / "README.md").write_text(f"# {name}\n")
        return r

    def say(self, folder, mid, tokens, t="2026-01-05T10:00:00Z", session="s"):
        d = self.claude / "projects" / tf.encode_project(folder)
        d.mkdir(exist_ok=True)
        with open(d / f"{session}.jsonl", "a") as f:
            f.write(json.dumps({"type": "user", "cwd": str(folder), "message": {"content": "secret words"}}) + "\n")
            f.write(json.dumps({"cwd": str(folder), "timestamp": t, "message": {
                "id": mid, "model": "claude-x", "usage": {"output_tokens": tokens}}}) + "\n")

    def m(self):
        return fr.Method(grid=300.0)

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = tf.main([*map(str, args)])
        return code, out.getvalue(), err.getvalue()

    def ledger_tokens(self, repo):
        return json.loads((repo / ".footprint-ai" / "ledger.json").read_text())["estimate"]["tokens_total"]


class Repos(Base):
    def test_only_tracked_repositories_are_written_and_nothing_is_committed(self):
        a, b = self.repo("a"), self.repo("my-app.x")
        self.say(a, "m1", 100)
        self.say(b, "m2", 10)
        self.say(self.root, "m3", 1)  # sessions outside any repository
        fr.track(a)
        o = fr.overview(self.m())
        self.assertEqual([(r["name"], r["pending"], r["counted"]) for r in o["tracked"]], [("a", 1, None)])
        self.assertEqual([(r["path"], r["repository"]) for r in o["other"]], [(str(b), True), (str(self.root), False)])
        self.assertEqual((o["tracked_total"]["tokens_total"], o["other_total"]["tokens_total"], o["total"]["tokens_total"]), (100, 11, 111))
        self.assertAlmostEqual(o["total"]["central"]["kwh"], sum(r["res"]["central"]["kwh"] for r in o["tracked"] + o["other"]))
        self.assertFalse((a / ".footprint-ai").exists())  # looking writes nothing

        self.assertEqual([r["state"] for r in fr.update_all(self.m())], ["updated"])
        self.assertEqual(self.ledger_tokens(a), 100)
        self.assertIn(tf.MARK_START, (a / "README.md").read_text())
        self.assertEqual(self.git(b, "status", "--porcelain"), "?? README.md\n")
        self.assertEqual(self.git(a, "diff", "--cached", "--name-only"), "")
        o = fr.overview(self.m())
        self.assertEqual((o["tracked"][0]["pending"], o["tracked"][0]["uncommitted"], o["total"]["tokens_total"]), (0, True, 111))
        self.assertEqual([r["state"] for r in fr.update_all(self.m())], ["current"])

    def test_the_hook_and_the_app_count_each_reply_once(self):
        a = self.repo("a")
        self.say(a, "m1", 100)
        self.run_main(a, "--install-hook")
        with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": str(self.root / "cache")}):
            grid = self.root / "cache" / "footprint-ai" / "carbon-intensity-electricity.csv"
            grid.parent.mkdir(parents=True)
            grid.write_text("entity,code,year,co2_intensity\nUnited States,USA,2025,384\n")
            m = lambda: fr.Method(offline=True)
            fr.track(a)
            fr.update_all(m())
            self.git(a, "add", "README.md")
            self.git(a, "commit", "-q", "-m", "one")  # the hook, after the app
            self.assertEqual(self.ledger_tokens(a), 100)
            self.assertEqual(self.git(a, "status", "--porcelain", ".footprint-ai"), "")
            self.say(a, "m2", 5, "2026-01-06T10:00:00Z")
            self.git(a, "commit", "-q", "--allow-empty", "-m", "two")  # the hook first
            self.assertEqual(self.ledger_tokens(a), 105)
            self.assertEqual([r["state"] for r in fr.update_all(m())], ["current"])  # same method, same grid: no rewriting
            self.say(a, "m3", 7, "2026-01-07T10:00:00Z")
            fr.update_all(m())
            self.assertEqual(self.ledger_tokens(a), 112)
            self.assertTrue(fr.overview(m())["tracked"][0]["hook"])

    def test_the_hook_leaves_edits_of_the_readme_out_of_the_commit(self):
        grid = self.root / "cache" / "footprint-ai" / "carbon-intensity-electricity.csv"
        grid.parent.mkdir(parents=True)
        grid.write_text("entity,code,year,co2_intensity\nUnited States,USA,2025,384\n")
        a, b = self.repo("a"), self.repo("b")
        for r in (a, b):
            self.git(r, "add", "README.md")
            self.git(r, "commit", "-q", "-m", "start")
            self.say(r, "m" + r.name, 100)
            self.run_main(r, "--install-hook")
        files = lambda r: self.git(r, "show", "--name-only", "--format=").split()

        self.git(a, "commit", "-q", "--allow-empty", "-m", "first")  # nothing of the user's in it: the block goes in
        self.assertIn("README.md", files(a))
        readme = a / "README.md"
        readme.write_text(readme.read_text() + "half an idea\n")
        self.say(a, "m2", 5, "2026-01-06T10:00:00Z")
        self.git(a, "commit", "-q", "--allow-empty", "-m", "second")
        self.assertEqual(files(a), [".footprint-ai/SUMMARY.md", ".footprint-ai/badge.svg", ".footprint-ai/ledger.json"])
        self.assertEqual(self.git(a, "status", "--porcelain", "README.md"), " M README.md\n")

        readme = b / "README.md"  # edits from before the block's first time
        readme.write_text(readme.read_text() + "half an idea\n")
        self.git(b, "commit", "-q", "--allow-empty", "-m", "first")
        self.assertNotIn("README.md", files(b))
        self.assertIn(tf.MARK_START, readme.read_text())
        self.assertIn("half an idea", readme.read_text())

    def test_a_repositorys_options_are_the_same_for_every_way_of_running(self):
        a, old = self.repo("a"), self.root / "old" / "place"
        self.say(old, "m0", 1000, "2025-12-01T10:00:00Z")
        self.say(a, "m1", 100)
        self.run_main("--track", a, "--also", old, "--machine", "laptop", "--no-readme")
        self.assertEqual(tf.repo_options(a), {"also": [str(old)], "machine": "laptop", "readme": "false"})
        self.assertEqual(fr.overview(self.m())["other"], [])  # the old place's sessions are this repository's
        fr.update_all(self.m())
        self.assertEqual(self.ledger_tokens(a), 1100)
        self.assertNotIn(tf.MARK_START, (a / "README.md").read_text())
        self.say(a, "m2", 10, "2026-01-08T10:00:00Z")
        self.run_main(a, "--update", "--grid", 300)  # by hand, saying nothing
        self.assertEqual(self.ledger_tokens(a), 1110)
        self.assertEqual(list(json.loads((a / ".footprint-ai" / "ledger.json").read_text())["machines"]), ["laptop"])
        self.assertNotIn(tf.MARK_START, (a / "README.md").read_text())

    def test_options_said_by_a_hook_from_before(self):
        a = self.repo("a")
        hook = a / ".git" / "hooks" / "pre-commit"
        hook.write_text(tf.HOOK.format(cmd="python3 /x/footprint_ai.py", extra=" --also '/old place' --machine m", branch=""))
        self.assertEqual(tf.repo_options(a), {"also": ["/old place"], "machine": "m"})
        hook.write_text("#!/bin/sh\nblack --also nothing --update\n")
        self.assertEqual(tf.repo_options(a), {})

    def test_one_bad_repository_does_not_stop_the_others(self):
        bad, gone, merge, good = (self.repo(n) for n in ("bad", "gone", "merge", "good"))
        for i, r in enumerate((bad, gone, merge, good)):
            self.say(r, f"m{i}", 10)
            fr.track(r)
        (bad / ".footprint-ai").mkdir()
        (bad / ".footprint-ai" / "ledger.json").write_text("<<<<<<< not json")
        gone.rename(self.root / "elsewhere")
        (merge / ".git" / "MERGE_HEAD").write_text("0" * 40)
        code, _, err = self.run_main("--update-all", "--grid", 300)
        self.assertEqual(code, 1)
        self.assertEqual([r["state"] for r in fr.update_all(self.m())], ["failed", "failed", "failed", "current"])
        self.assertIn("merge or rebase", err)
        self.assertFalse((merge / ".footprint-ai").exists())
        self.assertEqual((bad / ".footprint-ai" / "ledger.json").read_text(), "<<<<<<< not json")
        errors = {r["name"]: bool(r["error"]) for r in fr.overview(self.m())["tracked"]}
        self.assertEqual(errors, {"bad": True, "gone": True, "merge": False, "good": False})

    def test_folders_looked_in_and_ledgers_of_others(self):
        a, b = self.repo("a"), self.repo("deep/b")
        (a / "vendor" / "inner" / ".git").mkdir(parents=True)
        (b / ".footprint-ai").mkdir()
        (b / ".footprint-ai" / "ledger.json").write_text('{"estimate": {"tokens_total": 5000}}')
        fr.look_in(self.root / "code")
        o = fr.overview(self.m())
        self.assertEqual([(r["name"], r["ledger_tokens"]) for r in o["unused"]], [("b", 5000), ("a", None)])
        self.assertEqual(o["total"]["tokens_total"], 0)  # shown, not added

    def test_track_untrack_and_wrong_combinations(self):
        a = self.repo("a")
        (a / "src").mkdir()
        self.run_main("--track", a / "src")  # from inside it
        self.run_main("--track", a)
        self.assertEqual(fr.load_list()["tracked"], [str(a)])
        _, out, _ = self.run_main("--overview", "--grid", 300)
        self.assertIn("Tracked repositories", out)
        self.run_main("--untrack", a)
        self.assertEqual(fr.load_list()["tracked"], [])
        for wrong in (["--untrack", a], ["--track", self.root], ["--update-all", a], ["--update-all", "--also", "/x"], ["--overview", "--all"]):
            with self.assertRaises(SystemExit):
                self.run_main(*wrong)

    def test_files_replaced_whole_keep_their_mode_and_links(self):
        real, link = self.root / "real.md", self.root / "link.md"
        real.write_text("x")
        real.chmod(0o640)
        link.symlink_to(real)
        tf.write_whole(link, "y")
        self.assertTrue(link.is_symlink())
        self.assertEqual((real.read_text(), real.stat().st_mode & 0o777), ("y", 0o640))
        self.assertEqual([p.name for p in self.root.iterdir() if p.name.startswith(".")], [])

    def test_the_conversation_never_comes_out(self):
        a = self.repo("a")
        self.say(a, "m1", 100)
        _, out, _ = self.run_main("--overview", "--json", "--grid", 300)
        self.assertEqual(json.loads(out)["total"]["tokens_total"], 100)
        self.assertNotIn("secret", out)


class Hooks(Base):
    def test_a_hook_of_another_copy_can_run_this_one(self):
        a = self.repo("a")
        hook = a / ".git" / "hooks" / "pre-commit"
        here = str(Path(tf.__file__).resolve())
        for old in ("/usr/bin/python3 /old/footprint_ai.py", "/usr/bin/python3 '/old place/footprint_ai.py'"):
            before = "#!/bin/sh\nblack .\n" + tf.HOOK.format(cmd=old, extra=" --also '/x y'", branch="").split("\n", 1)[1]
            hook.write_text(before)
            hook.chmod(0o755)
            self.assertEqual(tf.hook_copy(a), old.split(" ", 1)[1].strip("'"))
            tf.point_hook_here(a)
            self.assertEqual(tf.hook_copy(a), here)
            self.assertEqual(hook.read_text(), before.replace(old, tf.shlex_join([sys.executable, here])))
            self.assertTrue(hook.stat().st_mode & 0o100)
        self.assertIn(here, self.git(a, "config", "merge.footprint-ai.driver"))
        hook.write_text("#!/bin/sh\nfootprint-ai --update --stage .\n")
        self.assertIsNone(tf.hook_copy(a))
        with self.assertRaises(SystemExit):
            tf.point_hook_here(a)

    def test_the_list_says_when_a_hook_runs_another_copy(self):
        a = self.repo("a")
        fr.track(a)
        other = self.root / "other" / "footprint_ai.py"
        other.parent.mkdir()
        hook = a / ".git" / "hooks" / "pre-commit"
        state = lambda: fr.overview(self.m())["tracked"][0]["hook_state"]
        self.assertIsNone(state())  # no hook
        hook.write_text(tf.HOOK.format(cmd=f"python3 {other}", extra="", branch=""))
        self.assertEqual(state(), "missing")
        for text, said in (('__version__ = "0.0.9"', "old"), ("no version", "old"), (f'__version__ = "{tf.__version__}"', "other"),
                           ('__version__ = "99.10.0"', "other")):
            other.write_text(text + "\n")
            self.assertEqual(state(), said)
        self.assertIn("other hook", self.run_main("--overview", "--grid", 300)[1])
        tf.point_hook_here(a)
        self.assertIsNone(state())

    def test_installed_by_this_copy(self):
        a = self.repo("a")
        self.run_main(a, "--install-hook")
        self.assertEqual(tf.hook_copy(a), str(Path(tf.__file__).resolve()))


class Check(Base):
    """The version a repository's workflow pins, kept the same as the hook's."""
    mine, old = "a" * 40, "b" * 40

    def setUp(self):
        super().setUp()
        here = self.root / "installed"  # as the package: its commit in a file, no git
        here.mkdir()
        (here / "commit").write_text(self.mine + "\n")
        for name in ("coefficients.json", "equivalents.json"):
            (here / name).write_bytes((tf.HERE / name).read_bytes())
        for p in (mock.patch.object(tf, "HERE", here), mock.patch.object(tf, "__version__", "0.5.0")):
            p.start()
            self.addCleanup(p.stop)
        self.a = self.repo("a")
        self.file = self.a / ".github" / "workflows" / "footprint.yml"
        self.file.parent.mkdir(parents=True)

    def state(self, use):
        self.file.write_text(f"    steps:\n      - uses: actions/checkout@v4\n      - uses: {use}\n")
        return fr.github_check(self.a)["check_state"]

    def test_what_is_said(self):
        name = "GluonTools/footprint-ai"
        self.assertEqual(fr.github_check(self.a), {"check": None, "check_state": None})
        for use, said in ((f"{name}@v1", None), (f"{name}@main", None), (f"{name}@{self.mine}", None), (f"{name}@{self.mine[:8]}", None),
                          (f"{name}@{self.old}", "other"), (f"{name}@{self.old} # v0.4.0", "old"), (f"{name}@{self.old} # v0.6.0", None),
                          (f"{name}@v0.4.0", "old"), (f"{name}@v0.5.0", None), (f"{name}@v0.6.0", None), (f"'{name}@{self.old}'", "other"),
                          (f"someone/else@{self.old}", None)):
            self.assertEqual(self.state(use), said, use)
        (tf.HERE / "commit").unlink()  # it can't be told what this copy is
        self.assertIsNone(self.state(f"{name}@{self.old}"))

    def test_only_the_pin_changes(self):
        text = ("# uses: GluonTools/footprint-ai@{0}\r\nsteps:\r\n  - uses: actions/checkout@{0}  # v0.1.0\r\n"
                "  - uses: GluonTools/footprint-ai@{1}{2}\r\n    with: {{path: x}}\r\n")
        for note, after in (("", "  # v0.5.0"), ("  # v0.4.0", "  # v0.5.0"), (" # looked at", " # looked at")):
            self.file.write_bytes(text.format(self.old, self.old, note).encode())
            self.assertIn("commit .github/workflows/footprint.yml", fr.point_here(self.a))
            self.assertEqual(self.file.read_bytes().decode(), text.format(self.old, self.mine, after))
        self.assertIn("nothing to change", fr.point_here(self.a))

    def test_hook_and_check_together(self):
        fr.track(self.a)
        hook = self.a / ".git" / "hooks" / "pre-commit"
        hook.write_text(tf.HOOK.format(cmd="python3 /gone/footprint_ai.py", extra="", branch=""))
        self.state(f"GluonTools/footprint-ai@{self.old}")
        self.assertIn("other check", self.run_main("--overview", "--grid", 300)[1])
        fr.point_here(self.a)
        row = fr.overview(self.m())["tracked"][0]
        self.assertEqual((row["hook_state"], row["check_state"], row["check"]), (None, None, self.mine[:7]))

    def test_in_a_clone_git_knows_which_is_newer(self):
        tool = self.root / "tool"
        tool.mkdir()
        self.git(tool, "init", "-q", "-b", "main")

        def commit(name, text):
            (tool / name).write_text(text)
            self.git(tool, "add", ".")
            self.git(tool, "commit", "-q", "-m", text)
            return self.git(tool, "rev-parse", "HEAD").strip()

        first, second, third = commit("footprint_ai.py", "1"), commit("footprint_ai.py", "2"), commit("README.md", "3")
        name = "GluonTools/footprint-ai"
        with mock.patch.object(tf, "HERE", tool):
            self.assertIsNone(fr.own_commit())  # not pushed
            self.git(tool, "remote", "add", "origin", f"https://github.com/{name}.git")
            self.git(tool, "update-ref", "refs/remotes/origin/main", third)
            self.assertEqual(fr.own_commit(), third)
            self.assertEqual(self.state(f"{name}@{first}"), "old")
            self.assertIsNone(self.state(f"{name}@{second}"))  # the same check
            self.git(tool, "checkout", "-q", first)
            self.assertIsNone(self.state(f"{name}@{third}"))  # newer than this copy


class Updates(Base):
    def test_versions(self):
        self.assertIsNone(fu.parts("v1"))  # the check's tag
        self.assertEqual(fu.parts("v0.10.2"), (0, 10, 2))
        data = {**fu.load(), "latest": "0.10.0"}
        self.assertEqual(fu.newer(data, "0.9.9"), "0.10.0")
        self.assertIsNone(fu.newer(data, "0.10.0"))
        self.assertIsNone(fu.newer({**data, "dismissed": "0.10.0"}, "0.9.9"))
        self.assertIsNone(fu.newer({**data, "allowed": False}, "0.9.9"))

    def test_asked_once_a_day_and_kept(self):
        with mock.patch.dict(os.environ):
            del os.environ[fu.OFF]
            self.assertTrue(fu.is_due(fu.load(), 1e9))
            with mock.patch.object(fu, "fetch", return_value=b'{"tag_name": "v9.0.0"}'):
                data = fu.check()
            self.assertEqual(data, fu.load())
            self.assertEqual(data["latest"], "9.0.0")
            self.assertFalse(fu.is_due(data, data["checked_at"] + 60))
            self.assertTrue(fu.is_due(data, data["checked_at"] + fu.EVERY))
            self.assertTrue(fu.is_due(data, data["checked_at"] - 60))
            self.assertFalse(fu.is_due({**data, "allowed": False, "checked_at": None}, 1e9))
        self.assertFalse(fu.is_due({**data, "checked_at": None}, 1e9))  # the environment variable
        fu.state_path().write_text("broken")
        self.assertTrue(fu.load()["allowed"])

    def test_no_release_yet_and_wrong_answers(self):
        gone = fu.urllib.error.HTTPError(fu.LATEST, 404, "Not Found", None, None)
        with mock.patch.object(fu, "fetch", side_effect=gone):
            self.assertIsNone(fu.check()["latest"])
        with mock.patch.object(fu, "fetch", return_value=b'{"tag_name": "v1"}'), self.assertRaises(ValueError):
            fu.check()

    def test_the_version_is_written_twice_the_same(self):
        text = (Path(tf.__file__).parent / "pyproject.toml").read_text()
        self.assertIn(f'version = "{tf.__version__}"', text)


@unittest.skipUnless(os.environ.get("FOOTPRINT_GUI_TESTS") == "1", "opens windows: FOOTPRINT_GUI_TESTS=1 (see the README)")
class TheWindow(Base):
    def test_open_track_update_stop(self):
        import footprint_window as fw
        from gi.repository import GLib, Gtk

        def find_button(widget, label):
            if isinstance(widget, Gtk.Button) and widget.get_label() == label:
                return widget
            child = widget.get_first_child()
            while child:
                found = find_button(child, label)
                if found:
                    return found
                child = child.get_next_sibling()
            return None

        a, b = self.repo("a & <b>"), self.repo("b")
        self.say(a, "m1", 100)
        self.say(b, "m2", 10)
        fr.track(a)
        fu.change(latest="99.0.0")
        app = fw.App(self.m)
        problems = []

        def steps():
            w = app.window
            yield
            self.assertEqual(self.ledger_tokens(a), 100)  # updated when opened
            self.assertTrue(w.version_bar.get_visible())
            w.lookup_action("check-updates").change_state(GLib.Variant.new_boolean(False))
            self.assertFalse(w.version_bar.get_visible() or fu.load()["allowed"])
            self.assertFalse((b / ".footprint-ai").exists())
            w.change(lambda: str(fr.track(b)))
            yield
            self.assertEqual(len(w.data["tracked"]), 2)
            w.open_details(w.data["tracked"][1])
            w.update(str(b))
            yield
            self.assertEqual(self.ledger_tokens(b), 10)
            w.change(lambda: w.install_hook(str(b)))
            yield
            self.assertTrue(tf.hook_text(b))
            w.change(lambda: w.install_hook(str(b)))  # a second time: refused, and said
            yield
            self.assertIn("exists already", w.banner.get_title())
            flow = b / ".github" / "workflows" / "footprint.yml"
            flow.parent.mkdir(parents=True)
            flow.write_text("steps:\n  - uses: GluonTools/footprint-ai@v0.0.1\n")
            with mock.patch.object(fr, "own_commit", return_value="a" * 40):
                w.refresh()
                yield
                button = find_button(w.details, "Update check")
                self.assertIsNotNone(button)
                button.emit("clicked")
                yield
                self.assertIn("@" + "a" * 40, flow.read_text())
                self.assertIsNone(find_button(w.details, "Update check"))
            w.stop_tracking(str(b))
            yield
            self.assertEqual((len(w.data["tracked"]), w.shown), (1, None))

        run = steps()

        def tick():
            if app.window is None or app.window.busy:
                return True
            try:
                next(run)
                return True
            except StopIteration:
                pass
            except BaseException as e:
                problems.append(e)
            app.quit()
            return False

        GLib.timeout_add(50, tick)
        GLib.timeout_add_seconds(30, lambda: (problems.append(AssertionError("timed out")), app.quit()) and False)
        app.run([])
        if problems:
            raise problems[0]


if __name__ == "__main__":
    unittest.main()
