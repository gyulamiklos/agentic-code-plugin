#!/usr/bin/env python3
"""Unattended-run dispatcher: runs tasks/*.md one by one, each in a fresh headless agent session.

It thinks nothing and spends no tokens. A task is done only when its session creates
state/<id>.done; the exit code does not count. A usage limit is never counted as an attempt:
the reset time goes to state/resume-after and no session starts before it. With "runners" in
config.json (Claude Code and Antigravity, in order of preference) a limit only sets that runner
aside: the same task goes on with the next one, and the run waits when none is left. Runs in
parallel (each in its own worktree) see each other through the folder SHARED and take different quotas.

Usage (from anywhere):
  python3 unattended/run.py start      the loop in the background, through start.sh if there is one
  python3 unattended/run.py run        one pass: run every runnable task, stop at a limit
  python3 unattended/run.py loop       repeat passes, sleeping until the reset, until nothing is left
  python3 unattended/run.py plan       show the order and what is runnable now; starts nothing
  python3 unattended/run.py self-test  check the limit pattern, the reset parser, every runner and its flags
  python3 unattended/run.py status     rewrite and print STATUS.md
  python3 unattended/run.py usage      show which quota is free, limited or used, and what this run takes next
  python3 unattended/run.py usage reset  forget the shared limits and dead runs
  python3 unattended/run.py pause | resume | approve <id> | retry <id>

python3 standard library only; macOS and Linux.
"""
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time

# the real path: started through a symlink, agy takes the project's own files for files outside its workspace
HERE = os.path.dirname(os.path.realpath(__file__))
TASKS = os.path.join(HERE, "tasks")
STATE = os.path.join(HERE, "state")
LOGS = os.path.join(HERE, "log")
NOTES = os.path.join(HERE, "notes")
SHARED = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "agentic-code", "usage")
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
    "runners": [],
    "on_finish": "",
}
AGY_MODES = {"auto": ["--mode", "auto"], "acceptEdits": ["--mode", "accept-edits"],
             "bypassPermissions": ["--dangerously-skip-permissions"]}

# Broad on purpose: a limit taken for a failure burns three attempts in seconds.
LIMIT_RE = re.compile(
    r"hit your [\w -]*limit|usage limit|limit reached|rate.?limit|resets? (at )?\d|overloaded|\b529\b"
    r"|quota (reached|exhausted)|exhausted your|RESOURCE_EXHAUSTED",
    re.I)
