#!/usr/bin/env python3
"""
Skill & Agent Gateway — Dynamic Context Loading for Skills and Agents

An MCP server that provides intelligent discovery, search, and on-demand loading
of Claude Code skills and agents. Inspired by DCL Wrapper's lazy-loading pattern.

Instead of loading 200+ skill/agent definitions into context at startup,
this gateway exposes 6 lightweight tools for efficient discovery and access:

  1. gateway_discover       — Browse by category
  2. gateway_search         — Keyword search (CN/EN)
  3. gateway_load           — Load specific skill/agent details
  4. gateway_recommend      — Task-based recommendations
  5. gateway_stats          — Statistics overview
  6. gateway_rebuild_index  — Refresh index from disk

Zero-impact design: existing frameworks (Cursor <available_skills>, OMC,
SuperClaude, Superpowers) continue working unchanged.
"""

__version__ = "1.1.0"

import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, List, Tuple

from mcp.server.fastmcp import FastMCP

# ─── Constants ────────────────────────────────────────────

BASE_DIR = Path(__file__).parent
INDEX_PATH = BASE_DIR / "index.json"
CATEGORIES_PATH = BASE_DIR / "categories.json"
CONFIG_PATH = BASE_DIR / "config.json"

DEFAULT_SKILL_DIRS = [
    "~/.claude/skills",
    "~/.claude/.agents/skills",
    "~/.claude/.cursor/skills",
    "~/.cursor/skills-cursor",
    "~/.codex/skills",
    "~/.agents/skills",
]
DEFAULT_AGENT_DIRS = ["~/.claude/agents"]
DEFAULT_PLUGIN_DIRS = ["~/.claude/plugins/cache"]
SKIP_AGENT_NAMES = {"README", "MIGRATION_SUMMARY"}

mcp = FastMCP("Skill Agent Gateway")

# ─── In-memory caches ────────────────────────────────────

_index_cache: Optional[Dict] = None
_categories_cache: Optional[Dict] = None
_last_fingerprint: Optional[Dict[str, int]] = None


# ═══════════════════════════════════════════════════════════
#  Configuration & Category Helpers
# ═══════════════════════════════════════════════════════════

def _load_json(path: Path, fallback: Dict) -> Dict:
    if path.exists():
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError) as exc:
            print(f"⚠️  Could not read {path}: {exc}", file=sys.stderr)
    return fallback


def get_config() -> Dict:
    return _load_json(CONFIG_PATH, {
        "skill_dirs": DEFAULT_SKILL_DIRS,
        "agent_dirs": DEFAULT_AGENT_DIRS,
        "plugin_dirs": DEFAULT_PLUGIN_DIRS,
    })


def get_categories() -> Dict:
    global _categories_cache
    if _categories_cache is None:
        _categories_cache = _load_json(CATEGORIES_PATH, {"categories": {}})
    return _categories_cache


# ═══════════════════════════════════════════════════════════
#  Frontmatter & Metadata Extraction
# ═══════════════════════════════════════════════════════════

def parse_frontmatter(content: str) -> Tuple[Dict, str]:
    """Parse YAML-like frontmatter without requiring pyyaml."""
    if not content.startswith("---"):
        return {}, content

    parts = content.split("---", 2)
    if len(parts) < 3:
        return {}, content

    fm_text = parts[1].strip()
    body = parts[2].strip()
    metadata: Dict = {}
    current_key: Optional[str] = None
    current_lines: List[str] = []

    for line in fm_text.split("\n"):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        kv = re.match(r"^([\w][\w-]*)\s*:\s*(.*)", line)
        if kv:
            if current_key:
                metadata[current_key] = " ".join(current_lines).strip()
            current_key = kv.group(1)
            val = kv.group(2).strip()
            if val == ">" or val == "|":
                val = ""
            current_lines = [val] if val else []
        elif current_key and (line.startswith("  ") or line.startswith("\t")):
            current_lines.append(stripped)
        elif current_key and stripped.startswith("- "):
            current_lines.append(stripped)

    if current_key:
        metadata[current_key] = " ".join(current_lines).strip()

    return metadata, body


