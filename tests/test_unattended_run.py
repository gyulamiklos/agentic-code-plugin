"""Tests for the unattended-run dispatcher template (skills/d-unattended-run/templates/run.py).

A fake `claude` reads the task id from the prompt and behaves as tests/<id> in its folder says:
done, limit, fail, mentions-rate-limit, or sleep.
"""
import datetime as dt
import fcntl
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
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
elif mode == "slow":
    time.sleep(2)
    open(os.path.join(state, tid + ".done"), "w").close()
    print(json.dumps({"is_error": False, "result": "done"}))
elif mode == "overloaded":
    print("API Error: 529 overloaded_error"); sys.exit(1)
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
    f.write(" ".join(args) + " PWD=" + os.environ["PWD"] + "\n")
tid = re.search(r"Task id: (\S+)", sys.stdin.read()).group(1)
mode = open(os.path.join(here, "agy-" + model)).read().strip()
def result(status, **kw):
    print(json.dumps({"event": "result", "result": dict(kw, status=status)}))
if mode in ("done", "slow"):
    time.sleep(2 if mode == "slow" else 0)
    open(os.path.join(os.getcwd(), "unattended", "state", tid + ".done"), "w").close()
    result("SUCCESS", response="done")
elif mode == "quota-error":
    result("ERROR", response="", error="You have exhausted your quota on this model."); sys.exit(1)
elif mode == "denied":
    result("SUCCESS", response="", denied_actions=[{"action": "write_file", "display_name": "Edit"}])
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


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.xdg = os.environ.get("XDG_STATE_HOME")
        os.environ["XDG_STATE_HOME"] = os.path.join(self.tmp, "xdg")  # never the real shared state
        self.shared = os.path.join(self.tmp, "xdg", "agentic-code", "usage")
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
        os.environ.pop("XDG_STATE_HOME")
        if self.xdg is not None:
            os.environ["XDG_STATE_HOME"] = self.xdg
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


