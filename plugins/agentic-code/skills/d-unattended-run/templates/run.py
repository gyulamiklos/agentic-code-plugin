#!/usr/bin/env python3
"""Unattended-run dispatcher: runs tasks/*.md one by one, each in a fresh headless Claude Code session.

It thinks nothing and spends no tokens. A task is done only when its session creates
state/<id>.done; the exit code does not count. A usage limit is never counted as an attempt:
the reset time goes to state/resume-after and no session starts before it.

Usage (from anywhere):
  python3 unattended/run.py run        one pass: run every runnable task, stop at a limit
  python3 unattended/run.py loop       repeat passes, sleeping until the reset, until nothing is left
  python3 unattended/run.py plan       show the order and what is runnable now; starts nothing
  python3 unattended/run.py self-test  check the limit pattern, the reset parser, claude and its flags
  python3 unattended/run.py status     rewrite and print STATUS.md
  python3 unattended/run.py pause | resume | approve <id> | retry <id>

python3 standard library only; macOS and Linux.
"""
import datetime as dt
import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TASKS = os.path.join(HERE, "tasks")
STATE = os.path.join(HERE, "state")
LOGS = os.path.join(HERE, "log")
DEFAULTS = {
    "workdir": "..",
    "branch": "",
    "permission_mode": "auto",
    "model": "",
    "task_timeout_min": 60,
    "max_attempts": 3,
    "limit_wait_min": 30,
    "claude_bin": "claude",
    "extra_args": [],
    "on_finish": "",
}

# Broad on purpose: a limit taken for a failure burns three attempts in seconds.
LIMIT_RE = re.compile(
    r"hit your [\w -]*limit|usage limit|limit reached|rate.?limit|resets? (at )?\d|overloaded|\b529\b",
    re.I)
RESET_RE = re.compile(r"resets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?(?:\s*\(([\w/+-]+)\))?", re.I)
LIMIT_SAMPLES = [
    "You've hit your 5-hour limit \u00b7 resets 3:50am (Europe/London)",
    "Claude usage limit reached. Your limit will reset at 5pm (America/New_York).",
    "API Error: 529 {\"type\":\"overloaded_error\"}",
    "API Error: 429 rate_limit_error",
]


def now():
    return dt.datetime.now().astimezone()


def path(*p):
    return os.path.join(STATE, *p)


def touch(name, text=""):
    with open(path(name), "w") as f:
        f.write(text)


def exists(name):
    return os.path.exists(path(name))


def read(name, default=""):
    try:
        with open(path(name)) as f:
            return f.read().strip()
    except OSError:
        return default


def config():
    cfg = dict(DEFAULTS)
    try:
        with open(os.path.join(HERE, "config.json")) as f:
            cfg.update(json.load(f))
    except FileNotFoundError:
        pass
    cfg["workdir"] = os.path.normpath(os.path.join(HERE, cfg["workdir"]))
    return cfg


def say(msg):
    os.makedirs(LOGS, exist_ok=True)
    with open(os.path.join(LOGS, "dispatcher.log"), "a") as f:
        f.write("%s %s\n" % (now().strftime("%Y-%m-%d %H:%M:%S"), msg))


# ---------- tasks ----------

def tasks():
    """[(id, header dict, text)] in file-name order. The header is a leading --- block of key: value lines."""
    out = []
    for name in sorted(os.listdir(TASKS)) if os.path.isdir(TASKS) else []:
        if not name.endswith(".md"):
            continue
        with open(os.path.join(TASKS, name)) as f:
            text = f.read()
        head = {}
        m = re.match(r"---\n(.*?)\n---\n", text, re.S)
        if m:
            for line in m.group(1).splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    head[k.strip().lower()] = v.strip()
        out.append((name[:-3], head, text))
    return out


def needs(head):
    return head.get("needs", "").replace(",", " ").split()


def wants_review(head):
    return head.get("review", "").lower() in ("true", "yes", "1")


def resolve(name, ids):
    """A need names a task by its id (the file name without .md) or by a unique prefix such as 03."""
    if name in ids:
        return name
    hits = [i for i in ids if i.startswith(name + "-")]
    return hits[0] if len(hits) == 1 else None