def extract_description(content: str, max_len: int = 200) -> str:
    metadata, body = parse_frontmatter(content)

    if desc := metadata.get("description"):
        desc = re.sub(r"\s+", " ", desc).strip()
        return desc[:max_len] + "..." if len(desc) > max_len else desc

    for line in body.split("\n"):
        line = line.strip()
        if (
            line
            and not line.startswith("#")
            and not line.startswith("```")
            and not line.startswith("|")
            and not line.startswith("---")
        ):
            return line[:max_len] + "..." if len(line) > max_len else line

    return "No description available"


def extract_triggers(content: str) -> List[str]:
    metadata, _ = parse_frontmatter(content)
    raw = metadata.get("triggers", "")
    if not raw:
        return []
    tokens = re.findall(r"[\w\u4e00-\u9fff]{2,}", raw)
    return list(dict.fromkeys(t.lower() for t in tokens))


def extract_keywords(name: str, description: str) -> List[str]:
    text = f"{name} {description}".lower()
    tokens = re.findall(r"[a-z\u4e00-\u9fff]{2,}", text)
    stopwords = {"the", "and", "for", "with", "this", "that", "from", "use", "when"}
    return list(dict.fromkeys(t for t in tokens if t not in stopwords))[:20]


# ═══════════════════════════════════════════════════════════
#  Auto-Categorization
# ═══════════════════════════════════════════════════════════

def auto_categorize(name: str, description: str, triggers: List[str]) -> str:
    cats = get_categories().get("categories", {})
    text = f"{name} {description} {' '.join(triggers)}".lower()

    best, best_score = "other", 0
    for cat_name, cat_info in cats.items():
        score = sum(1 for kw in cat_info.get("keywords", []) if kw.lower() in text)
        if score > best_score:
            best_score = score
            best = cat_name

    return best


# ═══════════════════════════════════════════════════════════
#  File Scanning
# ═══════════════════════════════════════════════════════════

def _detect_source(path: str) -> str:
    p = path.lower()
    if "/plugins/cache/" in p:
        return "plugin"
    if "/.agents/" in p:
        return "ecc"
    if "/codex/" in p:
        return "codex"
    if "/.cursor/" in p or "/skills-cursor/" in p:
        return "cursor"
    if "/agents/" in p and "/skills/" not in p:
        return "agent-def"
    return "primary"


def scan_skill_file(path: Path) -> Optional[Dict]:
    try:
        content = path.read_text(encoding="utf-8", errors="ignore")
        name = path.parent.name
        desc = extract_description(content)
        triggers = extract_triggers(content)
        return {
            "name": name,
            "path": str(path),
            "description": desc,
            "category": auto_categorize(name, desc, triggers),
            "triggers": triggers,
            "keywords": extract_keywords(name, desc),
            "source": _detect_source(str(path)),
            "type": "skill",
        }
    except Exception as exc:
        print(f"⚠️  scan_skill_file({path}): {exc}", file=sys.stderr)
        return None


def scan_agent_file(path: Path) -> Optional[Dict]:
    cfg = get_config()
    skip = set(cfg.get("skip_agent_names", SKIP_AGENT_NAMES))
    try:
        name = path.stem
        if name in skip or name.endswith(".ecc"):
            return None
        content = path.read_text(encoding="utf-8", errors="ignore")
        desc = extract_description(content)
        return {
            "name": name,
            "path": str(path),
            "description": desc,
            "category": auto_categorize(name, desc, []),
            "triggers": [],
            "keywords": extract_keywords(name, desc),
            "source": _detect_source(str(path)),
            "type": "agent",
        }
    except Exception as exc:
        print(f"⚠️  scan_agent_file({path}): {exc}", file=sys.stderr)
        return None


