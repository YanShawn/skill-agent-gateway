---
name: skill-agent-gateway
description: >
  MCP gateway for efficient discovery, search, and on-demand loading of
  Claude Code skills and agents. Replaces scanning 200+ definitions with
  6 lightweight tools. Zero impact on existing frameworks.
triggers:
  - gateway: gateway/网关/skill-gateway/agent-gateway
  - discover: 发现/浏览/browse/discover/有哪些skill/有哪些agent
  - search-skill: 搜索skill/find skill/search agent/查找技能
  - recommend: 推荐/recommend/哪个skill适合/which skill
  - stats: 统计/stats/多少个skill
---

# Skill & Agent Gateway

MCP-based gateway providing intelligent discovery, search, and lazy-loading
for the Claude Code skill and agent ecosystem.

## When to Use

- Finding the right skill/agent for a task
- Browsing available capabilities by category
- Getting task-based skill+agent combination recommendations
- Checking ecosystem statistics

## Available MCP Tools

All tools are provided via the `user-dcl-wrapper` or `skill-agent-gateway` MCP server.

### 1. `gateway_discover`
Browse by category. Call with no args for overview.
```
gateway_discover()                           # All categories
gateway_discover(category="lark")            # Items in Lark category
gateway_discover(resource_type="agent")      # Agents only
```

### 2. `gateway_search`
Keyword search — supports Chinese and English.
```
gateway_search(query="tdd")
gateway_search(query="飞书日历")
gateway_search(query="frontend", resource_type="skill")
```

### 3. `gateway_load`
Load details for a specific skill or agent.
```
gateway_load(name="web-access", resource_type="skill")
gateway_load(name="code-reviewer", resource_type="agent", detail_level="full")
```

### 4. `gateway_recommend`
Task-based skill + agent recommendations.
```
gateway_recommend(task_description="重构后端 API")
gateway_recommend(task_description="write a technical blog post")
```

### 5. `gateway_stats`
Ecosystem statistics and health check.

### 6. `gateway_rebuild_index`
Re-scan directories and rebuild the index.

## Architecture

- **Zero-invasion**: Does not modify any existing SKILL.md or agent files
- **Additive-only**: Existing frameworks (Cursor, OMC, SuperClaude, Superpowers) work unchanged
- **Lazy-loading**: Only loads content when explicitly requested
- **Multi-source**: Scans skills from ~/.claude/skills, ~/.agents/skills, plugin caches, etc.

## Workflow

```
gateway_discover → pick category → gateway_search → gateway_load → Read SKILL.md
```
