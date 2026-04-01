#!/usr/bin/env bash
# Skill & Agent Gateway — Setup Script
# Creates venv, installs dependencies, builds index, registers MCP server.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV_DIR="$SCRIPT_DIR/.venv"
PYTHON="${PYTHON:-python3}"

echo "═══════════════════════════════════════════════"
echo "  Skill & Agent Gateway — Setup"
echo "═══════════════════════════════════════════════"
echo ""

# 1. Create virtual environment
if [ ! -d "$VENV_DIR" ]; then
  echo "📦 Creating virtual environment …"
  "$PYTHON" -m venv "$VENV_DIR"
else
  echo "✅ Virtual environment exists"
fi

# 2. Install dependencies
echo "📦 Installing dependencies …"
"$VENV_DIR/bin/pip" install -q --upgrade pip
"$VENV_DIR/bin/pip" install -q -r "$SCRIPT_DIR/requirements.txt"

# 3. Build index
echo "🔄 Building skill/agent index …"
"$VENV_DIR/bin/python" "$SCRIPT_DIR/indexer.py" --stats

# 4. Install SKILL.md
SKILL_DIR="$HOME/.claude/skills/skill-agent-gateway"
if [ ! -d "$SKILL_DIR" ]; then
  mkdir -p "$SKILL_DIR"
fi
cp "$SCRIPT_DIR/SKILL.md" "$SKILL_DIR/SKILL.md"
echo "✅ SKILL.md installed → $SKILL_DIR/SKILL.md"

# 5. Show MCP config snippet
GATEWAY_CMD="$VENV_DIR/bin/python"
GATEWAY_ARGS="$SCRIPT_DIR/gateway.py"

echo ""
echo "═══════════════════════════════════════════════"
echo "  Add to your MCP configuration:"
echo "═══════════════════════════════════════════════"
echo ""
echo "Claude Code (~/.claude.json):"
echo "  \"skill-agent-gateway\": {"
echo "    \"command\": \"$GATEWAY_CMD\","
echo "    \"args\": [\"$GATEWAY_ARGS\"],"
echo "    \"env\": {}"
echo "  }"
echo ""
echo "Cursor (~/.cursor/mcp.json):"
echo "  \"skill-agent-gateway\": {"
echo "    \"command\": \"$GATEWAY_CMD\","
echo "    \"args\": [\"$GATEWAY_ARGS\"],"
echo "    \"env\": {}"
echo "  }"
echo ""
echo "✅ Setup complete!"