class Dispatcher(Base):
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

    def note(self, tid, text):
        os.makedirs(os.path.join(self.u, "notes"), exist_ok=True)
        with open(os.path.join(self.u, "notes", tid + ".md"), "w") as f:
            f.write(text)

    def test_status_lists_the_decisions_for_the_user(self):
        for tid in ("01-a", "02-b", "03-c", "04-d", "05-e"):
            self.task(tid, "done" if tid != "05-e" else "half")
        self.note("01-a", "Done.\n\n**Decisions**\n- [ask] The list is sorted by name | not date;\n  undo: revert abc1\n"
                          "- [fyi] A helper moved\n\n**Shortcuts**\n- not a decision\n")
        self.note("02-b", "## Decisions\n\n- no tag at all\n- [FYI] internal\n## Open\n- something\n")
        self.note("03-c", "**Decisions:** none\n**Shortcuts:** none\n")
        self.note("05-e", "**Decisions**\n* [ask] Half done, but decided\n")
        self.run_py("run")
        status = slurp(os.path.join(self.u, "STATUS.md"))
        part = status.split("## For you to decide")[1]
        self.assertIn("1. 01-a: The list is sorted by name | not date; undo: revert abc1\n", part)
        self.assertIn("2. 02-b: no tag at all\n", part)
        self.assertIn("3. 05-e: Half done, but decided\n", part)
        self.assertNotIn("not a decision", part)
        self.assertNotIn("something", part)
        self.assertIn("without you: 2", part)
        self.assertIn('No "Decisions" part in the note of: 04-d.', part)

    def test_status_without_decisions(self):
        self.task("01-a", "done")
        self.note("01-a", "**Decisions**\n- none\n")
        self.task("02-b", "half")
        self.run_py("run")
        part = slurp(os.path.join(self.u, "STATUS.md")).split("## For you to decide")[1]
        self.assertIn("Nothing.", part)
        self.assertNotIn("in the note of", part)

    def test_a_note_of_an_unfinished_task_without_decisions_is_named(self):
        self.task("01-a", "half")
        self.note("01-a", "Got half way.\n")
        self.run_py("run")
        self.assertIn("in the note of: 01-a.", slurp(os.path.join(self.u, "STATUS.md")))

    def test_an_unreadable_note_does_not_stop_the_run(self):
        self.task("01-a", "done")
        os.makedirs(os.path.join(self.u, "notes", "01-a.md"))
        self.task("02-b", "done")
        os.makedirs(os.path.join(self.u, "notes"), exist_ok=True)
        with open(os.path.join(self.u, "notes", "02-b.md"), "wb") as f:
            f.write(b"**Decisions**\n- [ask] \xff odd byte\n")
        self.assertEqual(self.run_py("run"), "finished")
        part = slurp(os.path.join(self.u, "STATUS.md")).split("## For you to decide")[1]
        self.assertIn("odd byte", part)
        self.assertIn("in the note of: 01-a.", part)

    def test_a_decision_in_another_form_is_not_lost(self):
        read = load_module().read_decisions
        self.assertEqual(read("### Decisions\n1. [ask] One\n2) Two\n")[0], ["One", "Two"])
        self.assertEqual(read("**Decisions**\n\nKept the old name.\nIt is shorter.\n")[0],
                         ["Kept the old name. It is shorter."])
        self.assertEqual(read("**Decisions:** [ask] Same line\n")[0], ["Same line"])
        self.assertEqual(read("**Decisions:** None.\n"), ([], 0, True))
        self.assertEqual(read("Decisions were hard.\n"), ([], 0, False))
        for head in ("## 5. Decisions", "**Decisions made**", "Decisions:", "- **Decisions:**", "**Decisions**:"):
            self.assertEqual(read(head + "\n- [ask] One\n- Two\n"), (["One", "Two"], 0, True), head)

    def test_an_ask_item_is_never_lost(self):
        read = load_module().read_decisions
        for text, asks, fyi in (
                ("## Decisions\n### Needs you\n- [ask] A\n- B\n### Internal\n- [fyi] C\n", ["A", "B"], 1),
                ("## Decisions\n**Storage:** [ask] SQLite\n**Names:** [fyi] short\n", ["Storage: SQLite"], 1),
                ("**Decisions**\n- [ask] Sorted\n  **not** by date, see\n#12 for why\n- [ask] B\n",
                 ["Sorted **not** by date, see #12 for why", "B"], 0),
                ("**Decisions**\n[fyi] B\n[ask] A\n", ["A"], 1),
                ("**Decisions**\n- [fyi] B\n\n[ask] A\n", ["A"], 1),
                ("**Shortcuts**\n- none\n- [ask] In the wrong part\n- a shortcut\n", ["In the wrong part"], 0)):
            self.assertEqual(read(text), (asks, fyi, True), text)

    def test_the_list_stays_short(self):
        read = load_module().read_decisions
        for text, asks, fyi in (
                ("**Decisions**\n- [ask] X\n  - other way: Y\n  - undo: Z\n", ["X other way: Y undo: Z"], 0),
                ("**Decisions**\n- [fyi] X\n    - why: Y\n- **[fyi]** Z\n- `[fyi]` W\n", [], 3),
                ("**Decisions**\n```\n- [ask] X\n```\n", ["X"], 0),
                ("**Decisions**\n- none needed\n- **Shortcuts:** many\n- more\n", [], 0),
                ("**Decisions**\n- [ask] X\nShortcuts:\n- more\n", ["X"], 0),
                ("**Decisions**\n- [ask] X\n\n**What was done**\n- more\n", ["X"], 0),
                ("**Decisions**\n- None of the old links work now\n", ["None of the old links work now"], 0)):
            self.assertEqual(read(text), (asks, fyi, True), text)

    def test_the_form_in_the_preamble_is_read_by_the_dispatcher(self):
        preamble = slurp(os.path.join(TEMPLATE, "PREAMBLE.md"))
        example = preamble.split("```")[1]
        asks, fyi, found = load_module().read_decisions(example)
        self.assertTrue(found)
        self.assertEqual((len(asks), fyi), (1, 1))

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
        log = slurp(os.path.join(self.u, "log", "dispatcher.log"))
        self.assertRegex(log, r"limit on agy-claude .* not used before (2099-01-01|2098-12-31)")
        self.assertNotIn("limit on agy-gemini", log)
        self.assertFalse([f for f in os.listdir(os.path.join(self.u, "state")) if f.startswith("resume-after")])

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

    def test_a_denied_action_warns_and_moves_the_task_to_the_next_runner(self):
        self.runners(agy_claude="denied")
        self.assertEqual(self.run_py("run"), "finished")
        self.assertEqual(self.state("01-a.runner"), "agy-gemini")
        self.assertFalse(self.has("01-a.attempts"))
        self.assertIn("agy-claude denied write_file to 01-a", slurp(os.path.join(self.u, "STATUS.md")))

    def test_denied_actions_on_the_only_runner_stop_the_run(self):
        self.runners(agy_claude="denied")
        self.config(runners=self._cfg["runners"][1:2])
        self.task("02-b", "done")
        self.assertEqual(self.run_py("run"), "broken")
        self.assertFalse(self.has("02-b.attempts"))

    def test_a_run_started_through_a_symlink_uses_the_real_path(self):
        self.runners()
        link = os.path.join(self.tmp, "link")
        os.symlink(self.repo, link)
        subprocess.run([sys.executable, os.path.join(link, "unattended", "run.py"), "run"], cwd=link,
                       env=dict(os.environ, PWD=link), capture_output=True)
        self.assertIn("PWD=" + os.path.realpath(self.repo), self.agy_calls()[0])

    def test_self_test_refuses_accept_edits_for_agy(self):
        self.runners(claude="done", permission_mode="acceptEdits")
        self.assertIn("agy denies every command", self.run_py("self-test"))

    def test_sigterm_ends_the_session_and_says_so_in_the_status(self):
        self.task("01-a", "slow")
        p = subprocess.Popen([sys.executable, os.path.join(self.u, "run.py"), "loop"], cwd=self.tmp)
        end = time.time() + 20
        while not os.path.exists(os.path.join(self.fake_dir, "argv")) and time.time() < end:
            time.sleep(0.02)
        p.terminate()
        self.assertEqual(p.wait(20), 143)
        self.assertIn("STOPPED by a signal", slurp(os.path.join(self.u, "STATUS.md")))
        time.sleep(2.2)
        self.assertFalse(self.has("01-a.done"))  # the session was ended too

    def test_start_runs_the_loop_in_its_own_session(self):
        self.task("01-a", "slow")
        self.task("02-b", "slow")
        self.task("03-c", "slow")
        self.assertIn("started", self.run_py("start"))
        self.assertEqual(self.run_py("start"), "already running")
        self.assertNotIn("NOT running", self.run_py("status"))
        end = time.time() + 20
        while "NOT running" not in self.run_py("status") and time.time() < end:
            time.sleep(0.1)
        self.assertTrue(self.has("finished"))

    def test_start_reports_a_loop_that_ends_at_once(self):
        self.config(branch="unattended/other")
        self.task("01-a", "done")
        self.assertIn("ended at once (exit code 1): blocked-branch", self.run_py("start"))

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
        first = mod.resume_after({"runners": [
            {"name": "agy-claude", "cli": "agy", "model": "claude-x-high"},
            {"name": "agy-gemini", "cli": "agy", "model": "gemini-x-high"}]})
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


