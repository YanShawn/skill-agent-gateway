# Skill & Agent Gateway（技能与代理网关）

**Claude Code Skills 和 Agents 的动态上下文加载系统**

一个 MCP 服务器，提供智能发现、搜索和按需加载 Claude Code 技能与代理的能力。
灵感来自 [DCL Wrapper](https://github.com/bzsasson/dcl-wrapper) 的惰性加载模式。

## 问题

使用 Claude Code 配合多个扩展框架（OMC、SuperClaude、ECC、Superpowers 等）时，
你会积累 200+ 个 skills 和 100+ 个 agents。它们的描述在每次对话时全部加载到
系统提示词中，在你开始工作前就消耗了数千个 token。

## 解决方案

本网关用 6 个轻量级 MCP 工具替代「全量加载」方式：

| 工具 | 用途 |
|------|------|
| `gateway_discover` | 按分类浏览 skills/agents |
| `gateway_search` | 关键词搜索（支持中英文） |
| `gateway_load` | 加载特定 skill/agent 的详情 |
| `gateway_recommend` | 基于任务描述的推荐组合 |
| `gateway_stats` | 生态系统统计信息 |
| `gateway_rebuild_index` | 重新扫描并刷新索引 |

**对现有框架零影响** — Cursor 的 `<available_skills>`、OMC、SuperClaude 和
Superpowers 继续正常工作。网关是纯增量层。

## 快速开始

```bash
# 克隆
git clone https://github.com/<your-username>/skill-agent-gateway.git
cd skill-agent-gateway

# 一键安装（创建虚拟环境、安装依赖、构建索引）
chmod +x setup.sh
./setup.sh
```

## 使用示例

```
# 浏览分类
gateway_discover()

# 搜索（支持中文）
gateway_search(query="飞书日历")
gateway_search(query="tdd")

# 获取任务推荐
gateway_recommend(task_description="重构后端 API 并写测试")

# 加载详情
gateway_load(name="web-access", resource_type="skill")
```

## 设计原则

1. **零侵入** — 不修改任何现有 SKILL.md 或 agent 文件
2. **纯增量** — 现有 skill/agent 加载机制不受影响
3. **惰性加载** — 只在明确请求时才加载内容
4. **多源扫描** — 扫描所有已知的 skill/agent 目录
5. **智能分类** — 基于关键词的自动分类
6. **去重** — 同一 skill 在多个位置只出现一次

## 许可证

MIT
