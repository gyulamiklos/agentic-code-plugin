"""Tests for the project guard hook. Run: python3 -m unittest discover -s tests"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, "plugins", "agentic-code", "hooks", "guard.py")
TEMPLATE = os.path.join(ROOT, "plugins", "agentic-code", "skills", "f-project-setup", "templates", "claude", "guard.json")

PROD = "my-prod" + "-project"


def run_hook(command, cwd, platform="claude"):
    if platform == "antigravity":
        payload = json.dumps({
            "hookEventName": "PreToolUse",
            "toolCall": {"id": "t1", "name": "run_command", "args": {"CommandLine": command}},
            "cwd": cwd,
        })
    else:
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd})
    out = subprocess.run([sys.executable, HOOK], input=payload, capture_output=True, text=True, check=True).stdout
    if not out.strip():
        return "allow"
    parsed = json.loads(out)
    if platform == "antigravity":
        assert "hookSpecificOutput" not in parsed, "Antigravity output must be top-level protojson"
        return parsed["decision"]
    return parsed["hookSpecificOutput"]["permissionDecision"]


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.project = self.tmp.name
        self.sub = os.path.join(self.project, "src", "deep")
        os.makedirs(self.sub)

    def tearDown(self):
        self.tmp.cleanup()

    def write_guard(self, content, folder=".claude"):
        os.makedirs(os.path.join(self.project, folder), exist_ok=True)
        with open(os.path.join(self.project, folder, "guard.json"), "w", encoding="utf-8") as f:
            f.write(content)

    def test_no_guard_file_allows_everything(self):
        for platform in ("claude", "antigravity"):
            with self.subTest(platform=platform):
                self.assertEqual(run_hook("firebase deploy", self.sub, platform=platform), "allow")

    def test_template_rules(self):
        with open(TEMPLATE, encoding="utf-8") as f:
            self.write_guard(f.read())
        cases = [
            ("firebase deploy --project " + PROD, "deny"),
            ("firebase deploy", "deny"),
            ("firebase deploy --project my-test-project", "allow"),
            ("firebase emulators:exec --project demo-x 'npm test'", "allow"),
            ("firebase functions:list --project my-test-project", "allow"),
            ("git push origin main", "deny"),
            ("git push -u origin feat/login", "allow"),
            ("git push -u origin feat/main-menu", "allow"),
            ("git push origin HEAD:main", "deny"),
            ("git push --force origin master && echo done", "deny"),
            ("git push origin +main", "deny"),
            ("vercel --prod", "ask"),
            ("firebase deploy --project my-test-project && firebase deploy --project " + PROD, "deny"),
            ("vercel --prod; git push origin main", "deny"),
            ("ls -la", "allow"),
        ]
        for platform in ("claude", "antigravity"):
            for command, expected in cases:
                with self.subTest(platform=platform, command=command):
                    self.assertEqual(run_hook(command, self.sub, platform=platform), expected)

    def test_agents_guard_file_is_loaded_and_takes_precedence(self):
        self.write_guard(json.dumps({"rules": [{"name": "c", "match": "^echo c$", "action": "deny"}]}), folder=".claude")
        self.write_guard(json.dumps({"rules": [{"name": "a", "match": "^echo a$", "action": "deny"}]}), folder=".agents")
        for platform in ("claude", "antigravity"):
            with self.subTest(platform=platform):
                self.assertEqual(run_hook("echo a", self.sub, platform=platform), "deny")
                self.assertEqual(run_hook("echo c", self.sub, platform=platform), "allow")

    def test_ai_attribution_is_denied_everywhere(self):
        claude_trailer = "Co-Authored-By: Claude Opus <noreply" + "@anthropic.com>"
        gemini_trailer = "Co-Authored-By: Gemini <noreply" + "@google.com>"
        agy_trailer = "Co-Authored-By: Antigravity <bot@example.com>"
        cases = [
            ("git commit -m \"$(cat <<'EOF'\nfix: thing\n\n%s\nEOF\n)\"" % claude_trailer, "deny"),
            ("git -C repo commit -m 'feat: x' -m '%s'" % claude_trailer, "deny"),
            ("git commit -m 'feat: x' -m '%s'" % gemini_trailer, "deny"),
            ("git commit -m 'feat: x' -m '%s'" % agy_trailer, "deny"),
            ("gh pr create --title t --body 'body\n\nGenerated with [Claude Code](https://claude.com/claude-code)'", "deny"),
            ("gh pr create --title t --body 'body\n\nGenerated with Antigravity'", "deny"),
            ("git commit -m 'fix: thing'", "allow"),
            ("git commit -m 'feat: x' -m 'Co-Authored-By: Alice <alice@example.com>'", "allow"),
            ("grep -rn 'noreply" + "@anthropic.com' .", "allow"),
            ("git commit -m 'feat: x' -m 'strips the trailer or \"Generated with Claude Code\"'", "allow"),
        ]
        for platform in ("claude", "antigravity"):
            for command, expected in cases:
                with self.subTest(platform=platform, command=command):
                    self.assertEqual(run_hook(command, self.sub, platform=platform), expected)

    def test_ai_attribution_can_be_allowed(self):
        self.write_guard(json.dumps({"allow_ai_attribution": True, "rules": []}))
        msg = "git commit -m 'x' -m 'Co-Authored-By: Claude <noreply" + "@anthropic.com>'"
        for platform in ("claude", "antigravity"):
            with self.subTest(platform=platform):
                self.assertEqual(run_hook(msg, self.sub, platform=platform), "allow")

    def test_broken_guard_asks(self):
        self.write_guard("{not json")
        for platform in ("claude", "antigravity"):
            with self.subTest(platform=platform):
                self.assertEqual(run_hook("ls", self.project, platform=platform), "ask")

    def test_bad_action_asks(self):
        self.write_guard(json.dumps({"rules": [{"match": "x", "action": "allow"}]}))
        for platform in ("claude", "antigravity"):
            with self.subTest(platform=platform):
                self.assertEqual(run_hook("x", self.project, platform=platform), "ask")


if __name__ == "__main__":
    unittest.main()
