# agentic-code

A multi-platform coding-agent plugin (Claude Code and Antigravity, with `AGENTS.md` / `GEMINI.md` support for Gemini CLI, Cursor and Codex) for working on any codebase the disciplined way: accurate answers from few tokens, a quality gate before every change, strict git and permission rules, design and search skills for websites and apps, and a setup skill that builds this working environment for a new project or restructures an existing one.

It is meant for any project, personal or team.

## Install (once per machine)

In Claude Code:

```
/plugin marketplace add gyulamiklos/agentic-code-plugin
/plugin install agentic-code@agentic-code-plugin
```

You can also add it from a local clone: `/plugin marketplace add /path/to/agentic-code-plugin`. Claude Code then loads the plugin in place, so an edit or a `git pull` takes effect at the next session or `/reload-plugins`, without an update.

To stop Claude Code from asking for attribution at all, add this once to `~/.claude/settings.json`:

```json
"attribution": { "commit": "", "pr": "" }
```

Update later with `/plugin marketplace update agentic-code-plugin`. Nothing has to be copied into your projects: the skills are available in every project once the plugin is installed. Turn it off for one project with `"enabledPlugins": {"agentic-code@agentic-code-plugin": false}` in that project's `.claude/settings.json`.

While developing the plugin itself, try a change without installing: `claude --plugin-dir ./plugins/agentic-code`.

In **Antigravity** (native plugin — no conversion needed):

```bash
agy plugin install ./plugins/agentic-code
```

Or link the local checkout directly in `~/.gemini/config/plugins.json` (or workspace `.agents/plugins.json`) so edits are live immediately without reinstalling:

```json
{
  "entries": [
    { "path": "/path/to/agentic-code-plugin/plugins" }
  ]
}
```

## Use

- **New project:** create an empty folder, open Claude Code in it, run `/agentic-code:f-project-setup new`. Answer the questions; review the file plan; approve.
- **Existing project:** open Claude Code in the repo, run `/agentic-code:f-project-setup existing`. You get an audit table and a numbered list of proposals; pick what to apply. Changes land on a `chore/claude-setup` branch.
- **Every day:** `/agentic-code:a-resume-work` at the start, `scripts/check.sh` before a commit (the pre-commit hook runs it anyway), `/agentic-code:b-save-work` at the end.
- **While you are away:** `/agentic-code:d-unattended-run <spec>` plans a queue of small tasks with you, builds it under `unattended/`, checks it, and gives you the one command that starts it; the next morning it reviews what came out. No time to plan? `/agentic-code:d-unattended-run quick <goal>` starts at once, on its own assumptions.
- **Several features at once:** say so; each gets its own worktree, port, development data and notes, and they are merged one at a time (`q-git-workflow`).

## What is inside