RESET_RE = re.compile(r"resets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?(?:\s*\(([\w/+-]+)\))?", re.I)
LIMIT_SAMPLES = [
    "You've hit your 5-hour limit \u00b7 resets 3:50am (Europe/London)",
    "Claude usage limit reached. Your limit will reset at 5pm (America/New_York).",
    "API Error: 529 {\"type\":\"overloaded_error\"}",
    "API Error: 429 rate_limit_error",
    "You have exhausted your quota on this model.",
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
    cfg["workdir"] = os.path.realpath(os.path.join(HERE, cfg["workdir"]))
    cfg["runners"] = runners(cfg)
    return cfg


def runners(cfg):
    """The configured runners with defaults filled in. Without a list: one nameless claude from the top-level keys."""
    claude = {"cli": "claude", "bin": cfg["claude_bin"], "model": cfg["model"], "extra_args": cfg["extra_args"]}
    agy = {"cli": "agy", "bin": "agy", "model": "", "extra_args": []}
    out = []
    for r in cfg["runners"] or [{"name": "", "cli": "claude"}]:
        if r.get("cli") not in ("claude", "agy"):
            sys.exit("config.json: a runner's cli is claude or agy, not %r" % r.get("cli"))
        if cfg["runners"] and not re.match(r"[\w-]+$", r.get("name", "")):
            sys.exit("config.json: every runner needs a name of letters, digits and -")
        if r["cli"] == "agy" and not r.get("model"):
            sys.exit("config.json: runner %s needs a model (see `agy models`)" % r["name"])
        base = dict(claude if r["cli"] == "claude" else agy, permission_mode=cfg["permission_mode"])
        base.update(r)
        out.append(base)
    if len(set(r["name"] for r in out)) < len(out):
        sys.exit("config.json: two runners have the same name")
    return out


def label(runner):
    return runner["name"] or runner["cli"]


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
            if not isinstance(obj, dict):
                continue
            if obj.get("event") == "result" and isinstance(obj.get("result"), dict):  # agy
                res = obj["result"]
                return {"is_error": res.get("status") != "SUCCESS", "result": res.get("error") or res.get("response", ""),
                        "denied": sorted(set(str(d.get("action")) for d in res.get("denied_actions") or []))}
            if obj.get("type") == "result" or "is_error" in obj:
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


def agy_quota(runner):
    """[(fraction left, reset time or None)] for the runner's model group; [] if it cannot be read."""
    group = pool(runner).split(":")[1] + "-"
    try:
        out = subprocess.run([runner["bin"], "usage", "--json"], stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, timeout=60).stdout
        buckets = [b for g in json.loads(out)["command"]["data"]["groups"] for b in g["buckets"]]
        when = lambda t: dt.datetime.fromisoformat(t.replace("Z", "+00:00")).astimezone() if t else None
        return [(b["remaining_fraction"], when(b.get("reset_time"))) for b in buckets
                if b["id"].startswith(group) and "remaining_fraction" in b]
    except Exception:
        return []


def limit_reset(runner, output, timed_out, cfg):
    """(when the runner may be used again, whether that is the real reset time), or (None, False) if
    this session did not stop on a limit."""
    later = now() + dt.timedelta(minutes=cfg["limit_wait_min"])
    if runner["cli"] == "agy":
        empty = [reset for left, reset in agy_quota(runner) if left < 0.01]
        if empty:
            known = [t for t in empty if t]
            return (max(known), True) if known else (later, False)
    if timed_out or not stopped_on_limit(output):
        return None, False
    res = final_result(output)
    reset = parse_reset(str(res.get("result", "")) if res else "\n".join(output.splitlines()[-15:]))
    return (reset, True) if reset else (later, False)


MARGIN = dt.timedelta(minutes=2)  # start a little after the reset


def resume_file(runner):
    return "resume-after" + ("." + runner["name"] if runner["name"] else "")


def set_aside(runner, when):
    touch(resume_file(runner), (when + MARGIN).isoformat())


def local_until(runner):
    return future(read(resume_file(runner)))


def future(text):
    """The ISO time in text if it is still ahead, otherwise None."""
    try:
        t = dt.datetime.fromisoformat(text)
        return t if t > now() else None
    except (TypeError, ValueError):
        return None


def aside_until(runner):
    """The moment before which the runner must not start, or None if it is free."""
    times = [local_until(runner), shared(lambda: future(limits().get(limit_key(runner))))]
    return max([t for t in times if t], default=None)


def resume_after(cfg):
    """None if a runner is free, otherwise the moment the first one is."""
    times = [aside_until(r) for r in cfg["runners"]]
    return None if None in times else min(times)


# ---------- usage shared by the runs on this machine ----------
#
# SHARED/runs/<id>.json   one per live run; the run holds a flock on it, so the system frees it however it dies
# SHARED/limits.json      {quota[@claude model]: reset time}; removed when no run is alive
# Everything below except shared() itself is called through shared(), which holds SHARED/lock.

POOLS = ("claude", "agy:3p", "agy:gemini")
entry = None         # this run's open and locked file in SHARED/runs
shared_broken = False


def pool(runner):
    """The quota the runner draws on."""
    if runner["cli"] == "claude":
        return "claude"
    return "agy:gemini" if runner["model"].startswith("gemini") else "agy:3p"


def limit_key(runner):
    # a claude limit can belong to one model; an agy limit covers its whole group
    return pool(runner) + ("@" + runner["model"] if runner["cli"] == "claude" and runner["model"] else "")


def shared(fn, default=None):
    """fn() under the shared lock. The shared state must never stop a run: on an error, one warning and default."""
    global shared_broken
    if shared_broken:
        return default
    try:
        os.makedirs(SHARED, mode=0o700, exist_ok=True)
        os.makedirs(os.path.join(SHARED, "runs"), exist_ok=True)
        with open(os.path.join(SHARED, "lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            return fn()
    except OSError as e:
        shared_broken = True
        warn("shared usage not available, going on without it: %s" % e)
        return default


def load(file):
    """The JSON object in file; {} if it is missing or damaged."""
    try:
        with open(file) as f:
            obj = json.load(f)
        return obj if isinstance(obj, dict) else {}
    except (FileNotFoundError, ValueError):
        return {}


def limits():
    return {k: v for k, v in load(os.path.join(SHARED, "limits.json")).items() if future(v)}


def save_limits(new):
    file = os.path.join(SHARED, "limits.json")
    if new:
        with open(file + ".tmp", "w") as f:
            json.dump(new, f)
        os.replace(file + ".tmp", file)
    elif os.path.exists(file):
        os.remove(file)


def own_file():
    return os.path.join(SHARED, "runs", hashlib.sha256(HERE.encode()).hexdigest()[:12] + ".json")


def other_runs():
    """The entries of the other live runs. Removes dead ones, expired limits, and all limits if nobody is alive."""
    found, alive = [], False
    for name in sorted(os.listdir(os.path.join(SHARED, "runs"))):
        file = os.path.join(SHARED, "runs", name)
        with open(file) as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                os.remove(file)
                continue
            except BlockingIOError:
                alive = True
        if file != own_file():
            found.append(load(file))
    save_limits(limits() if alive else {})
    return found


def write_entry(cfg, tid="", runner=None):
    entry.seek(0)
    entry.truncate()
    json.dump({"dir": cfg["workdir"], "branch": cfg["branch"], "task": tid,
               "pool": pool(runner) if runner else "", "since": now().isoformat()}, entry)
    entry.flush()


def enter(cfg):
    global entry
    other_runs()  # first, so that what a crashed run left behind is gone
    f = open(own_file(), "w")
    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    entry = f
    write_entry(cfg)


def leave():
    global entry
    if entry:
        entry.close()
        entry = None
    other_runs()


def release(cfg):
    if entry:
        shared(lambda: write_entry(cfg))


def pick_runner(cfg, tid=None):
    """The runner for the next task: not limited, and on the quota the fewest other runs use; the earlier
    one in the list on a tie. With a task id, reserves it in the same step. None if all are limited."""
    free = [r for r in cfg["runners"] if not local_until(r)]

    def choose():
        used = [r.get("pool") for r in other_runs()]
        known = limits()
        runner = min([r for r in free if limit_key(r) not in known], key=lambda r: used.count(pool(r)), default=None)
        if tid and runner and entry:
            write_entry(cfg, tid, runner)
        return runner
    return shared(choose, free[0] if free else None)


def share_limit(runner, when):
    save_limits(dict(limits(), **{limit_key(runner): (when + MARGIN).isoformat()}))


def forget_limits(keys):
    save_limits({k: v for k, v in limits().items() if k not in keys})


# ---------- status ----------

def account(cfg):
    claude = next((r for r in cfg["runners"] if r["cli"] == "claude"), None)
    if not claude:
        return "Antigravity only"
    try:
        out = subprocess.run([claude["bin"], "auth", "status"], capture_output=True, text=True, timeout=30).stdout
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
    line = (final_result(line) or {}).get("result", line)
    return str(line).replace("|", "/").replace("\n", " ")[:120]


TAG_RE = re.compile(r"[*`]*\[(ask|fyi)\][*`]*:?\s*", re.I)
NOTE_PARTS = ("shortcuts", "done", "results", "result", "check", "checks", "checked", "left open", "open", "to look at", "notes")


def heading(line):
    """(level, name, rest) if the line opens a part of a note, else None. A bold name is level 7, a plain
    "Name:" counts only for the parts we know; a bold name with text after it too, or it may be emphasis."""
    m = re.match(r"\s*(#{1,6})\s+(.*)", line)
    if m:
        level, name, rest = len(m.group(1)), m.group(2), ""
    else:
        m = re.match(r"\s*(?:[-*]\s+)?\*\*([^*]+)\*\*(.*)", line) or re.match(r"()([A-Za-z ]+):\s*$", line)
        if not m:
            return None
        level, name, rest = 7, m.group(1) or m.group(2), m.group(2) if m.group(1) else ""
    name = re.sub(r"^[\d.)\s]+|[*:.\s]+$", "", name).lower()
    known = name in NOTE_PARTS or re.match(r"decisions( made)?$", name)
    rest = rest.lstrip(": ")
    return (level, name, rest) if level < 7 or known or (m.group(1) and not rest) else None


def read_decisions(text):
    """(the [ask] items, the number of [fyi] items, whether the note says anything about decisions).
    A tagged item counts wherever it stands. In the "Decisions" part an item without a tag is an [ask]:
    showing one too many is cheaper than hiding one."""
    items, found = [], False
    part = None    # the level of the "Decisions" heading while inside it
    indent = None  # of the item the next lines may continue
    blank = False  # after an empty line only a deeper line continues it
    for line in text.expandtabs(4).splitlines():
        if not line.strip():
            blank = True
            continue
        if line.strip().startswith("```"):
            continue
        after_blank, blank = blank, False
        bullet = re.match(r"\s*(?:[-*]|\d+[.)])\s+", line)
        col = len(line) - len(line.lstrip())
        body = line[bullet.end():] if bullet else line.strip()
        lead = re.match(r"\*\*([^*]+)\*\*:?\s*(?=[*`]*\[(?:ask|fyi)\])", body, re.I)
        tag = TAG_RE.match(body, lead.end() if lead else 0)
        if tag:
            name = lead.group(1).rstrip(": ") + ": " if lead else ""
            if name.lower().startswith("decisions"):
                name, part = "", 7
            items.append([tag.group(1).lower(), name + body[tag.end():].strip()])
            found, indent = True, col
            continue
        head = heading(line)
        if head:
            level, name, rest = head
            indent = None
            if name.startswith("decisions"):
                part, found = level, True
                if rest:
                    items.append(["", rest.strip()])
                    indent = col
            elif part is not None and (level <= part or name in NOTE_PARTS):
                part = None
            continue
        if indent is not None and (col > indent or not (bullet or after_blank)):
            items[-1][1] += " " + body.strip()
        elif part is not None:
            items.append(["", body.strip()])
            indent = col
        else:
            indent = None
    items = [(t, i) for t, i in items if not re.match(r"none( needed| made| in this task)?\.?$", i, re.I)]
    return [i for t, i in items if t != "fyi"], len([t for t, _ in items if t == "fyi"]), found


def decision_lines(rows):
    asks, fyi, missing = [], 0, []
    for tid, _, st in rows:
        file = os.path.join(NOTES, tid + ".md")
        try:
            with open(file, encoding="utf-8", errors="replace") as f:
                mine, n, found = read_decisions(f.read())
        except OSError:
            mine, n, found = [], 0, False
        asks += ["%s: %s" % (tid, a) for a in mine]
        fyi += n
        if not found and (st == "done" or os.path.exists(file)):
            missing.append(tid)
    lines = ["", "## For you to decide", ""]
    lines += ["%d. %s" % (i, a) for i, a in enumerate(asks, 1)] or ["Nothing."]
    lines += ["", "Internal choices made without you: %d ([fyi] in unattended/notes/)." % fyi]
    if missing:
        lines.append("No \"Decisions\" part in the note of: %s." % ", ".join(missing))
    return lines


def write_status(cfg, note=""):
    rows = table()
    ra = resume_after(cfg)
    others = shared(other_runs, [])
    free = []
    for r in cfg["runners"]:
        t = aside_until(r)
        users = [str(o.get("dir")) for o in others if o.get("pool") == pool(r)]
        free.append("%s %s%s" % (label(r), "until " + t.strftime("%Y-%m-%d %H:%M") if t else "free",
                                 " (used by %s)" % ", ".join(users) if users else ""))
    lines = ["# Unattended run: status", "",
             "Updated %s by run.py. %s" % (now().strftime("%Y-%m-%d %H:%M"), note), "",
             "- Account: %s" % read("account", "unknown"),
             "- Branch: %s" % (cfg["branch"] or "(not set)"),
             "- Paused: %s" % ("yes (python3 unattended/run.py resume)" if exists("pause") else "no"),
             "- Next attempt not before: %s" % (ra.strftime("%Y-%m-%d %H:%M") if ra else "now"),
             "- Runners: %s" % ", ".join(free),
             "- Finished: %s" % ("yes" if exists("finished") else "no"),
             "- Warnings: %s" % (read("warnings").replace("\n", "; ") or "none"),
             "", "| Task | State | Attempts | Last runner | Last log line |", "|---|---|---|---|---|"]
    for tid, _, st in rows:
        lines.append("| %s | %s | %s | %s | %s |" % (tid, st, read(tid + ".attempts", "0"), read(tid + ".runner"),
                                                   last_line(tid) if st != "done" else ""))
    lines += decision_lines(rows)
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


def command(runner):
    # stream-json keeps the whole session in the log (the record a reviewer reads); its last line is the result
    if runner["cli"] == "agy":
        # the prompt comes from stdin without -p; --no-server keeps the session's processes in our group
        return [runner["bin"], "--no-server", "--output-format", "stream-json"] + \
            AGY_MODES.get(runner["permission_mode"], ["--mode", runner["permission_mode"]]) + \
            ["--model", runner["model"]] + list(runner["extra_args"])
    cmd = [runner["bin"], "-p", "--output-format", "stream-json", "--verbose",
           "--permission-mode", runner["permission_mode"]]
    if runner["permission_mode"] == "auto":
        cmd += ["--permission-prompts", "none"]
    if runner["model"]:
        cmd += ["--model", runner["model"]]
    return cmd + list(runner["extra_args"])


def kill_group(pid, sig):
    try:
        os.killpg(pid, sig)
    except (ProcessLookupError, PermissionError):
        pass


def run_task(cfg, runner, tid, text):
    """Returns (output, exit code, timed_out). Raises OSError if the runner cannot be started."""
    with open(os.path.join(HERE, "PREAMBLE.md")) as f:
        prompt = "%s\n\n---\n\nTask id: %s\n\n%s" % (f.read(), tid, text)
    os.makedirs(LOGS, exist_ok=True)
    log = os.path.join(LOGS, "%s-%s.log" % (tid, now().strftime("%Y%m%d-%H%M%S")))
    env = dict(os.environ, CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS="0", PWD=cfg["workdir"])
    timed_out = False
    with open(log, "w") as out:
        p = subprocess.Popen(command(runner), cwd=cfg["workdir"], stdin=subprocess.PIPE, stdout=out,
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
        finally:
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


MAX_LIMITS_IN_A_ROW = 6  # per runner; a task that is put off this often is failing in a way we misread
FAST_FAILS_TO_STOP = 3   # sessions in a row that end within a minute unfinished: auth or setup is broken


def clear_resume_files():
    for n in os.listdir(STATE):
        if n.startswith("resume-after"):
            os.remove(path(n))


def put_off(cfg, tid, runner, when):
    """Sets the runner aside until when (None: limit_wait_min) without counting an attempt. False if the
    task was put off too often in a row; then it is a failure."""
    n = int(read(tid + ".limits", "0"))
    if n >= MAX_LIMITS_IN_A_ROW * len(cfg["runners"]):
        return False
    touch(tid + ".limits", str(n + 1))
    set_aside(runner, when or now() + dt.timedelta(minutes=cfg["limit_wait_min"]))
    return True


def one_pass(cfg):
    """Returns limit, paused, finished, stuck, empty, broken or blocked-branch."""
    fast_fails = 0
    while True:
        if exists("pause"):
            write_status(cfg, "Paused.")
            return "paused"
        if resume_after(cfg):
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
                    clear_resume_files()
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
        runner = pick_runner(cfg, tid)
        if not runner:
            continue
        touch(tid + ".runner", label(runner))
        say("start %s on %s" % (tid, label(runner)))
        write_status(cfg, "Running %s on %s." % (tid, label(runner)))
        before = markers()
        started = time.time()
        try:
            output, rc, timed_out = run_task(cfg, runner, tid, text)
        except OSError as e:
            if len(cfg["runners"]) > 1 and put_off(cfg, tid, runner, None):
                warn("%s set aside: cannot start %s (%s)" % (label(runner), runner["bin"], e))
                continue
            say("cannot start %s: %s" % (runner["bin"], e))
            write_status(cfg, "NOT RUNNING: cannot start %s (%s)." % (runner["bin"], e))
            return "broken"
        finally:
            release(cfg)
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
        when, known = limit_reset(runner, output, timed_out, cfg)
        if when and put_off(cfg, tid, runner, when):
            if known:
                shared(lambda: share_limit(runner, when))
            say("limit on %s during %s (rc %s); not used before %s" % (label(runner), tid, rc, read(resume_file(runner))))
            continue
        res = final_result(output)
        denied = ", ".join((res or {}).get("denied") or [])
        if denied:  # agy ends the session there and still reports success; a retry would meet the same denial
            warn("%s denied %s to %s; see permission_mode" % (label(runner), denied, tid))
            if len(cfg["runners"]) > 1 and put_off(cfg, tid, runner, None):
                continue
        errored = rc != 0 or res is None or res.get("is_error") is True or bool(denied)
        fast = errored and time.time() - started < 60
        if fast and len(cfg["runners"]) > 1 and put_off(cfg, tid, runner, None):
            warn("%s set aside: %s failed on it within a minute; check its log (login, flags, setup)" % (label(runner), tid))
            continue
        if len(cfg["runners"]) == 1 and exists(tid + ".limits"):
            os.remove(path(tid + ".limits"))
        n = int(read(tid + ".attempts", "0")) + 1
        touch(tid + ".attempts", str(n))
        say("failed %s (rc %s%s), attempt %d" % (tid, rc, ", timeout" if timed_out else "", n))
        if n >= cfg["max_attempts"]:
            touch(tid + ".failed", tail)
            say("giving up on " + tid)
        fast_fails = fast_fails + 1 if fast else 0
        if fast_fails >= FAST_FAILS_TO_STOP:
            write_status(cfg, "STOPPED: %d sessions in a row failed within a minute; "
                              "check the last log (login, flags, permissions, setup)." % fast_fails)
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


def registered(cfg, command):
    """Runs command(cfg) visible to the other runs; nothing of it stays in the shared state afterwards."""
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    shared(lambda: enter(cfg))
    try:
        return command(cfg)
    except SystemExit:
        say("stopped by SIGTERM")
        write_status(cfg, "STOPPED by a signal; start it again to go on.")
        raise
    finally:
        shared(leave)


def cmd_usage(cfg, arg):
    if arg == "reset":
        shared(lambda: save_limits({}))
        for o in shared(other_runs, []):
            print("still running: %s" % o.get("dir"))
        print("reset")
        return 0
    # other_runs() first: it removes this run's own entry too if that is dead
    others, own, known = shared(lambda: (other_runs(), load(own_file()), limits()), ([], {}, {}))
    everyone = others + ([dict(own, dir="this run")] if own else [])
    for p in POOLS:
        limited = ["limited until %s%s" % (future(v).strftime("%Y-%m-%d %H:%M"), " for " + k.split("@")[1] if "@" in k else "")
                   for k, v in sorted(known.items()) if k.split("@")[0] == p]
        users = ["used by %s (%s)" % (o.get("dir"), o.get("task")) for o in everyone if o.get("pool") == p]
        print("%s: %s" % (p, ", ".join((limited or ["free"]) + users)))
    runner = pick_runner(cfg)
    ra = resume_after(cfg)
    print("this run starts its next task on: %s" % label(runner) if runner else
          "this run would wait until %s" % (ra.strftime("%Y-%m-%d %H:%M") if ra else "a limit resets"))
    return 0


def running():
    with open(path(".lock"), "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return False
        except OSError:
            return True


def awake():
    """The command prefix that keeps the machine from sleeping, if there is one that works."""
    for cmd in (["caffeinate", "-i"], ["systemd-inhibit", "--what=idle:sleep", "--why=unattended run"]):
        if shutil.which(cmd[0]) and subprocess.run(cmd + ["true"], capture_output=True).returncode == 0:
            return cmd
    return []


def cmd_start(cfg):
    """The loop in a session of its own: started with `nohup ... &` it dies with a coding agent's shell."""
    if running():
        print("already running")
        return 0
    script, out = os.path.join(HERE, "start.sh"), os.path.join(LOGS, "loop.out")
    loop = ["bash", script, "loop"] if os.path.exists(script) else [sys.executable, "-u", os.path.join(HERE, "run.py"), "loop"]
    with open(out, "w") as f:
        p = subprocess.Popen(awake() + loop, cwd=cfg["workdir"], stdin=subprocess.DEVNULL, stdout=f,
                             stderr=subprocess.STDOUT, start_new_session=True)
    try:
        rc = p.wait(4)
    except subprocess.TimeoutExpired:
        print("started; check it once more after this shell has closed: python3 unattended/run.py status")
        return 0
    with open(out) as f:
        print("ended at once (exit code %d): %s" % (rc, f.read().strip()))
    return rc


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
        ra = resume_after(cfg)
        wait = max(60, (ra - now()).total_seconds()) if ra else 60
        time.sleep(min(wait, 3600))


def cmd_plan(cfg):
    problem = branch_problem(cfg)
    print("workdir: %s\nbranch: %s" % (cfg["workdir"], problem or "ok, " + cfg["branch"]))
    for runner in cfg["runners"]:
        print("runner %s: %s" % (label(runner), " ".join(command(runner))))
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


def output_of(*cmd):
    r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
    return r.stdout + r.stderr


def runner_problems(runner):
    agy, mode = runner["cli"] == "agy", runner["permission_mode"]
    if mode == "bypassPermissions" and not os.environ.get("UNATTENDED_SANDBOX"):
        print("WARNING %s: bypassPermissions outside start.sh; only in a container or a VM" % label(runner))
    flags = ["--mode", "--output-format", "--no-server", "--model"] if agy else ["--permission-mode", "--output-format"]
    if mode == "auto" and not agy:
        flags.append("--permission-prompts")
    try:
        h = output_of(runner["bin"], "--help")
        problems = ["%s has no %s: update it" % (runner["cli"], f) for f in flags if f not in h]
        if agy:
            if mode == "acceptEdits":
                problems.append("agy denies every command in acceptEdits mode; use auto, or bypassPermissions in start.sh")
            if mode not in AGY_MODES:
                problems.append("agy has no permission mode %r" % mode)
            if runner["model"] not in output_of(runner["bin"], "models").split():
                problems.append("agy has no model %r (see `agy models`)" % runner["model"])
            left = [f for f, _ in agy_quota(runner)]
            if left:
                print("%s: %d%% of its quota left" % (label(runner), min(left) * 100))
            else:
                problems.append("`agy usage --json` shows no quota for this model (signed in?)")
        return problems
    except Exception as e:
        return ["cannot run %s: %s" % (runner["bin"], e)]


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
    for runner in cfg["runners"]:
        for problem in runner_problems(runner):
            print("FAIL %s: %s" % (label(runner), problem))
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
        return locked(lambda: registered(cfg, cmd_run))
    if cmd == "loop":
        return locked(lambda: registered(cfg, cmd_loop))
    if cmd == "start":
        return cmd_start(cfg)
    if cmd == "plan":
        return cmd_plan(cfg)
    if cmd == "self-test":
        return cmd_self_test(cfg)
    if cmd == "usage" and arg in ("", "reset"):
        return cmd_usage(cfg, arg)
    if cmd == "status":
        write_status(cfg, "" if running() else "The dispatcher is NOT running.")
        print(open(os.path.join(HERE, "STATUS.md")).read())
        return 0
    if cmd == "pause":
        touch("pause")
        return 0
    if cmd == "resume":
        clear_resume_files()
        for n in ("pause", "finished"):
            if exists(n):
                os.remove(path(n))
        shared(lambda: forget_limits([limit_key(r) for r in cfg["runners"]]))
        return 0
    if cmd in ("approve", "retry") and arg:
        if cmd == "approve":
            touch(arg + ".approved")
        else:
            for n in (".failed", ".attempts", ".limits"):
                if exists(arg + n):
                    os.remove(path(arg + n))
            if exists("finished"):
                os.remove(path("finished"))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
