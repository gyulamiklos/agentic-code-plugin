"""Tests for the unattended-run dispatcher template (skills/04-unattended-run/templates/run.py).

A fake `claude` reads the task id from the prompt and behaves as tests/<id> in its folder says:
done, limit, fail, mentions-rate-limit, or sleep.
"""
import datetime as dt
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

for _v in [v for v in os.environ if v.startswith("GIT_")]:
    del os.environ[_v]  # the pre-commit hook exports GIT_* variables; the temp repos must not see them

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(ROOT, "plugins", "agentic-code", "skills", "04-unattended-run", "templates")

FAKE = r'''#!/usr/bin/env python3
import json, os, re, sys, time
here = os.path.dirname(os.path.abspath(__file__))
if sys.argv[1:3] == ["auth", "status"]:
    print(json.dumps({"loggedIn": True, "authMethod": "claude.ai"})); sys.exit(0)
if "--help" in sys.argv:
    print("--permission-mode --output-format --permission-prompts"); sys.exit(0)
with open(os.path.join(here, "argv"), "a") as f:
    f.write(" ".join(sys.argv[1:]) + " BG=" + os.environ.get("CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS", "") + "\n")
prompt = sys.stdin.read()
tid = re.search(r"Task id: (\S+)", prompt).group(1)
mode = open(os.path.join(here, "behaviour", tid)).read().strip()
state = os.path.join(os.getcwd(), "unattended", "state")
if mode == "done":
    open(os.path.join(state, tid + ".done"), "w").close()
    print(json.dumps({"is_error": False, "result": "done"}))
elif mode == "limit":
    print("You've hit your 5-hour limit \u00b7 resets 3:50am (Europe/London)"); sys.exit(1)
elif mode == "mentions-rate-limit":
    print(json.dumps({"is_error": False, "result": "I added the rate limit middleware but tests fail"}))
elif mode == "error-tokens":
    print(json.dumps({"type": "result", "subtype": "error_max_turns", "is_error": True, "result": "",
                      "usage": {"output_tokens": 529}})); sys.exit(1)
elif mode == "approve-other":
    open(os.path.join(state, "02-b.approved"), "w").close()
    open(os.path.join(state, "03-c.done"), "w").close()
    open(os.path.join(state, tid + ".done"), "w").close()
    print(json.dumps({"is_error": False, "result": "done"}))
elif mode == "crash":
    sys.exit(1)
elif mode == "sleep":
    time.sleep(30)
else:
    print(json.dumps({"is_error": False, "result": "stopped half way"}))
'''


def slurp(p):
    with open(p) as f:
        return f.read()


