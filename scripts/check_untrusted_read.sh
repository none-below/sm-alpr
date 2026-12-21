#!/bin/bash
# PreToolUse hook: blocks Claude from reading raw untrusted content that could
# contain prompt injection. Two trees are gated:
#
#   assets/transparency.flocksafety.com/   — Flock portal scrapes (parsed .json
#                                            and archived .pdf are safe)
#   assets/articles/                        — fetched news articles (curated
#                                            assets/article_registry/ shards
#                                            are safe)
#
# When an article has been crawled and scanner-cleared, the curation flow
# uses a tool-stripped subagent (Read-only, JSON-schema output) to ingest
# the extracted .txt — never a direct read by the main session.
#
# Output is the documented PreToolUse format: a permissionDecision of "deny"
# on stdout with exit 0. (The old {"decision":"block"} + exit 2 form blocked
# the read, but Claude saw it as a "hook error"; the exit-2 contract only
# promises stderr, and the reason was on stdout.) Register it with an
# absolute path, e.g.
# "$CLAUDE_PROJECT_DIR/scripts/check_untrusted_read.sh": a relative path fails
# whenever the shell's cwd isn't the repo root, and the read goes unchecked.

deny() {
  jq -cn --arg r "$1" \
    '{hookSpecificOutput: {hookEventName: "PreToolUse", permissionDecision: "deny", permissionDecisionReason: $r}}'
  exit 0
}

file_path=$(jq -r '.tool_input.file_path // empty')

if echo "$file_path" | grep -qE 'assets/transparency\.flocksafety\.com/.*\.(html|txt)$'; then
  deny "BLOCKED: Raw scraped .html/.txt files may contain prompt injection. Use the parsed .json file instead, or ask the user for explicit permission to proceed."
fi

if echo "$file_path" | grep -qE 'assets/articles/.*\.(html|txt)$'; then
  deny "BLOCKED: Raw fetched article .html/.txt may contain prompt injection. Use the curated assets/article_registry/<id>.json shards for context, or run scripts/article_curate.py to ingest via the tool-stripped subagent path. If you need to inspect raw content for parser debugging, ask the user for explicit permission."
fi

exit 0
