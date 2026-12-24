#!/usr/bin/env bash
# Static checks for the plugin: shell and Python syntax, JSON files, the plugin manifests.
# Usage: scripts/lint.sh (scripts/check.sh runs it). Exit code: 0 if everything passed.
# Works with the bash 3.2 that ships with macOS and with Linux bash.
set -u
cd "$(git rev-parse --show-toplevel)" || exit 1
fail=0

while IFS= read -r f; do
  bash -n "$f" || fail=1
done < <(git ls-files '*.sh')

while IFS= read -r f; do
  sh -n "$f" || fail=1
done < <(git ls-files '.githooks/*' 'plugins/agentic-code/skills/f-project-setup/templates/githooks/*')

git ls-files '*.py' | python3 -c '
import ast, sys
bad = 0
for name in sys.stdin.read().split():
    try:
        ast.parse(open(name, encoding="utf-8").read(), name)
    except SyntaxError as e:
        print(f"{name}:{e.lineno}: {e.msg}"); bad = 1
sys.exit(bad)' || fail=1

git ls-files '*.json' | python3 -c '
import json, sys
bad = 0
for name in sys.stdin.read().split():
    try:
        json.load(open(name, encoding="utf-8"))
    except ValueError as e:
        print(f"{name}: {e}"); bad = 1
sys.exit(bad)' || fail=1

if command -v claude >/dev/null 2>&1; then
  claude plugin validate . >/dev/null || { claude plugin validate .; fail=1; }
  claude plugin validate plugins/agentic-code >/dev/null || { claude plugin validate plugins/agentic-code; fail=1; }
else
  echo "lint: claude CLI not found, plugin validate skipped"
fi

if command -v agy >/dev/null 2>&1; then
  agy plugin validate plugins/agentic-code >/dev/null || { agy plugin validate plugins/agentic-code; fail=1; }
else
  echo "lint: agy CLI not found, Antigravity plugin validate skipped"
fi

python3 -c '
import json, sys
a = json.load(open("plugins/agentic-code/plugin.json", encoding="utf-8"))
c = json.load(open("plugins/agentic-code/.claude-plugin/plugin.json", encoding="utf-8"))
if a.get("version") != c.get("version"):
    print("version mismatch: plugin.json=%s vs .claude-plugin/plugin.json=%s" % (a.get("version"), c.get("version")))
    sys.exit(1)
if a.get("name") != c.get("name"):
    print("name mismatch: plugin.json=%s vs .claude-plugin/plugin.json=%s" % (a.get("name"), c.get("name")))
    sys.exit(1)
' || fail=1

# agents/ (Antigravity) and claude-agents/ differ only in tool names: an unknown name stops an agent in Antigravity
python3 -c '
import os, re, sys
root = "plugins/agentic-code/"
def text(folder, name):
    with open(root + folder + "/" + name, encoding="utf-8") as f:
        return re.sub(r"(?m)^(tools:\n(  - .*\n)+|subagent: .*\n|mainAgent: .*\n)", "", f.read())
names = sorted(os.listdir(root + "agents"))
bad = [n for n in names if names != sorted(os.listdir(root + "claude-agents")) or text("agents", n) != text("claude-agents", n)]
if bad:
    print("agents/ and claude-agents/ differ: " + ", ".join(bad))
sys.exit(bool(bad))
' || fail=1

exit $fail