# ═══════════════════════════════════════════════════════════
#  File Fingerprinting (lightweight change detection)
# ═══════════════════════════════════════════════════════════

def _compute_fingerprint() -> Dict[str, int]:
    """Count files in each scanned directory — O(readdir), no content reads."""
    config = get_config()
    fp: Dict[str, int] = {}

    for d in config.get("skill_dirs", DEFAULT_SKILL_DIRS):
        dp = Path(os.path.expanduser(d))
        if dp.exists():
            fp[d] = sum(1 for _ in dp.rglob("SKILL.md"))

    for d in config.get("plugin_dirs", DEFAULT_PLUGIN_DIRS):
        dp = Path(os.path.expanduser(d))
        if dp.exists():
            fp[d] = sum(1 for _ in dp.rglob("SKILL.md"))

    for d in config.get("agent_dirs", DEFAULT_AGENT_DIRS):
        dp = Path(os.path.expanduser(d))
        if dp.exists():
            fp[d] = sum(1 for _ in dp.glob("*.md"))

    return fp


def _fingerprint_changed(stored: Optional[Dict[str, int]]) -> bool:
    """Return True when the on-disk file count differs from *stored*."""
    if stored is None:
        return True
    return _compute_fingerprint() != stored


# ═══════════════════════════════════════════════════════════
#  Index Build / Load / Save
# ═══════════════════════════════════════════════════════════

def build_index() -> Dict:
    config = get_config()
    skills: List[Dict] = []
    agents: List[Dict] = []
    seen_skills: set = set()
    seen_agents: set = set()

    skill_dirs = config.get("skill_dirs", DEFAULT_SKILL_DIRS)
    for d in skill_dirs:
        dp = Path(os.path.expanduser(d))
        if not dp.exists():
            continue
        for sm in dp.rglob("SKILL.md"):
            sn = sm.parent.name
            if sn in seen_skills:
                continue
            if entry := scan_skill_file(sm):
                skills.append(entry)
                seen_skills.add(sn)

    for d in config.get("plugin_dirs", DEFAULT_PLUGIN_DIRS):
        dp = Path(os.path.expanduser(d))
        if not dp.exists():
            continue
        for sm in dp.rglob("SKILL.md"):
            sn = sm.parent.name
            if sn in seen_skills:
                continue
            if entry := scan_skill_file(sm):
                skills.append(entry)
                seen_skills.add(sn)

    for d in config.get("agent_dirs", DEFAULT_AGENT_DIRS):
        dp = Path(os.path.expanduser(d))
        if not dp.exists():
            continue
        for am in dp.glob("*.md"):
            an = am.stem
            if an in seen_agents:
                continue
            if entry := scan_agent_file(am):
                agents.append(entry)
                seen_agents.add(an)

    return {
        "version": __version__,
        "generated_at": datetime.now().isoformat(),
        "total_skills": len(skills),
        "total_agents": len(agents),
        "file_fingerprint": _compute_fingerprint(),
        "skills": sorted(skills, key=lambda x: x["name"]),
        "agents": sorted(agents, key=lambda x: x["name"]),
    }


