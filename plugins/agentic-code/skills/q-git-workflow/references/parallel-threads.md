# Parallel threads: several features at once

Read this when the user wants to work on more than one feature at the same time, or when a thread is continued or closed. A worktree separates the files. Ports, development data, notes and the order of merging have to be separated by these rules.

## How many
Start with two; more than three is not recommended. The narrow point is the user's review, not the agents. If two finished threads wait for review, propose reviewing them instead of starting another.

An unattended run may go on in one thread while the user works in another. Runs share the subscriptions by themselves; the branch and the notes of a run in a thread are described there too (`d-unattended-run` §8).

## Before starting
1. `git fetch`, then `git worktree list`, `git branch -a` and `gh pr list`. If the feature already exists somewhere, continue it there.
2. The spec (`c-spec`) names the files and areas the thread will change. Compare them with the "Status" and "Design" parts of the other threads' specs. If two threads would change the same file in substance, say so and propose one: finish one first, or merge the common base first as a small PR of its own. One line in a shared list (a route, a translation) is not a reason to wait.

## Create
```bash
git worktree add .worktrees/<thread> -b feat/<thread> origin/<default>
```
- `.worktrees/` must be git-ignored. If it is not, add it to `.gitignore` on the thread's branch, and to `.git/info/exclude` so that it holds in every checkout at once.
- `claude --worktree <thread>` also works. It puts the worktree in `.claude/worktrees/<thread>` on the branch `worktree-<thread>`, copies the git-ignored files named in `.worktreeinclude`, and may remove the worktree on exit.
- Install the dependencies in the worktree. Copy the git-ignored files it needs (`.env`) by name. **A production key or real user data is copied only if the user says so.**
- Give the thread its own port and its own development data (a folder, a database name). Two threads never share a development database: a migration in one breaks the other.
- The user opens the worktree folder in its own window and session. Use the check of that worktree: `.worktrees/<thread>/scripts/check.sh`.

## The thread's notes
The spec of the thread, on its branch, starts with this part:
```
## Status
- Now: <where it stands>. Next: <next step>. Waits for the user: <or nothing>
- Port: <n>. Data: <folder or database>. Changes: <files and areas>
- Decisions: <what guides future work, with the reason>
```
Every save rewrites it. The state file and the decision log stay untouched until the last step before the PR, because every thread would edit the same lines. With shared notes (`notes/config.json`) that system's own rules hold: there each item is its own file.

## Finish and merge, one at a time
1. Order: the smaller one first, or the one the other builds on.
2. On the thread: `git merge origin/<default>`, then move the lasting decisions to the decision log, update the state file, and run the check.
3. PR and merge as usual (§2, §8).
4. In every other thread: `git fetch`, `git merge origin/<default>`, the check. A merge without conflicts can still break (§7).

## Close
Removing a worktree deletes its git-ignored files too. First look at:
```bash
git -C .worktrees/<thread> status --short --ignored
git log --oneline origin/<default>..feat/<thread>
```
Uncommitted work, unmerged commits, or an ignored file that is more than dependencies, build output and a copied `.env` (development data, notes, exports): ask. Otherwise `git worktree remove .worktrees/<thread>` and clean up the branch by §6. If git refuses because of files it does not know, look at them and ask; do not add `--force` by yourself.
