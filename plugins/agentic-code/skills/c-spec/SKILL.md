---
name: c-spec
description: Plan before coding when a change is not trivial - explore read-only, interview the user about the hard parts, write a self-contained spec with tasks and an end-to-end check, then implement it in a fresh session task by task. Use for new features, multi-file changes, unfamiliar code or unclear approaches, or when the user invokes /c-spec. Skip it when the whole diff can be described in one sentence.
argument-hint: "<feature or change to plan>"
---

# Spec first: explore, plan, then code

Jumping straight to code solves the wrong problem surprisingly often. For anything bigger than a one-sentence diff, separate understanding and planning from implementation. If you could describe the diff in one sentence (a typo, a log line, a rename), skip this and just do it.

## 1. Explore (read-only)
- Read what the change touches, following `n-working-mode` (state file, `AGENTS.md` / `CLAUDE.md`, targeted search, then only the relevant lines). For a wide investigation, use a read-only subagent so the main context stays clean; a fast model is enough for it (`n-working-mode` §5).
- Find the existing patterns the change should follow (`p-match-the-codebase`), the tests that cover the area, and any decision or bug note about it.
- Write nothing yet.

## 2. Interview the user about the hard parts
Ask, in one or two rounds (use the question tool if available), only what the code cannot answer: behaviour in edge cases, states (empty, error, offline, no permission), UX choices, data that must not be lost, what is explicitly out of scope, tradeoffs you see. Don't ask the obvious; dig into what the user may not have considered.

For a UI change or an architecture change, ask once for a picture if one exists: a mockup or sketch, a screenshot of the current state, a reference the user likes, a diagram or a photo of a whiteboard. Read it before you write the spec (`n-working-mode` §6 for the cost). In the spec, write in words what the picture decides (layout, states, components, boxes and arrows) and give its path; the session that implements the spec must not depend on reading the image again.

### The planning gate, for a large change only
A change is **large** if at least one holds: a new user flow or surface; several roles; the result is a matter of taste; it will run unattended. Any other change skips this part. The gate asks better questions, it does not make the spec longer.

After exploring and before writing the spec, show the user one screen, written so that they only have to correct it:
1. **Who does what:** for each role the steps of the flow, and where each step happens (which app, page or device).
2. **Assumptions:** at most seven, the most expensive to get wrong first, each with the default you will use.
3. **What must never happen:** for example "private data never leaves the device".

Then:
- **Something to see before the expensive part.** Where taste decides, make a clickable sketch, a still or a short sample first, in the real style and with realistic data. The full build starts only after the user has approved it. A description in words is not a sample.
- **What must never happen becomes a test in the first task,** before the features. The test walks the whole surface (every table, every export, every endpoint), not one example, and fails when a new item is added without being covered.
- **Aim for 10 to 20 minutes and at most two rounds.** Stop when no remaining question would change a task. Never ask what the code answers.

## 3. Write the spec
To `docs/specs/<YYYY-MM-DD>-<slug>.md` (or where the project `AGENTS.md` / `CLAUDE.md` says), self-contained so a fresh session can execute it without this conversation:
- **Goal:** one paragraph, and who it is for.
- **Behaviour:** the acceptance criteria as a checklist, including the edge cases and states.
- **Out of scope:** what this change deliberately does not do.
- **Design:** the files and interfaces involved, the data model changes, the pattern it follows (with a file reference), anything crossing repos (`q-git-workflow` §4).
- **Tasks:** small, ordered, each one reviewable and committable on its own, each with its test.
- **Verification:** the end-to-end check that proves the feature works (a command, a test, a scripted scenario, a screenshot comparison), and the privacy check result if it applies.
- **Open questions:** empty, or each with the default you chose. An unattended run starts only from a spec in this state (its `quick` mode is the exception).

Show the spec to the user. Their edits win.

## 4. Implement in a fresh session
- Recommend `/clear` (or a new session) and then: "implement `<spec path>` task by task". A clean context focused on the spec beats a long one full of exploration.
- Per task: test first, implement, run the check, tick the task in the spec, commit (`o-quality-gate`, `q-git-workflow`).
- If reality contradicts the spec, stop and update the spec with the user before continuing; don't drift silently.
- If the spec has two or more independent chunks, or spans several repositories, propose `e-orchestrate` instead (one implementer subagent per chunk). It is a proposal with its cost; the user decides.
- If the tasks are many, each checkable by a command, and the user will be away (overnight, a long meeting), propose `d-unattended-run` instead: a queue of fresh headless sessions. Also only a proposal.

## 5. Review against the spec
Before calling it done, have a fresh read-only subagent on the main model (`agentic-code:reviewer`) compare the diff with the spec: every criterion implemented, edge cases tested, nothing outside the scope changed. Tell it to report only gaps that affect correctness or the stated requirements, not style preferences, so the review does not push the change into over-engineering.
