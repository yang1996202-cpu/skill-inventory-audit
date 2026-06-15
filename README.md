# skill-discover

发现并盘点本机 Claude Code skill 资产：有多少可用、从哪来、该清理什么。

## 安装

```bash
# 1. 克隆到任意位置（这里以 ~/projects 为例）
git clone https://github.com/yang1996202-cpu/skill-discover.git ~/projects/skill-discover

# 2. 创建 Claude Code skill 软链接
ln -s ~/projects/skill-discover ~/.claude/skills/skill-discover
```

要求：Python 3，无第三方依赖。

## 用法

```bash
# 默认扫描 ~/.claude/skills/ 和 ~/.claude/commands/
python3 ~/.claude/skills/skill-discover/scripts/generate_report.py

# 同时扫描当前项目
python3 ~/.claude/skills/skill-discover/scripts/generate_report.py --project

# 自动发现所有隐藏/项目级 skill
python3 ~/.claude/skills/skill-discover/scripts/generate_report.py --discover

# 只扫描指定范围
python3 ~/.claude/skills/skill-discover/scripts/generate_report.py \
  --discover --search-root ~/projects --maxdepth 3
```

## 输出

- Markdown：`~/.claude/skill-discover-report.md`
- HTML：`~/.claude/skill-discover-report.html`

生成 HTML 后会自动用默认浏览器打开；不需要自动打开时加 `--no-open`：

```bash
python3 ~/.claude/skills/skill-discover/scripts/generate_report.py --no-open
```

## 配置

可以创建 `~/.config/claude-code-skill-discover/config.json`：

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
