"""Tests for the unattended-run dispatcher template (skills/d-unattended-run/templates/run.py).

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
TEMPLATE = os.path.join(ROOT, "plugins", "agentic-code", "skills", "d-unattended-run", "templates")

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

# Speaks agy 1.6 as observed: the prompt on stdin without -p, a nested result event, quota per model group.
FAKE_AGY = r'''#!/usr/bin/env python3
import json, os, re, sys, time
here = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
if args[:1] == ["usage"]:
    print(open(os.path.join(here, "quota.json")).read()); sys.exit(0)
if args[:1] == ["models"]:
    print("gemini-x-high\tGemini X (High)\nclaude-x-high\tClaude X (High)"); sys.exit(0)
if "--help" in args:
    print("--mode --output-format --no-server --model"); sys.exit(0)
if "-p" in args:
    sys.exit(2)
model = args[args.index("--model") + 1]
with open(os.path.join(here, "agy-argv"), "a") as f:
    f.write(" ".join(args) + "\n")
tid = re.search(r"Task id: (\S+)", sys.stdin.read()).group(1)
mode = open(os.path.join(here, "agy-" + model)).read().strip()
def result(status, **kw):
    print(json.dumps({"event": "result", "result": dict(kw, status=status)}))
if mode == "done":
    open(os.path.join(os.getcwd(), "unattended", "state", tid + ".done"), "w").close()
    result("SUCCESS", response="done")
elif mode == "quota-error":
    result("ERROR", response="", error="You have exhausted your quota on this model."); sys.exit(1)
elif mode == "stops":
    result("SUCCESS", response="stopped half way")
else:
    result("ERROR", response="", error="not signed in"); sys.exit(1)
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

    # ---------- several runners ----------

    def runners(self, claude="limit", agy_claude="done", agy_gemini="done", quota=None, **kw):
        """Three runners in order: claude, agy with a Claude model, agy with a Gemini model."""
        agy = os.path.join(self.fake_dir, "agy")
        with open(agy, "w") as f:
            f.write(FAKE_AGY)
        os.chmod(agy, 0o755)
        for model, mode in (("claude-x-high", agy_claude), ("gemini-x-high", agy_gemini)):
            with open(os.path.join(self.fake_dir, "agy-" + model), "w") as f:
                f.write(mode)
        self.quota(quota or {})
        self.config(runners=[{"name": "claude", "cli": "claude"},
                             {"name": "agy-claude", "cli": "agy", "bin": agy, "model": "claude-x-high"},
                             {"name": "agy-gemini", "cli": "agy", "bin": agy, "model": "gemini-x-high"}], **kw)
        self.task("01-a", claude)

    def quota(self, left):
        """left: {bucket id: (remaining fraction, reset time)}; the buckets not named are full."""
        buckets = []
        for i in ("gemini-weekly", "gemini-5h", "3p-weekly", "3p-5h"):
            fraction, reset = left.get(i, (1, None))
            buckets.append(dict({"id": i, "remaining_fraction": fraction}, **({"reset_time": reset} if reset else {})))
        with open(os.path.join(self.fake_dir, "quota.json"), "w") as f:
            json.dump({"command": {"data": {"groups": [{"buckets": buckets}]}}}, f)

    def state(self, name):
        return slurp(os.path.join(self.u, "state", name))

    def agy_calls(self):
        p = os.path.join(self.fake_dir, "agy-argv")
        return slurp(p).splitlines() if os.path.exists(p) else []

    def test_a_limit_moves_the_same_task_to_the_next_runner(self):
        self.runners()
        self.task("02-b", "done")
        self.assertEqual(self.run_py("run"), "finished")
        self.assertTrue(self.has("01-a.done") and self.has("02-b.done"))
        self.assertFalse(self.has("01-a.attempts"))
        self.assertEqual(self.state("01-a.runner"), "agy-claude")
        self.assertEqual(self.state("02-b.runner"), "agy-claude")  # claude is still limited
        self.assertEqual(slurp(os.path.join(self.fake_dir, "argv")).count("\n"), 1)
        self.assertIn("--no-server --output-format stream-json --mode auto --model claude-x-high", self.agy_calls()[0])

    def test_the_first_runner_is_used_again_after_its_reset(self):
        self.runners(claude="done")
        self.run_py("status")  # creates state/
        with open(os.path.join(self.u, "state", "resume-after.claude"), "w") as f:
            f.write("2020-01-01T00:00:00+00:00")
        self.assertEqual(self.run_py("run"), "finished")
        self.assertEqual(self.state("01-a.runner"), "claude")

    def test_agy_model_groups_run_out_separately(self):
        self.runners(agy_claude="quota-error", quota={"3p-5h": (0, "2099-01-01T05:00:00Z")})
        self.assertEqual(self.run_py("run"), "finished")
        self.assertEqual(self.state("01-a.runner"), "agy-gemini")
        self.assertTrue(self.state("resume-after.agy-claude").startswith(("2099-01-01", "2098-12-31")))
        self.assertFalse(self.has("resume-after.agy-gemini"))

    def test_an_agy_session_that_ends_quietly_with_an_empty_quota_is_a_limit(self):
        self.runners(agy_claude="stops", quota={"3p-weekly": (0, "2099-01-01T05:00:00Z")})
        self.assertEqual(self.run_py("run"), "finished")
        self.assertFalse(self.has("01-a.attempts"))
        self.assertEqual(self.state("01-a.runner"), "agy-gemini")

    def test_an_agy_session_that_stops_with_quota_left_is_a_failed_attempt(self):
        self.runners(agy_claude="stops")
        self.assertEqual(self.run_py("run"), "finished")
        self.assertTrue(self.has("01-a.failed"))
        self.assertFalse(self.has("resume-after.agy-claude"))

    def test_waits_for_the_earliest_reset_when_every_runner_is_limited(self):
        self.runners(agy_claude="quota-error", agy_gemini="quota-error",
                     quota={"3p-5h": (0, "2099-01-01T05:00:00Z"), "gemini-5h": (0, "2098-01-01T05:00:00Z")})
        self.assertEqual(self.run_py("run"), "limit")
        self.assertFalse(self.has("01-a.attempts"))
        calls = len(self.agy_calls())
        self.assertEqual(self.run_py("run"), "limit")
        self.assertEqual(len(self.agy_calls()), calls)
        mod = load_module()
        mod.STATE = os.path.join(self.u, "state")
        first = mod.resume_after({"runners": [{"name": "agy-claude"}, {"name": "agy-gemini"}]})
        self.assertEqual(first.astimezone(dt.timezone.utc).year, 2098)
        self.run_py("resume")
        self.assertFalse([f for f in os.listdir(os.path.join(self.u, "state")) if f.startswith("resume-after")])

    def test_a_runner_that_cannot_work_is_set_aside_without_an_attempt(self):
        self.runners(agy_claude="signed-out")
        self.config(claude_bin=os.path.join(self.tmp, "no-such-claude"))
        self.assertEqual(self.run_py("run"), "finished")
        self.assertEqual(self.state("01-a.runner"), "agy-gemini")
        self.assertFalse(self.has("01-a.attempts"))
        status = slurp(os.path.join(self.u, "STATUS.md"))
        self.assertIn("claude set aside", status)
        self.assertIn("agy-claude set aside", status)

    def test_a_task_that_crashes_every_runner_is_given_up_in_the_end(self):
        self.runners(claude="crash", agy_claude="signed-out", agy_gemini="signed-out", limit_wait_min=-10)
        self.assertEqual(self.run_py("run"), "broken")
        self.assertTrue(self.has("01-a.failed"))

    def test_plan_and_self_test_cover_every_runner(self):
        self.runners(claude="done")
        plan = self.run_py("plan")
        for name in ("claude", "agy-claude", "agy-gemini"):
            self.assertIn("runner %s:" % name, plan)
        self.assertTrue(self.run_py("self-test").endswith("OK"))
        self._cfg["runners"][2]["model"] = "gemini-gone"
        self.config()
        out = self.run_py("self-test")
        self.assertIn("agy has no model 'gemini-gone'", out)
        self.assertTrue(out.endswith("FAILED"))

    def test_a_bad_runner_list_is_refused(self):
        self.task("01-a", "done")
        for bad in ([{"name": "x", "cli": "codex"}], [{"cli": "claude"}],
                    [{"name": "x", "cli": "claude"}, {"name": "x", "cli": "claude"}]):
            self.config(runners=bad)
            r = subprocess.run([sys.executable, os.path.join(self.u, "run.py"), "run"], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("config.json", r.stderr)
        self.assertFalse(self.has("01-a.done"))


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