| Skill | Invoked | What it does |
|---|---|---|
| `a-resume-work` | `/agentic-code:a-resume-work [topic]` | Picks up work from the one-page `STATE.md`, checks it against git and open PRs, and lists your parallel threads; with team notes it starts from the digest of what changed and what waits for you |
| `b-save-work` | `/agentic-code:b-save-work [summary]` | Writes the session's outcome into `STATE.md`, the decision and bug logs (decisions only when they guide future work), archives closed items, and keeps the README's "What's new" short; with shared notes it creates, checks and saves note files through `scripts/notes.py` |
| `c-spec` | automatically for non-trivial changes, or `/agentic-code:c-spec <feature>` | Explore read-only, interview you about the hard parts (for a large change: who does what, assumptions, what must never happen, and a sample where taste decides), write a self-contained spec with tasks and an end-to-end check, implement it in a fresh session, review against it |
| `d-unattended-run` | `/agentic-code:d-unattended-run [quick] [spec or goal]` | Plans a run of up to about ten hours while you are away: a queue of 30–40 minute tasks, each in a fresh headless session, started by a token-free dispatcher that waits out usage limits or goes on with another provider's subscription (Claude Code, then Antigravity), spreads parallel runs over the free quotas, respects dependencies and review points, writes a status page with the decisions that need you and never runs on the default branch; plus a preamble that keeps an unwatched agent honest and a morning review |
| `e-orchestrate` | proposed by `c-spec` for large or multi-repo work, or `/agentic-code:e-orchestrate <spec>` | Splits a spec into a few independent chunks (or one per repo), fixes the interfaces first, lets one `implementer` subagent on Sonnet build each chunk in its own git worktree, then reviews, merges and checks; starts only after you agree |
| `f-project-setup` | `/agentic-code:f-project-setup [new\|existing\|join]` | Interviews you and scaffolds a new project, audits an existing one and proposes and applies a restructure, or brings a new teammate into a project that has shared notes |
| `g-improve-workflow` | `/agentic-code:g-improve-workflow [topic]` | A short retro: where time and tokens went, what reliable sources recommend, a few measured changes for you to pick, and a way to measure a change by replaying the same task on two sandbox clones |
| `h-tidy-notes` | `/agentic-code:h-tidy-notes [area or note]` | With shared notes: lists old, stalled, ownerless and superseded items, checks each against the code and the pull requests, proposes changes with evidence in one table, and writes only after you agree |
| `i-design` | automatically for UI work, or `/agentic-code:i-design <what>` | Websites, apps and dashboards that don't look machine-made: a `DESIGN.md` in the Google Stitch format, the surface's mode, a plan before code, copy that persuades honestly, a screenshot check; web, iOS, Android and Flutter |
| `j-design-review` | after a large UI change, or `/agentic-code:j-design-review [what]` | Accessibility, craft, platform fit, generic patterns and copy, and a worst-case-data pass (long names, empty, huge, 200% text); ranked by severity with evidence; fixes only what you pick |
| `k-seo` | automatically for public websites, or `/agentic-code:k-seo [page or URL]` | Classic and AI search (AI Overviews, ChatGPT, Perplexity, Claude, Copilot): server-rendered HTML, crawler access, content answer engines can quote, metadata, structured data, honest measurement |
| `l-security-check` | on security-relevant changes, or when you ask "is this safe?" | A technology-independent checklist built on never trusting the client: access rules, roles, endpoints, payments, secrets, limits; reports only real flaws, ranked, with what an attacker can do |
| `m-privacy-check` | automatically, in products with users | Four questions after every change; keeps published privacy documents true to the code |
| `n-working-mode` | automatically | Context order (state file → `CLAUDE.md` → targeted search), token hygiene, subagent briefing, safety rules |
| `o-quality-gate` | automatically, before code changes | Acceptance criteria, test first, one-command check, diff self-review, definition of done, stop rule; the test level scales with how big and how dangerous the change is, and a missing test is written down as test debt |
| `p-match-the-codebase` | automatically, when writing code | Reuse before adding, no new dependency without asking, the file's idiom, what we never ship |
| `q-git-workflow` | automatically, before branch/commit/PR | One change per repo and branch, commit style, permission for push and PR, cross-repo changes, branch cleanup, several features in parallel worktrees |
| `r-commit-writing` | automatically, when writing a commit, PR, code comment or README | Text a later agent can act on: exact values, root cause, what callers must change; a PR body under Problem, Change, Compatibility, Testing; comments say why; the project's own conventions win |

The `i-design` and `k-seo` skills each bring a checker you or Claude run on request, using only python3: `slop_check.py` finds code-level tells of generic design (animating everything, gradient text, disabled zoom, fonts from a CDN, inflated copy), and `seo_check.py` checks built pages or URLs for metadata, canonicals, headings, JSON-LD, images, text visible without JavaScript, `robots.txt` per search and AI crawler, and the sitemap.

**Risk-based testing (optional).** `o-quality-gate` decides how much testing a change needs from two axes: width (small, medium, large) and depth (normal, sensitive, critical). A one-line text fix gets the check; a payment change gets edge cases, a revert proof (the new test must fail on the old code), an adversarial review and the `l-security-check`, and none of it can be postponed. It works as a plain rule. On request, `f-project-setup` also installs three scripts, using only python3: `risk_level.py` classifies the staged diff against a risk map in `scripts/risk-map.json` (written from your risky areas) and its gate stops a commit whose work is missing, naming the exact command; `test_debt.py` writes a test you cannot write now below critical depth down as one file in `docs/test-debt/`, and closes it only when the test exists, passes, and fails once the code is put back to its state before the change. Be realistic about the benefit: the main gain is quality and fewer pointless rounds; the token saving is moderate and has to be measured (see `g-improve-workflow`, "Measure a change"). The thresholds are first estimates to adjust on a real project.

