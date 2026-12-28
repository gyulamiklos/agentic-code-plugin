---
name: d-unattended-run
description: Plan and prepare an unattended run of up to about ten hours - overnight or while the user is away - as a queue of small tasks, each in a fresh headless Claude Code or Antigravity session started by a token-free dispatcher (unattended/run.py) that survives usage limits, can go on with another subscription when one runs out, respects task dependencies and review points, writes a status page, and never runs on the default branch. Covers sizing the queue to the usage window, permissions and isolation, a preamble that keeps an unwatched agent honest, the pre-flight check, the morning review, and a `quick` mode for when the user has no time to plan. Use when the user invokes /agentic-code:d-unattended-run, wants work to continue overnight or while away, or asks for a long autonomous or headless run. Not for exploratory or taste-dependent work without a spec.
argument-hint: "[quick] [spec path or goal]"
---

# Unattended run: a queue of small tasks, a dispatcher that does not think

One long session fills its context and loses the work at the first usage limit. So a long run is a **queue**: each task runs in a fresh headless session (`claude -p`, or `agy` as a second runner), hands its result on through files and git, and marks itself done. A small Python dispatcher (`templates/run.py`) starts the sessions; it spends no tokens. This skill plans the queue with the user, builds it, checks it, and later reviews what came out. It proposes; the run starts only after the user says yes.

The rules below come from a real overnight run (14 tasks queued, 5 finished, most of the night lost to limits) and from published guidance; the evidence is in `references/why.md`.

## 1. When it pays
- There is a spec (`c-spec`) or a list of tasks whose results can be checked by a command or a file. Each task fits in **30 to 40 minutes** of work.
- Not for exploratory work, design or taste decisions without a review point, anything that needs the user's answer midway, production access, or a change that needs a push to be tested.

- The spec's open questions are settled (`c-spec`). Where the result is a matter of taste (a screen, a style, a video), the user has approved a sample first; otherwise the run makes only the sample.
- The user has no time for any of this: `quick` mode (section 9).

## 2. Plan with the user
Ask, in one round, what you cannot read from the spec and the state file:
- The goal of the run and the time window (start, latest end). Which plan the account is on.
- Whether the run may go on with **another provider's subscription** when the first one hits its limit (section 8): which ones, in what order, with which models.
- What must not happen (paths that are read-only, services not to call, money not to spend).
- Where they want to look before the run goes on (a **review point**: before anything expensive or taste-dependent, such as a render, an engine or a visual style).

Then propose one table: task id, title, `needs`, review point, rough size, priority. Under it:
- **Capacity:** a five-hour usage window holds far less than it seems. In the measured run the first limit came after 42 minutes and two tasks; a window took about two or three heavy tasks with parallel subagents. Weekly limits apply too. Size the queue to that, put the most important tasks first, and say that the first run calibrates. Ten hours is two windows, not ten hours of work.
- **Dependencies:** every task that uses another's result says `needs:`, naming tasks by file name without `.md` or by their unique number (`needs: 03 04`). The dispatcher never starts a task whose prerequisite failed; it takes the next independent one. `plan` flags a cycle or an unknown name.
- Parallel subagents only where they clearly pay: they drain the window fastest.

Start building only after the user agrees to the table.