def load_module():
    spec = importlib.util.spec_from_file_location("unattended_run", os.path.join(TEMPLATE, "run.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Dispatcher(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)
        g = lambda *a: subprocess.run(["git", "-C", self.repo] + list(a), check=True, capture_output=True)
        g("init", "-q", "-b", "main")
        g("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "init")
        g("switch", "-q", "-c", "unattended/test")
        self.u = os.path.join(self.repo, "unattended")
        os.makedirs(os.path.join(self.u, "tasks"))
        shutil.copy(os.path.join(TEMPLATE, "run.py"), self.u)
        shutil.copy(os.path.join(TEMPLATE, "PREAMBLE.md"), self.u)
        self.fake_dir = os.path.join(self.tmp, "fake")
        os.makedirs(os.path.join(self.fake_dir, "behaviour"))
        fake = os.path.join(self.fake_dir, "claude")
        with open(fake, "w") as f:
            f.write(FAKE)
        os.chmod(fake, 0o755)
        self.config(claude_bin=fake)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def config(self, **kw):
        cfg = {"branch": "unattended/test", "task_timeout_min": 5, "max_attempts": 3}
        cfg.update(kw)
        if not hasattr(self, "_cfg"):
            self._cfg = {}
        self._cfg.update(cfg)
        with open(os.path.join(self.u, "config.json"), "w") as f:
            json.dump(self._cfg, f)

    def task(self, tid, behaviour, header=""):
        with open(os.path.join(self.u, "tasks", tid + ".md"), "w") as f:
            f.write(("---\n%s\n---\n" % header if header else "") + "Do %s.\n" % tid)
        with open(os.path.join(self.fake_dir, "behaviour", tid), "w") as f:
            f.write(behaviour)

    def run_py(self, *args):
        r = subprocess.run([sys.executable, os.path.join(self.u, "run.py")] + list(args),
                           capture_output=True, text=True, cwd=self.tmp, timeout=120)
        return r.stdout.strip()

    def has(self, name):
        return os.path.exists(os.path.join(self.u, "state", name))

    def test_done_marker_counts_and_run_finishes(self):
        self.task("01-a", "done")
        self.task("02-b", "done")
        self.assertEqual(self.run_py("run"), "finished")
        self.assertTrue(self.has("01-a.done") and self.has("02-b.done") and self.has("finished"))
        status = slurp(os.path.join(self.u, "STATUS.md"))
        self.assertIn("| 02-b | done |", status)

    def test_exit_zero_without_marker_is_a_failure_and_gives_up_after_max_attempts(self):
        self.task("01-a", "fail")
        self.task("02-b", "done")
        self.assertEqual(self.run_py("run"), "finished")
        self.assertTrue(self.has("01-a.failed"))
        self.assertEqual(slurp(os.path.join(self.u, "state", "01-a.attempts")), "3")
        self.assertTrue(self.has("02-b.done"))

    def test_limit_is_not_an_attempt_and_blocks_until_reset(self):
        self.task("01-a", "limit")
        self.assertEqual(self.run_py("run"), "limit")
        self.assertFalse(self.has("01-a.attempts"))
        self.assertTrue(self.has("resume-after"))
        calls = slurp(os.path.join(self.fake_dir, "argv")).count("\n")
        self.assertEqual(self.run_py("run"), "limit")  # before the reset: claude is not started again
        self.assertEqual(slurp(os.path.join(self.fake_dir, "argv")).count("\n"), calls)

    def test_a_normal_end_that_mentions_rate_limits_is_a_failure_not_a_limit(self):
        self.task("01-a", "mentions-rate-limit")
        self.run_py("run")
        self.assertFalse(self.has("resume-after"))
        self.assertTrue(self.has("01-a.failed"))

    def test_dependents_of_a_failed_task_are_blocked_and_independent_tasks_still_run(self):
        self.task("01-a", "fail")
        self.task("02-b", "done", "needs: 01-a")
        self.task("03-c", "done", "needs: 02-b")
        self.task("04-d", "done")
        self.assertEqual(self.run_py("run"), "finished")
        self.assertFalse(self.has("02-b.done") or self.has("03-c.done"))
        self.assertTrue(self.has("04-d.done"))
        self.assertIn("| 03-c | blocked |", slurp(os.path.join(self.u, "STATUS.md")))

    def test_dependency_order_beats_file_name_order(self):
        self.task("01-a", "done", "needs: 02-b")
        self.task("02-b", "done")
        self.assertEqual(self.run_py("run"), "finished")
        argv = slurp(os.path.join(self.fake_dir, "argv"))
        self.assertEqual(argv.count("\n"), 2)

    def test_review_point_waits_until_approved(self):
        self.task("01-a", "done")
        self.task("02-b", "done", "review: true")
        self.task("03-c", "done", "needs: 02-b")
        self.assertEqual(self.run_py("run"), "stuck")
        self.assertFalse(self.has("02-b.done"))
        self.run_py("approve", "02-b")
        self.assertEqual(self.run_py("run"), "finished")
        self.assertTrue(self.has("03-c.done"))

    def test_pause_stops_before_claude_starts(self):
        self.task("01-a", "done")
        self.run_py("pause")
        self.assertEqual(self.run_py("run"), "paused")
        self.assertFalse(os.path.exists(os.path.join(self.fake_dir, "argv")))
        self.run_py("resume")
        self.assertEqual(self.run_py("run"), "finished")

    def test_wrong_branch_or_default_branch_refuses_to_run(self):
        self.task("01-a", "done")
        self.config(branch="unattended/other")
        self.assertEqual(self.run_py("run"), "blocked-branch")
        subprocess.run(["git", "-C", self.repo, "switch", "-q", "main"], check=True)
        self.config(branch="main")
        self.assertEqual(self.run_py("run"), "blocked-branch")
        self.assertFalse(os.path.exists(os.path.join(self.fake_dir, "argv")))

    def test_auto_mode_denies_prompts_and_sets_background_ceiling(self):
        self.task("01-a", "done")
        self.run_py("run")
        argv = slurp(os.path.join(self.fake_dir, "argv"))
        self.assertIn("--permission-mode auto", argv)
        self.assertIn("--permission-prompts none", argv)
        self.assertIn("BG=0", argv)

    def test_timeout_counts_as_an_attempt(self):
        self.task("01-a", "sleep")
        self.config(task_timeout_min=0.02, max_attempts=1)
        self.run_py("run")
        self.assertTrue(self.has("01-a.failed"))
        self.assertFalse(self.has("resume-after"))

    def test_an_error_whose_token_count_is_529_is_a_failure_not_a_limit(self):
        self.task("01-a", "error-tokens")
        self.run_py("run")
        self.assertFalse(self.has("resume-after"))
        self.assertTrue(self.has("01-a.failed"))

    def test_empty_queue_is_not_finished_and_runs_no_on_finish(self):
        marker = os.path.join(self.tmp, "finish-ran")
        self.config(on_finish="touch %s" % marker)
        self.assertEqual(self.run_py("run"), "empty")
        self.assertFalse(self.has("finished") or os.path.exists(marker))

    def test_on_finish_runs_once_when_the_queue_is_done(self):
        marker = os.path.join(self.tmp, "finish-ran")
        self.config(on_finish="echo x >> %s" % marker)
        self.task("01-a", "done")
        self.run_py("run")
        self.run_py("loop")
        self.assertEqual(slurp(marker), "x\n")

    def test_a_cycle_is_reported_by_plan_and_blocks_only_its_tasks(self):
        self.task("01-a", "done", "needs: 02-b")
        self.task("02-b", "done", "needs: 01-a")
        self.task("03-c", "done")
        r = subprocess.run([sys.executable, os.path.join(self.u, "run.py"), "plan"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("blocked (cycle)", r.stdout)
        self.assertEqual(self.run_py("run"), "finished")
        self.assertTrue(self.has("03-c.done"))
        self.assertFalse(self.has("01-a.done"))

    def test_needs_by_number_prefix_and_unknown_needs(self):
        self.task("01-parser", "done")
        self.task("02-b", "done", "needs: 01")
        self.task("03-c", "done", "needs: 99")
        self.assertEqual(self.run_py("run"), "finished")
        self.assertTrue(self.has("02-b.done"))
        self.assertIn("| 03-c | blocked (unknown need 99) |", slurp(os.path.join(self.u, "STATUS.md")))

    def test_a_session_cannot_approve_a_review_point_or_mark_another_task_done(self):
        self.task("01-a", "approve-other")
        self.task("02-b", "done", "review: true")
        self.task("03-c", "done")
        self.assertEqual(self.run_py("run"), "stuck")
        self.assertFalse(self.has("02-b.approved"))
        self.assertTrue(self.has("03-c.done"))  # it really ran, after the forged marker was removed
        self.assertEqual(slurp(os.path.join(self.fake_dir, "argv")).count("\n"), 2)
        self.assertIn("01-a created 02-b.approved", slurp(os.path.join(self.u, "STATUS.md")))

    def test_sessions_that_crash_at_once_stop_the_pass(self):
        self.config(max_attempts=10)
        self.task("01-a", "crash")
        self.task("02-b", "done")
        self.assertEqual(self.run_py("run"), "broken")
        self.assertEqual(slurp(os.path.join(self.u, "state", "01-a.attempts")), "3")
        self.assertFalse(self.has("02-b.done"))

    def test_a_missing_claude_binary_stops_with_a_status_note(self):
        self.config(claude_bin=os.path.join(self.tmp, "no-such-claude"))
        self.task("01-a", "done")
        self.assertEqual(self.run_py("run"), "broken")
        self.assertIn("cannot start", slurp(os.path.join(self.u, "STATUS.md")))

    def test_finished_holds_in_run_and_loop_until_resume(self):
        self.task("01-a", "done")
        self.run_py("run")
        self.task("02-b", "done")
        self.assertEqual(self.run_py("loop"), "finished")
        self.assertFalse(self.has("02-b.done"))
        self.run_py("resume")
        self.assertEqual(self.run_py("loop"), "finished")
        self.assertTrue(self.has("02-b.done"))

    def test_self_test_passes_with_the_fake(self):
        self.assertTrue(self.run_py("self-test").endswith("OK"))


class Parsing(unittest.TestCase):
    def setUp(self):
        self.m = load_module()

    def test_limit_samples(self):
        for s in self.m.LIMIT_SAMPLES:
            self.assertTrue(self.m.is_limit(s), s)
        self.assertFalse(self.m.is_limit("All 42 tests pass."))

    def test_reset_time_in_named_zone_is_the_next_occurrence(self):
        from zoneinfo import ZoneInfo
        ref = dt.datetime(2026, 12, 17, 23, 36, tzinfo=ZoneInfo("Europe/London"))
        r = self.m.parse_reset("resets 3:50am (Europe/London)", ref)
        self.assertEqual(r, dt.datetime(2026, 12, 18, 3, 50, tzinfo=ZoneInfo("Europe/London")))

    def test_reset_pm_without_minutes(self):
        ref = dt.datetime(2026, 12, 17, 10, 0).astimezone()
        r = self.m.parse_reset("Your limit will reset at 5pm", ref)
        self.assertEqual((r.hour, r.minute, r.day), (17, 0, ref.day))

    def test_unparsable_reset(self):
        self.assertIsNone(self.m.parse_reset("usage limit reached"))


if __name__ == "__main__":
    unittest.main()