class SharedUsage(Base):
    """Several dispatchers on one machine spread over the quotas through one shared folder."""

    def setUp(self):
        super().setUp()
        self.held = []

    def tearDown(self):
        for f in self.held:
            f.close()
        super().tearDown()

    def other(self, name, pool="", task="09-x", alive=True):
        """The entry of another run; alive while this process holds its lock."""
        os.makedirs(os.path.join(self.shared, "runs"), exist_ok=True)
        f = open(os.path.join(self.shared, "runs", name + ".json"), "w")
        json.dump({"dir": "/other/" + name, "branch": "unattended/o", "task": task, "pool": pool}, f)
        f.flush()
        if alive:
            fcntl.flock(f, fcntl.LOCK_EX)
            self.held.append(f)
        else:
            f.close()

    def limits(self, **left):
        os.makedirs(self.shared, exist_ok=True)
        with open(os.path.join(self.shared, "limits.json"), "w") as f:
            json.dump({k.replace("__", ":"): v for k, v in left.items()}, f)

    def shared_limits(self):
        p = os.path.join(self.shared, "limits.json")
        return json.loads(slurp(p)) if os.path.exists(p) else {}

    def entries(self):
        d = os.path.join(self.shared, "runs")
        return sorted(os.listdir(d)) if os.path.isdir(d) else []

    def assert_default(self):
        self.assertEqual((self.entries(), self.shared_limits()), ([], {}))

    def start(self, unattended, cmd="run"):
        return subprocess.Popen([sys.executable, os.path.join(unattended, "run.py"), cmd],
                                stdout=subprocess.PIPE, text=True, cwd=self.tmp)

    def until(self, condition):
        end = time.time() + 20
        while not condition():
            self.assertLess(time.time(), end, "timed out")
            time.sleep(0.02)

    # choice

    def test_the_first_quota_no_other_run_uses_is_taken(self):
        for used, expected in (([], "claude"), (["claude"], "agy-claude"), (["claude", "agy:3p"], "agy-gemini"),
                               (["agy:3p"], "claude"), (["claude", "agy:3p", "agy:gemini"], "claude"),
                               (["claude", "claude", "agy:3p", "agy:3p", "agy:gemini"], "agy-gemini")):
            with self.subTest(used=used):
                for f in self.held:
                    f.close()
                self.held = []
                shutil.rmtree(self.shared, ignore_errors=True)
                shutil.rmtree(os.path.join(self.u, "state"), ignore_errors=True)
                self.runners(claude="done")
                for i, pool in enumerate(used):
                    self.other("r%d" % i, pool)
                self.assertIn("next task on: " + expected, self.run_py("usage"))
                self.assertEqual(self.run_py("run"), "finished")
                self.assertEqual(self.state("01-a.runner"), expected)

    def test_a_waiting_run_uses_no_quota(self):
        self.runners(claude="done")
        self.other("waits", pool="", task="")
        self.run_py("run")
        self.assertEqual(self.state("01-a.runner"), "claude")

    def test_two_runs_started_together_take_different_quotas(self):
        self.runners(claude="slow", agy_claude="slow", agy_gemini="slow")
        repo2 = os.path.join(self.tmp, "repo2")
        shutil.copytree(self.repo, repo2)
        u2 = os.path.join(repo2, "unattended")
        runs = [self.start(self.u), self.start(u2)]
        for p in runs:
            self.assertEqual(p.communicate(timeout=60)[0].strip(), "finished")
        used = {self.state("01-a.runner"), slurp(os.path.join(u2, "state", "01-a.runner"))}
        self.assertEqual(used, {"claude", "agy-claude"})
        self.assert_default()

    def test_a_run_without_runners_is_seen_by_the_others(self):
        self.task("01-a", "slow")
        p = self.start(self.u)
        try:
            self.until(lambda: self.entries() and '"claude"' in slurp(os.path.join(self.shared, "runs", self.entries()[0])))
            self.assertIn("claude: free, used by this run (01-a)", self.run_py("usage"))
        finally:
            p.communicate(timeout=60)
        self.assert_default()

    # limits

    def test_a_limit_with_a_known_reset_is_shared(self):
        self.runners(agy_claude="quota-error", quota={"3p-5h": (0, "2099-01-01T05:00:00Z")})
        self.other("alive")
        self.assertEqual(self.run_py("run"), "finished")
        self.assertEqual(sorted(self.shared_limits()), ["agy:3p", "claude"])

    def test_a_limit_with_an_unknown_reset_stays_local(self):
        self.runners(claude="overloaded")
        self.other("alive")
        self.assertEqual(self.run_py("run"), "finished")
        self.assertEqual(self.state("01-a.runner"), "agy-claude")
        self.assertEqual(self.shared_limits(), {})

    def test_a_shared_limit_is_respected_without_starting_a_session(self):
        self.task("01-a", "done")
        self.other("alive")
        self.limits(claude="2099-01-01T00:00:00+00:00")
        self.assertEqual(self.run_py("run"), "limit")
        self.assertFalse(os.path.exists(os.path.join(self.fake_dir, "argv")))
        self.assertIn("wait", self.run_py("usage"))
        self.run_py("resume")
        self.assertEqual(self.run_py("run"), "finished")

    def test_an_expired_shared_limit_does_not_count_and_is_removed(self):
        self.task("01-a", "done")
        self.other("alive")
        self.limits(claude="2020-01-01T00:00:00+00:00")
        self.assertEqual(self.run_py("run"), "finished")
        self.assertEqual(self.shared_limits(), {})

    def test_a_claude_limit_binds_only_runners_with_the_same_model(self):
        self.task("01-a", "done")
        self.other("alive")
        self.limits(**{"claude@opus": "2099-01-01T00:00:00+00:00"})
        self.config(model="opus")
        self.assertEqual(self.run_py("run"), "limit")
        self.config(model="sonnet")
        self.assertEqual(self.run_py("run"), "finished")

    # back to the default state

    def test_the_last_run_leaves_the_default_state(self):
        self.runners()
        self.assertEqual(self.run_py("run"), "finished")  # claude hit a limit on the way
        self.assert_default()
        self.assertFalse(self.has("resume-after.claude"))
        self.assertTrue(self.has("01-a.done"))

    def test_every_way_to_stop_removes_the_entry_but_not_the_others(self):
        self.runners()
        self.other("alive", "agy:gemini")
        self.task("02-b", "done", "review: true")
        self.assertEqual(self.run_py("run"), "stuck")
        self.assertEqual(self.entries(), ["alive.json"])
        self.assertEqual(list(self.shared_limits()), ["claude"])
        self.run_py("pause")
        self.assertEqual(self.run_py("run"), "paused")
        self.assertEqual(self.entries(), ["alive.json"])
        self.run_py("resume")
        with open(os.path.join(self.u, "tasks", "03-c.md"), "wb") as f:
            f.write(b"\xff\xfe")  # not UTF-8: the dispatcher dies with an exception
        r = subprocess.run([sys.executable, os.path.join(self.u, "run.py"), "run"], capture_output=True, text=True)
        self.assertIn("UnicodeDecodeError", r.stderr)
        self.assertEqual(self.entries(), ["alive.json"])

    def test_a_killed_run_is_cleaned_up_by_the_next_reader(self):
        self.runners(claude="slow")
        p = self.start(self.u)
        self.until(lambda: self.entries() and "01-a" in slurp(os.path.join(self.shared, "runs", self.entries()[0])))
        self.limits(claude="2099-01-01T00:00:00+00:00")
        p.kill()
        p.communicate()
        self.assertEqual(len(self.entries()), 1)
        self.assertIn("claude: free", self.run_py("usage"))
        self.assert_default()

    def test_a_dead_entry_does_not_hold_a_quota(self):
        self.runners(claude="done")
        self.other("dead", "claude", alive=False)
        self.run_py("run")
        self.assertEqual(self.state("01-a.runner"), "claude")
        self.assert_default()

    # surface

    def test_usage_shows_who_uses_what_and_reset_keeps_live_runs(self):
        self.runners(claude="done")
        self.other("alive", "claude", task="03-parser")
        self.other("dead", "agy:gemini", alive=False)
        self.limits(agy__3p="2099-01-01T00:00:00+00:00")
        out = self.run_py("usage")
        self.assertIn("claude: free, used by /other/alive (03-parser)", out)
        self.assertRegex(out, "agy:3p: limited until 20(99|98)")
        self.assertIn("agy:gemini: free\n", out)
        self.assertIn("next task on: agy-gemini", out)
        self.run_py("status")
        self.assertIn("claude free (used by /other/alive)", slurp(os.path.join(self.u, "STATUS.md")))
        self.assertIn("still running: /other/alive", self.run_py("usage", "reset"))
        self.assertEqual((self.entries(), self.shared_limits()), (["alive.json"], {}))

    # faults

    def test_an_unusable_shared_folder_only_warns(self):
        self.runners()
        with open(os.path.join(self.tmp, "xdg"), "w") as f:
            f.write("a file where the folder should be")
        self.assertEqual(self.run_py("run"), "finished")
        self.assertEqual(self.state("01-a.runner"), "agy-claude")
        self.assertFalse(self.has("01-a.attempts"))
        self.assertEqual(slurp(os.path.join(self.u, "state", "warnings")).count("shared usage"), 1)

    def test_damaged_shared_files_count_as_empty(self):
        self.runners(claude="done")
        self.other("alive")
        for bad in ("{", "[]", '{"claude": 5}'):
            with open(os.path.join(self.shared, "limits.json"), "w") as f:
                f.write(bad)
            self.held[0].seek(0)
            self.held[0].truncate()
            self.held[0].write(bad)
            self.held[0].flush()
            self.assertIn("next task on: claude", self.run_py("usage"))