def table():
    """[(id, header, state)]. States: done, failed, runnable, waiting, waiting-review,
    blocked (a prerequisite failed or is blocked), blocked (cycle), blocked (unknown need X)."""
    ts = tasks()
    heads = {t[0]: t[1] for t in ts}
    memo = {}

    def state(tid, path):
        if tid in memo:
            return memo[tid]
        if tid in path:
            return "blocked (cycle)"
        if exists(tid + ".done"):
            result = "done"
        elif exists(tid + ".failed"):
            result = "failed"
        else:
            result, waiting = None, False
            for n in needs(heads[tid]):
                r = resolve(n, heads)
                if r is None:
                    result = "blocked (unknown need %s)" % n
                    break
                s = state(r, path | {tid})
                if s == "blocked (cycle)":
                    result = s
                    break
                if s == "failed" or s.startswith("blocked"):
                    result = "blocked"
                    break
                if s != "done":
                    waiting = True
            if result is None:
                if waiting:
                    result = "waiting"
                elif wants_review(heads[tid]) and not exists(tid + ".approved"):
                    result = "waiting-review"
                else:
                    result = "runnable"
        memo[tid] = result
        return result

    return [(tid, head, state(tid, frozenset())) for tid, head, _ in ts]


# ---------- limits ----------

def is_limit(text):
    return bool(LIMIT_RE.search(text))


