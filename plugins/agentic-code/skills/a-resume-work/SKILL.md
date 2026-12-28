---
name: a-resume-work
description: Pick up work on the current project from its one-page state file, cheaply. Use when the user starts a session with "continue", "where were we", "resume", or invokes /a-resume-work.
argument-hint: "[topic or task to continue]"
---

# Resume

Get back into the project with as few tokens as possible, then confirm the plan with the user.

1. Find the project root (the nearest folder with `AGENTS.md`, `CLAUDE.md`, or `.git` upwards from the working directory). If the working directory holds several repos, the state file is the one the parent instructions file names.
2. **Shared notes (tier L2: `notes/config.json` and `scripts/notes_team.py` exist):** the first call is `python3 scripts/notes_team.py inbox` (it pulls the notes repo when that is safe and prints what happened since your last run, **what waits for you**, ownerless and stale items). Use its output for steps 3 and 4 below; it replaces reading anything else about the notes. For tier L1 run `python3 scripts/notes.py health` only if the user asks about the notes' state.
   Read **only** the state file (`STATE.md`, or the one `AGENTS.md` / `CLAUDE.md` names). Don't read decisions, bugs or session logs unless the state file or the topic ($ARGUMENTS) points to them.
   **If this checkout is itself a parallel thread** (a worktree on a feature branch, `q-git-workflow` §9), its state is the "Status" part of the spec on this branch (`git diff --name-only origin/<default>...HEAD` shows which one): read that first and take "where things stand" and the next step from it. The state file there describes the default branch as it was.
3. Check that the state is still true, cheaply:
   - `git -C <repo> fetch --quiet` and `git -C <repo> status -sb` for each repo the state mentions: current branch, ahead/behind, uncommitted files;
   - `git -C <repo> worktree list`: if there are other worktrees with a thread of the user's (`q-git-workflow` §9), read only the "Status" part of each one's spec, and leave out worktrees of a run or of `e-orchestrate`;
   - for every PR the state lists as open: `gh pr view <n> --json state,mergedAt,baseRefName` (if `gh` is available); a merged PR whose base is not the default branch has not reached it: check with `git merge-base --is-ancestor <head> origin/<default>` and say so;
   - if the state is older than the code (a branch merged, a PR closed), the code wins: say so, and offer to update the state at the next `/agentic-code:b-save-work`.
4. Reply in the user's language, in at most ten lines:
   - where things stand (one or two lines);
   - what changed since the state was written (merges, new commits by others);
   - with parallel threads, one line for each: branch, where it stands, what waits for the user. Two finished threads waiting for review come before any new work;
   - the next step from the state file, or for $ARGUMENTS the first concrete step;
   - anything blocking (a question waiting for the user, a failing check);
   - with shared notes: the "waiting for you" items first, at most five, each in a few words; if the digest says OWNERLESS or TIDY, one line pointing to `/agentic-code:h-tidy-notes`.
5. Then wait for the user, unless they already asked you to continue with a specific task.

If there is no state file, say so and offer the `f-project-setup` skill.