**Shared notes (optional, from tier L1).** When a decision log or bug list stops being enough (several people, parallel agents, several repos), `f-project-setup` offers a notes system you can read in Obsidian or any editor: a `notes/` folder (or a separate notes repo) with one Markdown file per decision, bug, task and message, and a `config.json` that holds the team's people, areas, statuses and zones. `scripts/notes.py` is the gate and the query tool (it checks the header, vocabulary, links, secrets and personal data, and finds notes by field, area or code path without reading an index); `scripts/notes_team.py` adds the start-of-work digest (`inbox`: what changed since you last looked, what waits for you, which items have no owner or have stalled), safe saving (named files, pull with rebase, a number taken by someone else is refused, no push unless the team allowed it for the green zone), a snapshot of open branches across repos, a read-only tidy list and a migration from the plain logs. Everything is `python3` standard library. Be realistic about the benefit: the gain is order, fewer duplicate or stale notes, and decisions that do not wait unseen; the token saving is moderate and has to be measured (`g-improve-workflow`, "Measure a change"). The thresholds (30 days stalled, at most 20 archived at once) are first estimates.

**Orchestrated work (optional).** For a spec with two or more independent chunks, or a change across repos, `e-orchestrate` lets the main session lead (for example Opus at medium effort) while `agentic-code:implementer` subagents on Sonnet build one chunk each in their own worktree; they commit locally and never push or merge. The lead reads every diff, merges with a check after each merge, and a fresh `agentic-code:reviewer` on the main model checks the whole diff against the spec. Be realistic: it costs more tokens than working alone (every implementer reads the project again); the gain is time and a clean main context. To find out on your own work, `g-improve-workflow` can replay the same spec once alone and once orchestrated, in two sandbox clones, and compare cost, time, the check and the spec criteria.

Plus a **project guard** hook (works in both Claude Code and Antigravity): if a project has `.agents/guard.json` or `.claude/guard.json`, every shell command the agent runs there is checked against its rules (deny, or ask you first), segment by segment, so an allowed part of a chained command cannot excuse a forbidden one. Projects without the file get no project rules. A `~/.agents/guard.json` or `~/.claude/guard.json` guards every project under your home folder. In every project, the hook also refuses a `git commit` or `gh pr create/edit` whose message carries AI attribution (Claude, Gemini or Antigravity co-author trailers or "Generated with …" lines); a project that wants it sets `"allow_ai_attribution": true` in its guard file. It is a guard rail against mistakes, not a security boundary: a determined command can always be phrased around a regex.

## The project layout it creates

| Scale | Files |
|---|---|
| S (personal, one repo) | `AGENTS.md` (with `@AGENTS.md` in `CLAUDE.md` / `GEMINI.md` for multi-agent setups, or `CLAUDE.md` alone for Claude-only), `CLAUDE.local.md` (git-ignored, if Claude is used), `STATE.md`, `docs/decisions.md`, `docs/bugs.md`, `scripts/check.sh`, `.githooks/pre-commit` and `commit-msg`, `.claude/settings.json` (if Claude is used) |
| M (a product, one or two people) | S + `docs/agent-brief.md`, a README with "What's new", `.agents/guard.json` (or `.claude/guard.json`) if there is production, a code graph if the codebase is large, and on request the risk gate (`scripts/risk_level.py`, `scripts/test_debt.py`, `scripts/risk-map.json`) |
| L1 (one repo, several people or many agents, a long log) | M + a `notes/` folder: `config.json`, one file per decision, bug and task, generated indexes, `scripts/notes.py`, a notes gate in the pre-commit hook |
| L2 (a team, several repos) | L1 + message threads, `scripts/notes_team.py` (digest, safe save, snapshot, tidy, migrate), write zones, onboarding; the notes may be a separate repo with its own hook; a parent-folder `AGENTS.md` / `CLAUDE.md` maps the repos |

## What's new

- **0.12.0 (2026-12-28):** a short planning gate in `c-spec` for large changes, `d-unattended-run quick <goal>` for when you have no time to plan, the decisions that need you listed in `STATUS.md`, and rules for several features in parallel worktrees; replace `run.py` and `PREAMBLE.md` copied into a project earlier.
- **0.11.1 (2026-12-24):** unattended runs on Antigravity no longer stop silently at a denied action or a symlinked project path; new `run.py start` and a Linux sandbox template (`start.sh`); the two agents start in Antigravity too.
- **0.11.0 (2026-12-24):** unattended runs started in parallel spread over the free subscriptions by themselves; `run.py usage` shows which quota is free, limited or in use.
- **0.10.0 (2026-12-24):** `d-unattended-run` goes on with another provider's subscription at a usage limit: Claude Code first, then Antigravity with its separate Claude and Gemini quotas.