## 3. Build
In the project root, on a new branch `unattended/<YYYY-MM-DD>` (`q-git-workflow`):
- `unattended/run.py`, `unattended/PREAMBLE.md` from `templates/`; fill every `{{placeholder}}` in the preamble (the working folder as `pwd -P` prints it, without symlinks): the check command, the state and decisions files, read-only paths, the parallel-subagent limit (default 2), and the dispatcher rule ("If you fix it anyway, do it in a separate commit and put it first in your note", or "Do not fix it").
- `unattended/config.json`: `{"branch": "unattended/<date>", "permission_mode": "auto", "model": "", "task_timeout_min": 60, "max_attempts": 3, "limit_wait_min": 30, "extra_args": [], "runners": [], "on_finish": ""}`. `runners` stays empty for Claude Code alone; for more, see section 8. `on_finish` is a shell command run once when the queue is empty (for example a shutdown); empty unless the user asks.
- `unattended/tasks/<NN>-<slug>.md`, one per task, from `templates/task.md`. "Done when" must be checkable by a person later. Briefs for subagents go to `unattended/briefs/`, never `tasks/`: every file there runs as a task. Feedback the user gives between runs goes to `unattended/briefs/feedback-<date>.md`, and the remaining tasks refer to it.
- `.gitignore`: `unattended/state/`, `unattended/log/`, `unattended/partial/`, `unattended/STATUS.md`. The tasks, the preamble, the config and `unattended/notes/` are committed: they are the record of the run.
- In the state file, a short "Unattended run" line: the branch, how to pause (`python3 unattended/run.py pause`) and how to restart (`python3 unattended/run.py resume` then the start command).

## 4. Permissions and isolation
- Default: `--permission-mode auto --permission-prompts none` (the dispatcher adds both). A classifier checks every action, and anything that would ask is denied instead of waiting all night. Auto mode is a per-action check, not an isolation boundary.
- **An `agy` session ends at the first denied action**, usually with nothing done, and still reports success. `auto` lets it edit, run commands and commit inside the project, but the classifier may still refuse one; `acceptEdits` refuses every command. The dispatcher lists a denial under Warnings and moves the task to the next runner. For a run with `agy` that must get through the night, use the sandbox below with `"permission_mode": "bypassPermissions"` on the `agy` runners; `claude` stays on `auto`.
- Best: run it in a sandbox, as a non-root user. On Linux with bubblewrap copy `templates/start.sh` to `unattended/start.sh`: only the project, its git folder and the CLIs' runtime folders are writable; hooks, instructions, agent settings and the dispatcher are read-only; SSH keys, the GitHub login and the desktop session are hidden. It needs `xdg-dbus-proxy` for the `agy` login. The network stays open and the disk readable: for more, use a container or a VM. Only in one of these is `bypassPermissions` acceptable.
- A session that can write `.claude/`, `.mcp.json` or git hooks can plant something that runs without a sandbox next time. The preamble forbids it; after the run, check that `git diff` does not touch them.
- The dispatcher refuses to start on the default branch or on any branch other than `config.branch`. Nothing in the run pushes, opens a pull request or merges.

## 5. Keep it honest
An agent that believes nobody is watching cuts corners more often, and unprompted it rarely mentions the cheat. What reduces it, and what the preamble already says: the session is recorded and a person reviews it; the concrete cheats are named (deleting or weakening tests, special-casing code to fit a test, claiming done without running it); the note must list every shortcut; done means the task's "Done when" holds, otherwise no `.done` marker. Do not soften these lines. The transcript the dispatcher writes (`unattended/log/`, the full `stream-json` session) is the evidence. The session can reach it unless the run is in a container that does not mount that folder; the dispatcher also removes any `.approved` or foreign `.done` marker a session creates, and lists it under Warnings in `STATUS.md`.