def sandbox_works():
    return shutil.which("bwrap") and subprocess.run(["bwrap", "--ro-bind", "/", "/", "true"], capture_output=True).returncode == 0


@unittest.skipUnless(sandbox_works(), "no bubblewrap here")
class Sandbox(Base):
    PROBE = """import os, subprocess, sys
root, home, common = sys.argv[1:4]
def can(p):
    try:
        open(p, "a").close()
        return True
    except OSError:
        return False
for n in ("new.txt", "AGENTS.md", ".claude/settings.json", "unattended/run.py", "unattended/state/x", "unattended/start.sh"):
    print(n, can(os.path.join(root, n)))
print("hooks", can(common + "/hooks/pre-commit"))
print("home", can(home + "/x"), "settings", can(home + "/.claude/settings.json"), "session", can(home + "/.claude/session"))
print("ssh", os.path.exists(home + "/.ssh/id"))
c = ["git", "-C", root, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "x"]
print("commit", subprocess.run(c).returncode == 0)
"""

    def test_only_the_project_is_writable_also_in_a_worktree(self):
        # not under /tmp, which the sandbox replaces
        base = tempfile.mkdtemp(dir=os.path.expanduser("~/.cache") if os.path.isdir(os.path.expanduser("~/.cache")) else "/var/tmp")
        self.addCleanup(shutil.rmtree, base, True)
        home, tree = os.path.join(base, "home"), os.path.join(base, "tree")
        main = os.path.join(base, "main")
        shutil.copytree(self.repo, main)
        subprocess.run(["git", "-C", main, "worktree", "add", "-q", "-b", "unattended/w", tree], check=True)
        for root in (main, tree):
            os.makedirs(os.path.join(root, ".claude"))
            os.makedirs(os.path.join(root, "unattended", "state"), exist_ok=True)
            for n, text in (("AGENTS.md", ""), (".claude/settings.json", "{}"), ("unattended/run.py", self.PROBE)):
                with open(os.path.join(root, n), "w") as f:
                    f.write(text)
            shutil.copy(os.path.join(TEMPLATE, "start.sh"), os.path.join(root, "unattended"))
        os.makedirs(os.path.join(home, ".claude"))
        os.makedirs(os.path.join(home, ".ssh"))
        for n in (".claude/settings.json", ".ssh/id"):
            open(os.path.join(home, n), "w").close()
        env = dict(os.environ, HOME=home)
        env.pop("DBUS_SESSION_BUS_ADDRESS", None)
        env["XDG_STATE_HOME"] = os.path.join(home, "state")
        for root in (main, tree):
            with self.subTest(root=root):
                r = subprocess.run(["bash", os.path.join(root, "unattended", "start.sh"), root, home, os.path.join(main, ".git")],
                                   env=env, capture_output=True, text=True, timeout=60)
                self.assertEqual(r.stdout.splitlines(), [
                    "new.txt True", "AGENTS.md False", ".claude/settings.json False", "unattended/run.py False",
                    "unattended/state/x True", "unattended/start.sh False", "hooks False",
                    "home False settings False session True", "ssh False", "commit True"], r.stderr)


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
