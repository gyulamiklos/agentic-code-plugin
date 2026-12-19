"""Project guard for Claude Code and Antigravity (PreToolUse on Bash / run_command).

Looks for `.agents/guard.json` or `.claude/guard.json` in the command's working
directory and its parents (a `~/.agents/guard.json` or `~/.claude/guard.json`
therefore acts as a guard for every project under the home folder). No file: no
project rules apply. Each rule:

    {"name": "...", "match": "<regex>", "unless": "<regex, optional>",
     "action": "deny" | "ask", "reason": "..."}

A command that matches `match` and not `unless` is denied, or sent to the user
for confirmation. An unreadable guard file never fails open: every command then
asks for confirmation, with the reason.

Independently of any guard file, a `git commit` or `gh pr create/edit` whose text
carries an AI attribution line (a Claude/Gemini/Antigravity co-author trailer or
"Generated with [Claude Code](...") is denied, so the message is rewritten
without it. A guard file can switch this off with `"allow_ai_attribution": true`.

Standard library only; Python 3.8+ (the python3 on macOS and Linux).
"""

import json
import os
import re
import sys

GUARD_FILES = (
    os.path.join(".agents", "guard.json"),
    os.path.join(".claude", "guard.json"),
)


def find_guard(start):
    path = os.path.abspath(start or os.getcwd())
    while True:
        for rel in GUARD_FILES:
            candidate = os.path.join(path, rel)
            if os.path.isfile(candidate):
                return candidate
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent


def load_guard(guard_path):
    with open(guard_path, encoding="utf-8") as f:
        data = json.load(f)
    rules = data.get("rules")
    if not isinstance(rules, list):
        raise ValueError("'rules' must be a list")
    for rule in rules:
        re.compile(rule["match"])
        if rule.get("unless"):
            re.compile(rule["unless"])
        if rule.get("action", "deny") not in ("deny", "ask"):
            raise ValueError("action must be deny or ask: %s" % rule.get("name", "?"))
    return data


# Rules are checked per command segment, so an allowed part ("--project test")
# cannot excuse a forbidden part chained after it with && ; || | or a newline.
SEGMENT_SPLIT = re.compile(r"&&|\|\||[;|\n]")


def decide(command, rules):
    """Returns (action, reason) for the strictest matching rule, or None."""
    found = None
    for segment in SEGMENT_SPLIT.split(command):
        for rule in rules:
            if not re.search(rule["match"], segment):
                continue
            unless = rule.get("unless")
            if unless and re.search(unless, segment):
                continue
            name = rule.get("name", "guard rule")
            reason = rule.get("reason", "blocked by the project guard")
            action = rule.get("action", "deny")
            if action == "deny":
                return action, "%s: %s" % (name, reason)
            found = found or (action, "%s: %s" % (name, reason))
    return found


COMMIT_OR_PR = re.compile(r"\bgit\b[^\n;&|]*\bcommit\b|\bgh\s+pr\s+(create|edit)\b")
# The attribution lines themselves, not a sentence that mentions them.
AI_ATTRIBUTION = re.compile(
    r"Co-Authored-By:[^\n]*(?:noreply@anthropic\.com|noreply@google\.com"
    r"|\b(?:claude|gemini|antigravity)\b[^\n]*<[^>]+>)"
    r"|Generated with (?:\[Claude Code\]\(|\[Gemini[^\]]*\]\(|Antigravity\b)",
    re.IGNORECASE,
)


def attribution_decision(command):
    """The whole command, not per segment: a heredoc message spans several lines."""
    if COMMIT_OR_PR.search(command) and AI_ATTRIBUTION.search(command):
        return "deny", ("no AI attribution: remove the AI Co-Authored-By trailer and any "
                        "'Generated with ...' line from the message, then run it again")
    return None


def parse_input(payload):
    """Returns (platform, command) from Claude Code or Antigravity stdin JSON."""
    tool_input = payload.get("tool_input")
    if isinstance(tool_input, dict) and tool_input.get("command"):
        return "claude", tool_input["command"]
    tool_call = payload.get("toolCall")
    if isinstance(tool_call, dict):
        args = tool_call.get("args") or {}
        if isinstance(args, dict) and args.get("CommandLine"):
            return "antigravity", args["CommandLine"]
    return None, ""


def respond(action, reason, platform="claude"):
    full_reason = "agentic-code guard - " + reason
    if platform == "antigravity":
        print(json.dumps({
            "decision": action,
            "reason": full_reason,
        }, ensure_ascii=False))
        return
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": action,
            "permissionDecisionReason": full_reason,
        }
    }, ensure_ascii=False))


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return
    platform, command = parse_input(payload)
    if not command:
        return
    guard_path = find_guard(payload.get("cwd"))
    config = {}
    if guard_path:
        try:
            config = load_guard(guard_path)
        except Exception as error:
            respond(
                "ask",
                "the guard file %s could not be read (%s); confirm this command by hand" % (guard_path, error),
                platform=platform,
            )
            return
    decision = decide(command, config.get("rules", []))
    if not decision and not config.get("allow_ai_attribution"):
        decision = attribution_decision(command)
    if decision:
        respond(decision[0], decision[1], platform=platform)


if __name__ == "__main__":
    main()