## 6. Before the start (all of it, every time)
1. `python3 unattended/run.py self-test`: the limit pattern catches the real limit messages, the reset time parses, every runner has the flags, the model and a readable quota, and it prints which account will be used. With a sandbox run it inside: `bash unattended/start.sh self-test`. If a limit message of your Claude Code version looks different, add it to `LIMIT_SAMPLES` and `LIMIT_RE` and run the self-test again.
2. `python3 unattended/run.py plan`: the order, what is runnable, the branch check, the exact command.
3. `scripts/check.sh` (or the project's check) is green on the branch, and the tree is committed.
4. The accounts are the ones whose limits should be used.
5. Start: `python3 unattended/run.py start`. It runs the loop in the background in a session of its own, through `start.sh` if there is one, and keeps the machine awake where `caffeinate` or `systemd-inhibit` works. Best typed by the user in their own terminal: a loop started with `nohup ... &` from a coding agent's shell dies when that shell closes, and one started from a sandboxed shell always does. If you start it, use the tool's background or daemon mode where it has one (`IsDaemon: true` in Antigravity).
6. A minute later, in a new call, `python3 unattended/run.py status`: it says if the dispatcher is not running. Stay until the first task is done; most setup faults (permissions, login, paths) show there. Tell the user to do the same before leaving.

The loop waits through limits until the reset (with several runners, only when all are limited) and exits when nothing is left, or when sessions keep failing within a minute (a login or setup problem). Tasks added after a finished run need `python3 unattended/run.py resume` first. A cron line (`*/20 * * * * cd <root> && python3 unattended/run.py run`) can restart it after a crash; the lock keeps one copy.

Tell the user how to pause, how to check (`unattended/STATUS.md`), and how to approve a review point (`python3 unattended/run.py approve <id>`).

## 7. Afterwards
1. Read `unattended/STATUS.md`, "For you to decide" first, then the notes in `unattended/notes/`, the "Shortcuts" lines first. Do not read the transcripts unless a note or the diff points there.
2. Run a fresh `agentic-code:reviewer` on the branch diff against each finished task's "Done when". Check that nothing touched `.claude/`, `.agents/`, `.mcp.json`, hooks or the dispatcher outside a flagged commit.
3. Put the items of "For you to decide" to the user in one numbered list, the costliest to undo first, each with your recommendation, so they can answer in one line ("1 yes, 2 undo"). Leave out `[fyi]` items, but move one up if you find the user would notice it. After the answer, change the mark in the decision log to approved, or undo the change. Do not leave the marks for later: a long list of unapproved decisions is read by nobody.
4. For a failed task, read the last lines of its log: rewrite or split the task, then `python3 unattended/run.py retry <id>`.
5. Remove the cron line if there was one. The branch goes on as usual: review, then a pull request only with the user's permission (`q-git-workflow`).
6. Record the capacity you saw (tasks per window) in the state file, for the next plan.

## 8. Several subscriptions
**Different providers: supported.** With `runners` in `config.json`, a limit sets only that runner aside until its own reset; the same task goes on at once with the next one, and the run waits only when all are limited. Every task starts on the first free runner in the list, so the preferred one is used again after its reset. Example for Claude Code plus the Antigravity CLI, where Claude and Gemini models have separate quotas:

```json
"runners": [
  {"name": "claude", "cli": "claude", "model": ""},
  {"name": "agy-claude", "cli": "agy", "model": "<a claude-* id from `agy models`>"},
  {"name": "agy-gemini", "cli": "agy", "model": "<a gemini-* id from `agy models`>"}
]
```

- `cli` is `claude` or `agy`; `bin`, `permission_mode` and `extra_args` are optional per runner. A `claude` runner takes the top-level `model` and `extra_args` when it has none.
- Two `agy` runners whose models share a quota group add nothing: `agy usage` shows the groups.
- A weaker model finishes some tasks worse. Agree on the list with the user, and leave a runner out if its work would have to be redone. `STATUS.md` names the runner each task last ran on: review those tasks accordingly.
- The code and the prompts go to every provider in the list. Ask whether the project allows that.
- For `agy` permissions see section 4: without the sandbox one denied action ends the session.
- `agy` runs without this plugin's skills and guard hook unless they load there too: check with `agy -p=/skills` and `agy -p=/hooks` (`agy plugin list` omits a plugin linked through `plugins.json`). If the account has AI credits, check in `agy` that using them past the quota is off, unless the user wants to pay.
- A runner that fails within a minute (signed out, missing) is set aside for `limit_wait_min` minutes and listed under Warnings; the task moves on.

**Several runs at once.** Give each run its own git worktree and branch. Their dispatchers coordinate by themselves, without tokens or messages between agents: before each task a run takes the first runner in its list that is not limited and whose quota no other live run is using; if all are in use, the one with the fewest runs. A limit with a known reset time is shared, so the others do not try that quota.
- `python3 unattended/run.py usage` shows which quota is free, limited or used by which run and task, and what this run would take next.
- The shared state is in `~/.local/state/agentic-code/usage/` (or under `$XDG_STATE_HOME`). A task frees its quota when it ends, a run removes its entry when it stops, and the last run clears the limits. What a crashed run left is removed by the next one; `usage reset` clears it by hand.
- With parallel runs the later runners in the list get work more often: list only those good enough for that run's tasks.
- `on_finish` runs when its own queue is empty, even if another run is still working: no shutdown there with parallel runs.
- **In a parallel thread** (`q-git-workflow` §9) the run works in the thread's worktree, on a branch `unattended/<date>-<thread>` made from the thread's branch and merged back into it after the review. `{{STATE_FILE}}` and `{{DECISIONS_FILE}}` in the preamble are the thread's spec (its "Status" part).
- The user's own interactive sessions are not seen, and neither is a run whose copied `run.py` is older than this feature, or one in a container without that folder mounted.

**Several accounts at one provider: no.** Do not set up switching between Claude accounts, or between accounts of any one provider, to get past usage limits. Anthropic's Usage Policy forbids creating multiple accounts to circumvent product guardrails and bypassing restrictions in its products, its Claude Code terms say advertised limits assume ordinary, individual use, and tools that route requests through subscriptions are forbidden outright. Each runner here is the provider's own CLI, signed in by the user with their own account. Other allowed ways: wait for the reset (the dispatcher does), a larger plan, usage credits where the plan offers them, or a Console API key billed at API rates.

## 9. Quick mode
`/agentic-code:d-unattended-run quick <goal>`: for when the user cannot plan or review now, and no run would be worse than an imperfect one. The user decides that, at their own discretion. You may offer it, never choose it. The run differs only in its planning; the dispatcher, the preamble and the morning review are the same.

**Start**
- The word `quick` is the user's yes: no task table to agree on, no planning gate. Say in one sentence what will go unreviewed, and do not argue.
- Ask only if there is no goal, or if the work would cost money, touch production or touch data that cannot be restored: one message, then go on. Without an answer, leave that part out of the queue.
- **Setup first, while the user is still there:** the branch, `unattended/`, the state file's "Unattended run" line with the words "quick run, waiting for review", the login of the runners, `self-test` and a green check, with the permissions this session needs to finish alone. Use Claude Code alone, or the `runners` list this project has already agreed on: quick mode does not send the code to another provider on its own. Then write "You can leave now." in a message of its own. If something needs the user, say it before that line.
- Then explore, plan, write the tasks, run `plan`, commit, start, and stay until the first task is done (section 6).

**The queue: a wrong guess must be cheap**
- `unattended/briefs/assumptions.md`: who does what, the assumptions with their defaults, what must never happen, and the three rules below on commits, schema and real data. Every task reads it, and it is the only place where the task sessions see them.
- Order: (1) tests for what must never happen, and known bugs; (2) clear tasks a command can check; (3) where taste decides, only a sketch or two or three variants to choose from.
- A task that builds on a taste decision or on a costly assumption gets `review: true`. The dispatcher sets it aside and goes on with the independent ones. `on_finish` does not run while such a task waits.
- The work of one task is one commit that can be reverted alone (its notes are a second one). The data schema only grows. Nothing runs on real data.
- Few certain tasks make a short queue. Do not fill the time.

**What quick mode never drops:** the separate branch; no push, pull request or merge; the permissions and the sandbox of section 4; `self-test`; the honesty lines; no `.done` on a red check.

**Afterwards**
- The words "quick run, waiting for review" stay in the state file until section 7 is done. No pull request from the branch before the user has gone through "For you to decide".
- If an earlier quick run still waits for its review, mention it once before starting another. It does not block.

## Never
- Start the run without the user's yes on the task table (in quick mode the word `quick` is that yes), or on the default branch.
- Let a task push, merge, change permissions, hooks or MCP settings, or edit the dispatcher outside a separate, flagged commit.
- Count a usage limit as a failed attempt, or accept an exit code instead of the `.done` marker.
- Weaken the honesty lines in the preamble.