def save_index(index: Dict) -> None:
    with open(INDEX_PATH, "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=2)


def load_index() -> Dict:
    """Load index with automatic change detection.

    On every call the on-disk file counts are compared to the stored
    fingerprint.  If any directory gained or lost files the index is
    silently rebuilt — no manual ``gateway_rebuild_index`` needed.
    """
    global _index_cache, _last_fingerprint

    if _index_cache is not None:
        if not _fingerprint_changed(_last_fingerprint):
            return _index_cache
        print("🔄 File change detected — rebuilding index …", file=sys.stderr)
        _index_cache = build_index()
        _last_fingerprint = _index_cache.get("file_fingerprint")
        save_index(_index_cache)
        print(
            f"✅ Index refreshed: {_index_cache['total_skills']} skills, "
            f"{_index_cache['total_agents']} agents",
            file=sys.stderr,
        )
        return _index_cache

    if INDEX_PATH.exists():
        try:
            with open(INDEX_PATH, encoding="utf-8") as f:
                _index_cache = json.load(f)
            stored_fp = _index_cache.get("file_fingerprint")
            if _fingerprint_changed(stored_fp):
                print("🔄 Stale index detected — rebuilding …", file=sys.stderr)
                _index_cache = build_index()
                save_index(_index_cache)
                print(
                    f"✅ Index refreshed: {_index_cache['total_skills']} skills, "
                    f"{_index_cache['total_agents']} agents",
                    file=sys.stderr,
                )
            _last_fingerprint = _index_cache.get("file_fingerprint")
            return _index_cache
        except (json.JSONDecodeError, OSError):
            pass

    print("ℹ️  Index not found — building from disk …", file=sys.stderr)
    _index_cache = build_index()
    _last_fingerprint = _index_cache.get("file_fingerprint")
    save_index(_index_cache)
    print(
        f"✅ Index built: {_index_cache['total_skills']} skills, "
        f"{_index_cache['total_agents']} agents",
        file=sys.stderr,
    )
    return _index_cache


# ═══════════════════════════════════════════════════════════
#  Search Engine
# ═══════════════════════════════════════════════════════════

def _score_item(query_tokens: List[str], item: Dict) -> int:
    name_l = item["name"].lower()
    desc_l = item.get("description", "").lower()
    triggers = [t.lower() for t in item.get("triggers", [])]
    keywords = [k.lower() for k in item.get("keywords", [])]
    cat_l = item.get("category", "").lower()

    score = 0
    for tok in query_tokens:
        if tok == name_l:
            score += 25
        elif tok in name_l:
            score += 12
        if any(tok in t or t in tok for t in triggers):
            score += 18
        if tok in keywords:
            score += 8
        if tok in desc_l:
            score += 5
        if tok == cat_l:
            score += 10
    return score


def search_items(query: str, items: List[Dict], limit: int = 10) -> List[Dict]:
    tokens = re.findall(r"[\w\u4e00-\u9fff]+", query.lower())
    if not tokens:
        return []
    scored = [(s, it) for it in items if (s := _score_item(tokens, it)) > 0]
    scored.sort(key=lambda x: x[0], reverse=True)
    return [it for _, it in scored[:limit]]


# ═══════════════════════════════════════════════════════════
#  MCP Tools
# ═══════════════════════════════════════════════════════════

@mcp.tool()
def gateway_discover(category: str = "", resource_type: str = "") -> str:
    """
    Browse available skills and agents by category.
    Call with no arguments to see all categories with counts.

    Args:
        category: Category name to list items in.
                  Leave empty to see the category overview.
                  Values: development, architecture, testing, review,
                  security, research, communication, devops, orchestration,
                  lark, language, platform, planning, learning, business, other
        resource_type: Optional filter — 'skill' or 'agent'.
    """
    index = load_index()
    pool = index.get("skills", []) + index.get("agents", [])

    if resource_type in ("skill", "agent"):
        pool = [i for i in pool if i["type"] == resource_type]

    cats = get_categories().get("categories", {})

    if not category:
        buckets: Dict[str, Dict[str, int]] = {}
        for item in pool:
            c = item.get("category", "other")
            buckets.setdefault(c, {"skill": 0, "agent": 0})[item["type"]] += 1

        lines = ["📂 Available Categories:\n"]
        for cname in sorted(buckets):
            info = cats.get(cname, {})
            label = info.get("label", cname)
            desc = info.get("description", "")
            s, a = buckets[cname]["skill"], buckets[cname]["agent"]
            lines.append(f"  [{cname}]  {label}  —  {s} skills, {a} agents")
            if desc:
                lines.append(f"      {desc}")
        lines.append(
            f"\nTotal: {index.get('total_skills', 0)} skills, "
            f"{index.get('total_agents', 0)} agents"
        )
        lines.append("\n→ gateway_discover(category='<name>') to list items")
        return "\n".join(lines)

    items = [i for i in pool if i.get("category") == category]
    if not items:
        return f"No items in category '{category}'."

    label = cats.get(category, {}).get("label", category)
    lines = [f"📂 {label} — {len(items)} items:\n"]
    for it in sorted(items, key=lambda x: (x["type"], x["name"])):
        icon = "🔧" if it["type"] == "skill" else "🤖"
        lines.append(f"  {icon} [{it['type']}] {it['name']}")
        lines.append(f"      {it['description'][:100]}")
    lines.append("\n→ gateway_load(name='…', resource_type='skill|agent') for details")
    return "\n".join(lines)


@mcp.tool()
def gateway_search(query: str, resource_type: str = "", limit: int = 10) -> str:
    """
    Search skills and agents by keyword (Chinese & English supported).

    Args:
        query: Keyword(s) — e.g. 'tdd', '测试', 'frontend', '飞书日历'
        resource_type: 'skill', 'agent', or '' for both.
        limit: Max results (default 10).
    """
    index = load_index()
    pool: List[Dict] = []
    if resource_type != "agent":
        pool.extend(index.get("skills", []))
    if resource_type != "skill":
        pool.extend(index.get("agents", []))

    results = search_items(query, pool, limit)
    if not results:
        return f"No results for '{query}'."

    lines = [f"🔍 '{query}' — {len(results)} matches:\n"]
    for i, it in enumerate(results, 1):
        icon = "🔧" if it["type"] == "skill" else "🤖"
        cat = it.get("category", "")
        lines.append(f"  {i}. {icon} {it['name']}  [{cat}]")
        lines.append(f"     {it['description'][:120]}")
    lines.append("\n→ gateway_load(name='…') to view details")
    return "\n".join(lines)


@mcp.tool()
def gateway_load(name: str, resource_type: str = "skill", detail_level: str = "summary") -> str:
    """
    Load information about a specific skill or agent.

    Args:
        name: Skill or agent name.
        resource_type: 'skill' or 'agent'.
        detail_level: 'summary' (default) or 'full' (reads the complete file).
    """
    index = load_index()
    bucket = "skills" if resource_type == "skill" else "agents"
    items = index.get(bucket, [])

    item = next((i for i in items if i["name"] == name), None)
    if not item:
        item = next(
            (i for i in items if name.lower() in i["name"].lower()),
            None,
        )
    if not item:
        all_items = index.get("skills", []) + index.get("agents", [])
        item = next((i for i in all_items if i["name"] == name), None)

    if not item:
        return f"'{name}' not found. Use gateway_search('{name}') to locate it."

    icon = "🔧" if item["type"] == "skill" else "🤖"
    lines = [
        f"{icon} {item['name']}  ({item['type']})",
        "=" * 50,
        f"Category:    {item.get('category', 'other')}",
        f"Source:      {item.get('source', 'unknown')}",
        f"Description: {item['description']}",
    ]
    if item.get("triggers"):
        lines.append(f"Triggers:    {', '.join(item['triggers'])}")
    if item.get("keywords"):
        lines.append(f"Keywords:    {', '.join(item['keywords'][:10])}")
    lines.append(f"Path:        {item['path']}")

    if detail_level == "full":
        try:
            content = Path(item["path"]).read_text(encoding="utf-8", errors="ignore")
            lines.append(f"\n{'─' * 50}")
            lines.append("Full Content:")
            lines.append(f"{'─' * 50}\n")
            lines.append(content)
        except OSError as exc:
            lines.append(f"\n⚠️  Could not read file: {exc}")
    else:
        lines.append(f"\n→ Read tool on: {item['path']}")
        lines.append(
            f"→ gateway_load(name='{item['name']}', resource_type='{item['type']}', "
            "detail_level='full')"
        )

    return "\n".join(lines)


@mcp.tool()
def gateway_recommend(task_description: str, limit: int = 5) -> str:
    """
    Recommend skill + agent combinations for a task.

    Args:
        task_description: What you want to do
            (e.g. 'refactor backend API', '写技术文章', 'debug memory leak')
        limit: Max recommendations per type (default 5).
    """
    index = load_index()
    skill_hits = search_items(task_description, index.get("skills", []), limit)
    agent_hits = search_items(task_description, index.get("agents", []), limit)

    if not skill_hits and not agent_hits:
        return f"No recommendations for '{task_description}'. Try broader keywords."

    lines = [f"💡 Recommendations for: {task_description}\n"]

    if skill_hits:
        lines.append("Recommended Skills:")
        for i, s in enumerate(skill_hits, 1):
            lines.append(f"  {i}. 🔧 {s['name']}  [{s.get('category','')}]")
            lines.append(f"     {s['description'][:100]}")

    if agent_hits:
        lines.append("\nRecommended Agents:")
        for i, a in enumerate(agent_hits, 1):
            lines.append(f"  {i}. 🤖 {a['name']}  [{a.get('category','')}]")
            lines.append(f"     {a['description'][:100]}")

    if skill_hits and agent_hits:
        lines.append("\n📋 Suggested Workflow:")
        lines.append(f"  1. Load skill → Read {skill_hits[0]['path']}")
        lines.append(
            f"  2. Delegate  → Task(subagent_type='{agent_hits[0]['name']}', …)"
        )

    return "\n".join(lines)


@mcp.tool()
def gateway_stats() -> str:
    """Get statistics about the skill & agent ecosystem."""
    index = load_index()
    skills = index.get("skills", [])
    agents = index.get("agents", [])
    cats = get_categories().get("categories", {})

    cat_dist: Dict[str, Dict[str, int]] = {}
    for item in skills + agents:
        c = item.get("category", "other")
        cat_dist.setdefault(c, {"skill": 0, "agent": 0})[item["type"]] += 1

    src_dist: Dict[str, int] = {}
    for item in skills + agents:
        s = item.get("source", "unknown")
        src_dist[s] = src_dist.get(s, 0) + 1

    lines = [
        "📊 Skill & Agent Gateway Statistics",
        "=" * 50,
        f"Total Skills:  {len(skills)}",
        f"Total Agents:  {len(agents)}",
        f"Index Version: {index.get('version', '?')}",
        f"Generated At:  {index.get('generated_at', '?')}",
        "",
        "Category Distribution:",
    ]
    for cname in sorted(cat_dist):
        label = cats.get(cname, {}).get("label", cname)
        s, a = cat_dist[cname]["skill"], cat_dist[cname]["agent"]
        lines.append(f"  {label}: {s}S / {a}A")

    lines.append("\nSource Distribution:")
    for src, cnt in sorted(src_dist.items()):
        lines.append(f"  {src}: {cnt}")

    return "\n".join(lines)


@mcp.tool()
def gateway_rebuild_index() -> str:
    """Rebuild the skill/agent index by re-scanning all configured directories."""
    global _index_cache, _last_fingerprint
    _index_cache = build_index()
    _last_fingerprint = _index_cache.get("file_fingerprint")
    save_index(_index_cache)
    return (
        f"✅ Index rebuilt!\n"
        f"   Skills: {_index_cache['total_skills']}\n"
        f"   Agents: {_index_cache['total_agents']}\n"
        f"   At:     {_index_cache['generated_at']}"
    )


# ═══════════════════════════════════════════════════════════
#  Entry Point
# ═══════════════════════════════════════════════════════════

if __name__ == "__main__":
    load_index()
    mcp.run()