def final_result(output):
    """The last line of the stream that is a JSON result object, or None."""
    for line in reversed(output.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if isinstance(obj, dict) and (obj.get("type") == "result" or "is_error" in obj):
                return obj
    return None


def stopped_on_limit(output):
    """True if the session stopped on a usage limit or an overload. With a JSON result, only an
    error whose message names a limit counts (token counts and task text do not); without one,
    the raw tail of the output decides."""
    res = final_result(output)
    if res is not None:
        return res.get("is_error") is True and is_limit(str(res.get("result", "")))
    return is_limit("\n".join([l for l in output.splitlines() if l.strip()][-15:]))


def parse_reset(text, ref=None):
    """The next moment after ref that matches "resets 3:50am (Europe/London)", or None."""
    m = RESET_RE.search(text)
    if not m:
        return None
    hour, minute, ampm, zone = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower(), m.group(4)
    if ampm == "pm" and hour < 12:
        hour += 12
    if ampm == "am" and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        return None
    ref = ref or now()
    tz = ref.tzinfo
    if zone:
        try:
            from zoneinfo import ZoneInfo
            tz = ZoneInfo(zone)
        except Exception:
            pass
    local = ref.astimezone(tz)
    t = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if t <= local:
        t += dt.timedelta(days=1)
    return t.astimezone(ref.tzinfo)


def resume_after():
    v = read("resume-after")
    if not v:
        return None
    try:
        return dt.datetime.fromisoformat(v)
    except ValueError:
        return None


# ---------- status ----------

def account(cfg):
    try:
        out = subprocess.run([cfg["claude_bin"], "auth", "status"], capture_output=True, text=True, timeout=30).stdout
        j = json.loads(out)
        return "%s (%s)" % (j.get("email") or j.get("account") or "logged in" if j.get("loggedIn") else "NOT logged in",
                            j.get("authMethod", "?"))
    except Exception:
        return "unknown"


def last_line(tid):
    logs = sorted(f for f in os.listdir(LOGS) if f.startswith(tid + "-")) if os.path.isdir(LOGS) else []
    if not logs:
        return ""
    with open(os.path.join(LOGS, logs[-1]), errors="replace") as f:
        lines = [l.strip() for l in f if l.strip()]
    line = lines[-1] if lines else ""
    try:
        line = json.loads(line).get("result", line)
    except Exception:
        pass
    return str(line).replace("|", "/").replace("\n", " ")[:120]


def write_status(cfg, note=""):
    rows = table()
    ra = resume_after()
    lines = ["# Unattended run: status", "",
             "Updated %s by run.py. %s" % (now().strftime("%Y-%m-%d %H:%M"), note), "",
             "- Account: %s" % read("account", "unknown"),
             "- Branch: %s" % (cfg["branch"] or "(not set)"),
             "- Paused: %s" % ("yes (python3 unattended/run.py resume)" if exists("pause") else "no"),
             "- Next attempt not before: %s" % (ra.strftime("%Y-%m-%d %H:%M") if ra and ra > now() else "now"),
             "- Finished: %s" % ("yes" if exists("finished") else "no"),
             "- Warnings: %s" % (read("warnings").replace("\n", "; ") or "none"),
             "", "| Task | State | Attempts | Last log line |", "|---|---|---|---|"]
    for tid, _, st in rows:
        lines.append("| %s | %s | %s | %s |" % (tid, st, read(tid + ".attempts", "0"),
                                              last_line(tid) if st != "done" else ""))
    lines += ["", "Pause: `python3 unattended/run.py pause`. Resume: `python3 unattended/run.py resume`, then "
              "`python3 unattended/run.py loop` (or wait for the next cron tick). Approve a review point: "
              "`python3 unattended/run.py approve <id>`. Retry a failed task: `python3 unattended/run.py retry <id>`.", ""]
    with open(os.path.join(HERE, "STATUS.md"), "w") as f:
        f.write("\n".join(lines))
    return rows


# ---------- running ----------

def current_branch(cfg):
    r = subprocess.run(["git", "-C", cfg["workdir"], "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True)
    return r.stdout.strip()


def default_branch(cfg):
    r = subprocess.run(["git", "-C", cfg["workdir"], "symbolic-ref", "--short", "refs/remotes/origin/HEAD"],
                       capture_output=True, text=True)
    return r.stdout.strip().split("/", 1)[-1] if r.returncode == 0 else ""


def branch_problem(cfg):
    cur = current_branch(cfg)
    if not cfg["branch"]:
        return "config.json sets no branch"
    if cur != cfg["branch"]:
        return "on branch %r, config.json expects %r" % (cur, cfg["branch"])
    if cur in ("main", "master", default_branch(cfg)):
        return "refusing to run on the default branch %r" % cur
    return ""


def command(cfg):
    # stream-json keeps the whole session in the log (the record a reviewer reads); its last line is the result
    cmd = [cfg["claude_bin"], "-p", "--output-format", "stream-json", "--verbose",
           "--permission-mode", cfg["permission_mode"]]
    if cfg["permission_mode"] == "auto":
        cmd += ["--permission-prompts", "none"]
    if cfg["model"]:
        cmd += ["--model", cfg["model"]]
    return cmd + list(cfg["extra_args"])


def kill_group(pid, sig):
    try:
        os.killpg(pid, sig)
    except (ProcessLookupError, PermissionError):
        pass


def run_task(cfg, tid, text):
    """Returns (output, exit code, timed_out). Raises OSError if claude cannot be started."""
    with open(os.path.join(HERE, "PREAMBLE.md")) as f:
        prompt = "%s\n\n---\n\nTask id: %s\n\n%s" % (f.read(), tid, text)
    os.makedirs(LOGS, exist_ok=True)
    log = os.path.join(LOGS, "%s-%s.log" % (tid, now().strftime("%Y%m%d-%H%M%S")))
    env = dict(os.environ, CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS="0")
    timed_out = False
    with open(log, "w") as out:
        p = subprocess.Popen(command(cfg), cwd=cfg["workdir"], stdin=subprocess.PIPE, stdout=out,
                             stderr=subprocess.STDOUT, text=True, env=env, start_new_session=True)
        try:
            p.communicate(prompt, timeout=cfg["task_timeout_min"] * 60)
        except subprocess.TimeoutExpired:
            timed_out = True
            kill_group(p.pid, signal.SIGINT)  # ends the turn cleanly; SIGTERM would leave it half done
            try:
                p.wait(60)
            except subprocess.TimeoutExpired:
                pass
        # whatever the session started (shells, dev servers) must not keep changing the tree
        kill_group(p.pid, signal.SIGKILL)
        p.wait()
    with open(log, errors="replace") as f:
        output = f.read()
    return output, p.returncode, timed_out


def markers():
    return set(f for f in os.listdir(STATE) if f.endswith((".done", ".approved")))


def warn(msg):
    say("WARNING " + msg)
    with open(path("warnings"), "a") as f:
        f.write("%s %s\n" % (now().strftime("%Y-%m-%d %H:%M"), msg))


MAX_LIMITS_IN_A_ROW = 6  # a task that "hits a limit" this often is failing in a way the pattern misreads
FAST_FAILS_TO_STOP = 3   # sessions in a row that end within a minute unfinished: auth or setup is broken


def one_pass(cfg):
    """Returns limit, paused, finished, stuck, empty, broken or blocked-branch."""
    fast_fails = 0
    while True:
        if exists("pause"):
            write_status(cfg, "Paused.")
            return "paused"
        ra = resume_after()
        if ra and ra > now():
            write_status(cfg, "Waiting for the usage limit to reset.")
            return "limit"
        problem = branch_problem(cfg)
        if problem:
            say("not starting: " + problem)
            write_status(cfg, "NOT RUNNING: %s." % problem)
            return "blocked-branch"
        rows = table()
        if not rows:
            write_status(cfg, "NOT RUNNING: no tasks in unattended/tasks/.")
            return "empty"
        nxt = next((r for r in rows if r[2] == "runnable"), None)
        if not nxt:
            if all(st in ("done", "failed") or st.startswith("blocked") for _, _, st in rows):
                if not exists("finished"):
                    touch("finished", now().isoformat())
                    say("all tasks finished")
                    write_status(cfg, "All tasks finished.")
                    if cfg["on_finish"]:
                        say("on_finish: " + cfg["on_finish"])
                        subprocess.run(cfg["on_finish"], shell=True, cwd=cfg["workdir"])
                write_status(cfg, "All tasks finished.")
                return "finished"
            write_status(cfg, "Nothing runnable: waiting for a review point or a dependency.")
            return "stuck"
        tid, _, _ = nxt
        text = next(t[2] for t in tasks() if t[0] == tid)
        say("start " + tid)
        write_status(cfg, "Running %s." % tid)
        before = markers()
        started = time.time()
        try:
            output, rc, timed_out = run_task(cfg, tid, text)
        except OSError as e:
            say("cannot start claude: %s" % e)
            write_status(cfg, "NOT RUNNING: cannot start %s (%s)." % (cfg["claude_bin"], e))
            return "broken"
        for m in sorted(markers() - before - {tid + ".done"}):
            os.remove(path(m))  # only the user approves, and a session marks only its own task done
            warn("%s created %s; removed it" % (tid, m))
        if exists(tid + ".done"):
            say("done %s (rc %s)" % (tid, rc))
            for n in (".limits",):
                if exists(tid + n):
                    os.remove(path(tid + n))
            fast_fails = 0
            continue
        tail = "\n".join(output.splitlines()[-15:])
        limits = int(read(tid + ".limits", "0"))
        if not timed_out and stopped_on_limit(output) and limits < MAX_LIMITS_IN_A_ROW:
            touch(tid + ".limits", str(limits + 1))
            res = final_result(output)
            when = parse_reset(str(res.get("result", "")) if res else tail) or \
                now() + dt.timedelta(minutes=cfg["limit_wait_min"])
            when += dt.timedelta(minutes=2)
            touch("resume-after", when.isoformat())
            say("limit during %s (rc %s); next attempt after %s" % (tid, rc, when.strftime("%Y-%m-%d %H:%M")))
            write_status(cfg, "Usage limit during %s." % tid)
            return "limit"
        if exists(tid + ".limits"):
            os.remove(path(tid + ".limits"))
        n = int(read(tid + ".attempts", "0")) + 1
        touch(tid + ".attempts", str(n))
        say("failed %s (rc %s%s), attempt %d" % (tid, rc, ", timeout" if timed_out else "", n))
        if n >= cfg["max_attempts"]:
            touch(tid + ".failed", tail)
            say("giving up on " + tid)
        res = final_result(output)
        errored = rc != 0 or res is None or res.get("is_error") is True
        fast_fails = fast_fails + 1 if errored and time.time() - started < 60 else 0
        if fast_fails >= FAST_FAILS_TO_STOP:
            write_status(cfg, "STOPPED: %d sessions in a row failed within a minute; "
                              "check the last log (login, flags, setup)." % fast_fails)
            return "broken"


def locked(fn):
    os.makedirs(STATE, exist_ok=True)
    lock = open(path(".lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("another run.py is running")
        return 0
    return fn()


def cmd_run(cfg):
    if exists("finished"):  # new tasks after a finished run need `resume` first, in run and loop alike
        print("finished")
        return 0
    touch("account", account(cfg))
    print(one_pass(cfg))
    return 0


def cmd_loop(cfg):
    if exists("finished"):
        print("finished")
        return 0
    touch("account", account(cfg))
    while True:
        result = one_pass(cfg)
        print(result, flush=True)
        if result != "limit":
            return 0 if result in ("finished", "paused") else 1
        wait = max(60, (resume_after() - now()).total_seconds()) if resume_after() else 60
        time.sleep(min(wait, 3600))


def cmd_plan(cfg):
    problem = branch_problem(cfg)
    print("workdir: %s\nbranch: %s\ncommand: %s" % (cfg["workdir"], problem or "ok, " + cfg["branch"], " ".join(command(cfg))))
    rows = table()
    if not rows:
        print("  no tasks in unattended/tasks/")
    for tid, head, st in rows:
        if "cycle" in st or "unknown" in st:
            problem = problem or "fix the needs: lines"
        extra = []
        if needs(head):
            extra.append("needs " + " ".join(needs(head)))
        if wants_review(head):
            extra.append("review point")
        print("  %-28s %-15s %s" % (tid, st, ", ".join(extra)))
    return 1 if problem or not rows else 0


def cmd_self_test(cfg):
    ok = True
    for s in LIMIT_SAMPLES:
        if not is_limit(s):
            print("FAIL limit pattern misses: " + s)
            ok = False
    for s in ("All tests pass.", "Task finished, 3 files changed."):
        if is_limit(s):
            print("FAIL limit pattern matches ordinary text: " + s)
            ok = False
    r = parse_reset(LIMIT_SAMPLES[0])
    print("reset of sample 1: %s" % (r.isoformat() if r else "NOT PARSED"))
    ok = ok and r is not None
    try:
        h = subprocess.run([cfg["claude_bin"], "--help"], capture_output=True, text=True, timeout=60).stdout
        for flag in ("--permission-mode", "--output-format") + (("--permission-prompts",) if cfg["permission_mode"] == "auto" else ()):
            if flag not in h:
                print("FAIL claude has no %s: update Claude Code" % flag)
                ok = False
    except Exception as e:
        print("FAIL cannot run %s: %s" % (cfg["claude_bin"], e))
        ok = False
    print("account: " + account(cfg))
    print("OK" if ok else "FAILED")
    return 0 if ok else 1


def main(argv):
    cfg = config()
    os.makedirs(STATE, exist_ok=True)
    os.makedirs(LOGS, exist_ok=True)  # the start command redirects into log/ before python runs
    cmd = argv[1] if len(argv) > 1 else "run"
    arg = argv[2] if len(argv) > 2 else ""
    if cmd == "run":
        return locked(lambda: cmd_run(cfg))
    if cmd == "loop":
        return locked(lambda: cmd_loop(cfg))
    if cmd == "plan":
        return cmd_plan(cfg)
    if cmd == "self-test":
        return cmd_self_test(cfg)
    if cmd == "status":
        write_status(cfg)
        print(open(os.path.join(HERE, "STATUS.md")).read())
        return 0
    if cmd == "pause":
        touch("pause")
        return 0
    if cmd == "resume":
        for n in ("pause", "resume-after", "finished"):
            if exists(n):
                os.remove(path(n))
        return 0
    if cmd in ("approve", "retry") and arg:
        if cmd == "approve":
            touch(arg + ".approved")
        else:
            for n in (".failed", ".attempts"):
                if exists(arg + n):
                    os.remove(path(arg + n))
            if exists("finished"):
                os.remove(path("finished"))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
