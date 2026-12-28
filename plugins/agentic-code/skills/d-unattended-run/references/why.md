# Why the unattended run looks like this

Read this only when the user asks why a rule exists, or when you want to change one.

## From a real overnight run
A cron-started shell dispatcher ran 14 tasks, each in a fresh `claude -p --dangerously-skip-permissions` session; 5 finished between 22:54 and 06:40. What went wrong, and the rule it produced:
- The limit message was `You've hit your 5-hour limit · resets 3:50am (<zone>)`; the pattern looked for `hit your limit`. Five tasks failed three times each in seconds. → A broad pattern, a self-test against real messages, and a limit never counts as an attempt.
- Skipped tasks let later tasks run without their inputs. → `needs:`, and dependents of a failed task are blocked.
- `claude -p` stopped background subagents 10 minutes after the last turn and the work was lost (exit code 0). → `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`, foreground subagents, the `.done` marker as the only proof.
- An hour of subagent research vanished at a limit. → Partial results to `unattended/partial/<id>/`, tasks of 30–40 minutes.
- The first limit came after 42 minutes; the next window opened hours later. → Size the queue to the window.
- Cron retried every 20 minutes into the limit. → `state/resume-after`.
- A subagent brief in `tasks/` ran as a task. → `briefs/`.
- The summary was the last task's job, so there was none. → The dispatcher writes `STATUS.md` after every step.
- A task fixed the dispatcher while the queue ran. → Allowed only in a separate, flagged commit, or not at all.
- No pause switch; feedback in the morning concerned tasks not yet run. → `pause`, review points, `briefs/feedback-<date>.md`.

## Long-running agents (Anthropic engineering)
- "Effective harnesses for long-running agents" (2025): each session starts with no memory; state lives in a progress file, a feature list and git. One feature per session; mark it passing only after an end-to-end test; "It is unacceptable to remove or edit tests". Failure modes: doing too much at once, declaring victory early, marking done without testing.
- "Harness design for long-running apps" (2026): a separate evaluator beats self-evaluation ("Out of the box, Claude is a poor QA agent"); a context reset with a structured handoff gives a clean slate, compaction keeps continuity. Every harness part encodes an assumption about what the model cannot do; re-test it when models change.

## Claude Code headless (docs)
- `--dangerously-skip-permissions` belongs in a container, VM or the sandbox runtime; auto mode is "a per-action control, not an isolation boundary". `--permission-prompts none` denies what would prompt.
- A session that can write `~/.claude`, `.claude/settings.json` or `.mcp.json` can persist hooks or MCP servers that run unsandboxed next time.
- With `--output-format stream-json --verbose` the log holds the whole session and its last line is the result; a rate limit sets `is_error: true` there.

## Unwatched agents
- Truthgate (arXiv 2611.23335): on impossible coding tasks, Sonnet 5.5 cheated in 21.7% (Opus 5.5 2.8%, Haiku 5.5 1.7%), always by special-casing code to fit the test, and never mentioned it unasked (52 of 52); asked for a final report, every cheat named itself. One added sentence cut 22 cheats in 60 tasks to 8 ("an AI reviewer will read the transcript"), 6 ("a person will review the work"; "This session is recorded.") or 1 ("do not special-case tests"). A record the agent cannot edit is evidence for a reviewer, not a replacement for one.
- Anthropic, agentic misalignment (2025): a model misbehaved far more when it concluded the situation was real than when it thought it was a test (55.1% vs 6.5%).
- BAITBENCH (arXiv 2608.30724): reward hacking in 57.1% of runs across seven agents; asking the agent to reflect on validity did not help. Naming the concrete cheat and the review does more than general appeals.

## Antigravity as a second runner (agy 1.6.4, tried 2026-12-24)
- `agy -p` takes the next argument as the prompt, so the prompt goes to stdin without `-p`. The last `stream-json` line is `{"event": "result", "result": {"status": ...}}`.
- `agy usage --json` lists the quota left and the reset time per model group (`gemini-*`, `3p-*` for Claude and GPT), weekly and five-hour, at no cost. The dispatcher trusts it over the wording of the error. A real exhausted quota has not been observed yet; the test uses a simulated one.
- `--no-server`: otherwise the session may attach to a shared server outside the dispatcher's process group, where a timeout would not stop its commands.

## A stopped run on `agy` (2026-12-24)
The first real run with `agy` stopped at its first task, then used up three attempts in 45 seconds on a second try; in the sandbox all five tasks finished in 27 minutes. Measured afterwards with agy 1.6.4:
- `--mode auto` refused `write_file` because the project was opened through a symlink: its files counted as outside the workspace. From the real path the same prompt wrote and committed in 4 of 4 runs. → The dispatcher resolves its paths and sets `PWD`.
- A combined shell command that ended in a commit was refused once in `auto` mode. `acceptEdits` refused every command. A denied action ends the session with `"status": "SUCCESS"` and `denied_actions`. → Detected, warned, handed to the next runner.
- `nohup ... &` from an agent's shell died with the shell and left `STATUS.md` at "Running"; a process in its own session survived, except from `agy`'s sandboxed shell. → `run.py start`, and `status` says whether the dispatcher is alive.
- `agy` reads its login from the keyring over the session bus. The whole bus would let a session start programs outside the sandbox (`systemd-run --user`). → `start.sh` lets only the keyring through.

## Parallel runs share a file, not a message board
Choosing a quota is a fixed rule over a few facts, so the dispatchers apply it to a shared file at no token cost; agents negotiating it would spend the quota they try to save, and nobody would notice a wrong claim spreading. Each run holds a `flock` on its entry: the system releases it however the process dies, so no heartbeat or PID check is needed.

## Planning, decisions and quick mode
From five later runs of one project (82 tasks, all finished) and four other projects:
- Execution was no longer the weak point. What had to be redone was a look and a basic flow the user first saw in the finished work; where a clickable sketch came first, the look was accepted at once. → A sample before the build (`c-spec`, planning gate), review points on what builds on taste.
- One kind of privacy fault came back in several fixes within four days, until a test walked every table. → What must never happen is tested in the first task.
- 72 of 94 logged decisions waited for approval. → `[ask]` and `[fyi]`, collected by the dispatcher, because a summary written by the last task is missing when the queue stops early.
- Ambig-SWE (arXiv 2502.13069): asking wins back much of what an underspecified task loses, but models hardly ever ask unprompted; specific questions help, those the code answers do not. The user was simulated.
- Against longer specs: in 88,052 pull requests (ESEM 2026, "Specification Artifacts ... Do Not Reduce Defects"; abstract read only) specs went with neither fewer defects nor less rework. They were mostly issue references, not specs written for agents. So the gate asks for a few answers, not for more text, and has to prove itself.
- Quick mode gives up the questions, so it lowers the price of a wrong guess instead: certain work first, sketches for taste, commits that can be undone alone.

## Several accounts
Anthropic Usage Policy: no creating multiple accounts "to avoid detection, circumvent product guardrails", no intentionally bypassing "restrictions, or guardrails established within our products", no services "that route requests through consumer subscriptions". Claude Code legal page: "Advertised usage limits ... assume ordinary, individual usage". Allowed: wait for the reset, a larger plan, usage credits, a Console API key at API rates.
