---
name: skill-inventory-audit
description: 简洁盘点 Claude Code 的本地 skill 资产：告诉你有多少可用、从哪来、该清理什么。
---

# Claude Code Skill 盘点

一句话说明：**本机有多少 Claude Code skill 可用，从哪来，有什么问题该处理。**

## 报告会告诉你

1. **总数**：多少个用户 skill、多少个命令式 skill、装了几个插件。
2. **来源分布**：全局（`~/.claude/skills`）、项目（`~/projects/**/.claude/skills`）、下载/回收站、命令。
3. **功能分类**：图像生成、写作、代码审查、浏览器、记忆……
4. **建议处理**：按优先级列出该删的损坏别名、该清理的临时目录、重复的 skill、异常项。
5. **所有 skill 明细**：可搜索的表格。

## 运行

```bash
python3 ~/.claude/skills/skill-inventory-audit/scripts/generate_report.py
```

默认只扫 `~/.claude/skills/` 和 `~/.claude/commands/`。

### 同时扫当前项目

```bash
python3 ~/.claude/skills/skill-inventory-audit/scripts/generate_report.py --project
```

### 自动发现隐藏/项目级 skill

```bash
python3 ~/.claude/skills/skill-inventory-audit/scripts/generate_report.py --discover
```

这会从 `~` 开始递归查找所有 `.claude/skills/` 和 `.claude/commands/`，默认深度 4。

### 只扫指定范围

```bash
python3 ~/.claude/skills/skill-inventory-audit/scripts/generate_report.py \
  --discover --search-root ~/projects --maxdepth 3
```

## 输出

- Markdown：`~/.claude/skill-inventory-report.md`
- HTML：`~/.claude/skill-inventory-report.html`

用浏览器打开 HTML：

```bash
open ~/.claude/skill-inventory-report.html
```

## 配置

可以创建 `~/.config/claude-code-skill-inventory/config.json`：

```json
{
  "skill_roots": ["~/.claude/skills"],
  "command_roots": ["~/.claude/commands"]
}
```

或环境变量（`:` 分隔）：

```bash
export CLAUDE_SKILL_ROOTS="~/.claude/skills:~/projects/foo/.claude/skills"
```

CLI 参数 > 环境变量 > 配置文件 > 默认路径。

## 注意事项

- 报告默认只生成清单，不会删任何文件。
- “损坏的别名”可以直接删。
- “下载/回收站”里的 skill 根目录通常是历史副本，可以删。
- 重复名称的 skill 需要先确认主版本再删其余。
- 插件缓存对应已安装插件，不要直接删缓存，除非先卸载插件。
