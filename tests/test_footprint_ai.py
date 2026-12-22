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
        self.assertAlmostEqual(res["central"]["water_l"], res["central"]["kwh"] * 3)
        self.assertLess(res["low"]["kwh"], res["central"]["kwh"])
        self.assertLess(res["central"]["kwh"], res["high"]["kwh"])

    def test_default_coefficients_bracket_published_per_prompt_figures(self):
        coef, _ = tf.load_coefficients(None)
        chat = [{"model": "m", "input": 1000, "cache_write": 0, "cache_read": 0, "output": 500}]
        res = tf.estimate(chat, coef, 400)
        wh = {s: res[s]["kwh"] * 1000 / coef["pue"][s] for s in tf.SCENARIOS}
        self.assertLess(wh["low"], 0.24)   # Google 2025, median Gemini text prompt
        self.assertGreater(wh["high"], 0.3)  # Epoch AI 2025, a typical GPT-4o query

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


if __name__ == "__main__":
    unittest.main()