Older versions: see the commit history. Update with `/plugin marketplace update agentic-code-plugin`.

## What it is built on
- Anthropic, [Best practices for Claude Code](https://code.claude.com/docs/en/best-practices): give Claude a check it can run; explore, plan, then code; keep `CLAUDE.md` short; hooks for must-always rules; fresh-context review; `/clear` between tasks.
- Anthropic, [Effective context engineering for AI agents](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents): context as a finite budget, structured notes outside the window (`STATE.md`), just-in-time retrieval, subagents returning condensed summaries.
- Kent Beck, [Augmented coding: beyond the vibes](https://kentbeck.com/summaries/augmented-coding-beyond-the-vibes/): TDD as the guardrail; agents must not delete or weaken tests to get green.
- GitHub, [Spec Kit](https://github.blog/ai-and-ml/generative-ai/spec-driven-development-with-ai-get-started-with-a-new-open-source-toolkit/): specify, plan, tasks, implement.
- ETH Zurich and LogicStar, *Evaluating AGENTS.md* (arXiv 2602.11988): auto-generated context files hurt more than they help; keep them minimal and human-curated.
- METR, [the 2025 randomized study](https://metr.org/blog/2025-07-10-early-2025-ai-experienced-os-dev-study/) (developers 19% slower while feeling faster): measure, don't assume.
- Simon Willison's "lethal trifecta": private data + untrusted content + a way out is how agents leak data.
- Design: Anthropic, [Improving frontend design through Skills](https://claude.com/resources/articles/improving-frontend-design-through-skills) (without direction a model converges on the most probable look); Google Stitch's [DESIGN.md format](https://github.com/google-labs-code/design.md); WCAG 2.2; the [Vercel Web Interface Guidelines](https://vercel.com/design/guidelines); [Impeccable](https://github.com/pbakaus/impeccable)'s idea of surface modes; Emil Kowalski's motion numbers; Nielsen Norman Group on writing for the web and tone of voice.
- Testing and security: the idea of a revert proof and of weighing tests by risk comes from practice and from the work on AI-written code that games its tests; the security checklist is inspired by the nine categories of [raroque/vibe-security-skill](https://github.com/raroque/vibe-security-skill) (MIT) and by the [OWASP Top 10](https://owasp.org/Top10/) (2025: broken access control first, server-side request forgery now part of it); the worst-case-data step by Emil Kowalski's `break-ui` skill (MIT). The wording is our own.
- Search: Google Search Central, [AI features and your website](https://developers.google.com/search/docs/appearance/ai-features) (no special optimisation for AI Overviews and AI Mode); Vercel, [The rise of the AI crawler](https://vercel.com/blog/the-rise-of-the-ai-crawler) (AI crawlers do not run JavaScript); Aggarwal et al., [GEO](https://arxiv.org/abs/2311.09735) (KDD 2024), read with its limits.

## Development

The repo uses its own setup: `AGENTS.md`, `CLAUDE.md`, `STATE.md` and `docs/decisions.md` at the root are for working on the plugin and are not shipped (only `plugins/agentic-code/` is).

```bash
git config core.hooksPath .githooks     # once per clone: the pre-commit hook runs scripts/check.sh
scripts/check.sh                        # everything below in one command; "OK" means green
python3 -m unittest discover -s tests   # the guard hook
bash tests/test_check.sh                # the check.sh template, the pre-commit hook and the commit-msg hook
                                        # (python3 -m unittest also covers risk_level.py, test_debt.py and the notes scripts)
claude plugin validate . && claude plugin validate plugins/agentic-code
agy plugin validate plugins/agentic-code
```

Everything works with the bash 3.2 and python3 that ship with macOS, and on Linux.

## Credits

- The `r-commit-writing` skill is by [Kadosa](https://github.com/kadosabutor), included with permission.
- Much of how this plugin works (the one-page state file, the decision and bug logs, the quality gate, the git discipline) grew out of a shared project vault that Kadosa helped build.

## Licence

MIT, see [LICENSE](LICENSE).
