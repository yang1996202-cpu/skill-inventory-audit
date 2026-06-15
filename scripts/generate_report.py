#!/usr/bin/env python3
"""
Generate a concise Claude Code skill inventory report.

Tells the user:
  - how many skills are actually usable
  - where they come from
  - what needs cleanup
  - what actions to take
"""

import argparse
import html
import json
import os
import re
import webbrowser
from datetime import datetime
from pathlib import Path

DEFAULT_CONFIG_PATH = Path.home() / ".config" / "claude-code-skill-discover" / "config.json"
HOME = Path.home()

CATEGORY_RULES = [
    (["image", "illustration", "screenshot", "seedream", "glm-image", "mirrorstage",
      "picgo", "文生图", "生图", "image-gen"], "图像生成"),
    (["browse", "browser", "chrome", "headless", "scrape", "web-access", "爬虫",
      "web-search", "tavily", "exa"], "浏览器/爬虫/搜索"),
    (["write", "writer", "blog", "copywriting", "content", "social", "seo", "paper",
      "prd", "文案", "写作", "opportunity", "document-generate", "document-release"], "写作/内容"),
    (["code", "debug", "qa", "fix", "refactor", "github", "gh-search", "programming",
      "review", "devex", "eng-review", "code-review", "explain-code", "test-runner"], "代码/审查"),
    (["lark", "feishu", "飞书"], "飞书/Lark"),
    (["memory", "nmem", "context", "handoff", "remember", "distill", "search-memory",
      "read-working-memory", "save-thread", "save-handoff"], "记忆/上下文"),
    (["design", "html", "ui", "ux", "pptx", "pdf", "排版", "shotgun"], "设计/HTML"),
    (["deploy", "ship", "land", "setup", "docker", "devops", "land-and-deploy"], "部署/DevOps"),
    (["ios", "swiftui"], "iOS"),
    (["agent", "autoplan", "workflow", "plan", "retro", "pair-agent", "browser-agent"], "Agent/工作流"),
    (["security", "guard", "audit", "cso"], "安全/审计"),
    (["learn", "explain", "concept", "feynman"], "学习/解释"),
    (["investigate", "research", "search"], "研究/调查"),
    (["wechat", "微信"], "微信"),
]


def expand(path: str) -> Path:
    return Path(path).expanduser().resolve()


def read_config(config_path: Path) -> dict:
    if not config_path.exists():
        return {}
    try:
        return json.loads(config_path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def env_roots(var_name: str) -> list[str]:
    value = os.environ.get(var_name, "")
    return [p.strip() for p in value.split(os.pathsep) if p.strip()]


def read_skill_description(skill_md: Path) -> str:
    if not skill_md.is_file():
        return ""
    text = skill_md.read_text(encoding="utf-8", errors="ignore")
    if not text.startswith("---"):
        return ""
    end = text.find("---", 3)
    if end == -1:
        return ""
    frontmatter = text[3:end]
    m = re.search(r"^description:\s*(.+)$", frontmatter, re.MULTILINE)
    return m.group(1).strip() if m else ""


def infer_category(name: str, description: str) -> str:
    text = f"{name} {description}".lower()
    for keywords, label in CATEGORY_RULES:
        if any(kw in text for kw in keywords):
            return label
    return "其他"


def discover_claude_roots(search_root: Path, maxdepth: int):
    skill_roots, command_roots = [], []
    if not search_root.exists():
        return skill_roots, command_roots
    for root, dirs, _files in os.walk(search_root):
        depth = root.count(os.sep) - str(search_root).count(os.sep)
        if depth >= maxdepth:
            del dirs[:]
            continue
        if os.path.basename(root) == ".claude":
            if (Path(root) / "skills").is_dir():
                skill_roots.append(Path(root) / "skills")
            if (Path(root) / "commands").is_dir():
                command_roots.append(Path(root) / "commands")
    return skill_roots, command_roots


def scan_user_skills(skill_roots: list[Path]):
    skills, anomalies = [], []
    seen = set()
    for root in skill_roots:
        if not root.exists():
            continue
        for name in sorted([n for n in os.listdir(root) if not n.startswith(".") and n != ".DS_Store"]):
            path = root / name
            key = str(path.resolve())
            if key in seen:
                continue
            seen.add(key)
            if path.is_symlink():
                skills.append({
                    "name": name, "root": str(root), "type": "symlink",
                    "path": str(path), "target": os.readlink(path),
                    "broken": not path.exists(), "description": "", "category": "其他",
                })
                continue
            if not path.is_dir():
                anomalies.append({"name": name, "root": str(root), "reason": "非目录文件"})
                continue
            skill_md = path / "SKILL.md"
            if skill_md.exists():
                desc = read_skill_description(skill_md)
                skills.append({
                    "name": name, "root": str(root), "type": "user_skill",
                    "path": str(path), "target": "", "broken": False,
                    "description": desc, "category": infer_category(name, desc),
                })
            else:
                anomalies.append({"name": name, "root": str(root), "reason": "目录下无 SKILL.md"})
    return skills, anomalies


def scan_command_skills(command_roots: list[Path]):
    skills, seen = [], set()
    for root in command_roots:
        if not root.exists():
            continue
        for name in sorted([n for n in os.listdir(root) if n.endswith(".md")]):
            path = root / name
            key = str(path.resolve())
            if key in seen:
                continue
            seen.add(key)
            skills.append({
                "name": name[:-3], "root": str(root), "path": str(path),
                "category": infer_category(name[:-3], ""),
            })
    return skills


def read_installed_plugins(installed_plugins_file: Path):
    if not installed_plugins_file.exists():
        return []
    try:
        data = json.loads(installed_plugins_file.read_text(encoding="utf-8"))
    except Exception:
        return []
    plugins = []
    for plugin_id, entries in data.get("plugins", {}).items():
        if isinstance(entries, list):
            info = entries[0]
        elif isinstance(entries, dict):
            info = entries
        else:
            continue
        plugins.append({
            "id": plugin_id,
            "marketplace": plugin_id.split("@")[-1] if "@" in plugin_id else "",
            "install_path": info.get("installPath", ""),
            "version": info.get("version", ""),
        })
    return plugins


def scan_plugin_cache(cache_dir: Path):
    results = {}
    if not cache_dir.exists():
        return results
    for marketplace_dir in sorted([d for d in cache_dir.iterdir() if d.is_dir()]):
        plugins = []
        for plugin_dir in sorted([d for d in marketplace_dir.iterdir() if d.is_dir()]):
            versions = sorted([d.name for d in plugin_dir.iterdir() if d.is_dir()])
            plugins.append({"name": plugin_dir.name, "path": str(plugin_dir), "versions": versions})
        if plugins:
            results[marketplace_dir.name] = plugins
    return results


def source_label(root: str) -> str:
    r = root.lower()
    if "/projects/" in r:
        return "项目"
    if "/.trash/" in r or "/downloads/" in r or "/tmp/" in r:
        return "下载/回收站"
    if "/.claude/skills" in r or "/.claude/commands" in r:
        return "全局"
    return "其他"


def action_items_html(a: dict, h) -> str:
    items = []
    if a.get("paths"):
        for p in a["paths"]:
            items.append(f'<li><code>{h(p)}</code></li>')
    if a.get("duplicate_map"):
        for name, roots in a["duplicate_map"].items():
            roots_html = "，".join(f'<code>{h(r)}</code>' for r in roots)
            items.append(f'<li><strong>{h(name)}</strong> — {roots_html}</li>')
    if a.get("names"):
        for name in a["names"]:
            items.append(f'<li><strong>{h(name)}</strong> — 出现在多个目录</li>')
    if a.get("items"):
        for it in a["items"]:
            items.append(f'<li>{h(it["name"])} — <code>{h(it["root"])}</code> — {h(it["reason"])}</li>')
    if not items:
        return ""
    return f'<ul class="action-items">{"".join(items)}</ul>'


def root_details_html(data: dict, h) -> str:
    roots = sorted(set(data["skill_roots"] + data["command_roots"]))
    by_source: dict[str, list[str]] = {}
    for r in roots:
        by_source.setdefault(source_label(r), []).append(r)

    parts = []
    for label in ["全局", "项目", "下载/回收站", "其他", "命令"]:
        if label not in by_source:
            continue
        parts.append(f'<details class="source-group"><summary><strong>{h(label)}</strong>（{len(by_source[label])} 个目录）</summary>')
        for r in sorted(by_source[label]):
            us = [s for s in data["user_skills"] if s["root"] == r]
            cs = [s for s in data["command_skills"] if s["root"] == r]
            count = len(us) + len(cs)
            parts.append(f'<details class="root-group"><summary><code>{h(r)}</code>（{count}）</summary>')
            if us or cs:
                parts.append('<table><thead><tr><th>名称</th><th>类型</th><th>路径/目标</th><th>描述</th></tr></thead><tbody>')
                for s in us:
                    kind = "别名" if s["type"] == "symlink" else "用户 Skill"
                    if s.get("broken"):
                        kind += "（损坏）"
                    path_cell = f'<code>{h(s["target"])}</code>' if s["type"] == "symlink" else f'<code>{h(s["path"])}</code>'
                    desc = h(s["description"][:80]) if s.get("description") else "-"
                    parts.append(f'<tr><td>{h(s["name"])}</td><td>{kind}</td><td>{path_cell}</td><td>{desc}</td></tr>')
                for s in cs:
                    parts.append(f'<tr><td>{h(s["name"])}</td><td>命令</td><td><code>{h(s["path"])}</code></td><td>-</td></tr>')
                parts.append('</tbody></table>')
            else:
                parts.append('<p class="empty">该目录下没有识别到 skill。</p>')
            parts.append('</details>')
        parts.append('</details>')
    return "\n".join(parts)


def analyze_data(data: dict) -> dict:
    user_skills = data["user_skills"]
    anomalies = data["anomalies"]

    real_count = sum(1 for s in user_skills if s["type"] == "user_skill")
    alias_count = sum(1 for s in user_skills if s["type"] == "symlink")
    broken_count = sum(1 for s in user_skills if s["type"] == "symlink" and s.get("broken"))

    source_counts = {"全局": 0, "项目": 0, "下载/回收站": 0, "其他": 0}
    for s in user_skills:
        source_counts[source_label(s["root"])] += 1
    source_counts["命令"] = len(data["command_skills"])

    categories: dict[str, int] = {}
    for s in user_skills:
        if s["type"] == "symlink":
            continue
        cat = s.get("category", "其他")
        categories[cat] = categories.get(cat, 0) + 1
    for s in data["command_skills"]:
        cat = s.get("category", "其他")
        categories[cat] = categories.get(cat, 0) + 1

    name_to_roots: dict[str, list[str]] = {}
    for s in user_skills:
        name_to_roots.setdefault(s["name"], []).append(s["root"])
    duplicate_names = {name: roots for name, roots in name_to_roots.items() if len(roots) > 1}

    broken_aliases = [s for s in user_skills if s["type"] == "symlink" and s.get("broken")]
    suspicious_roots = [
        r for r in data["skill_roots"] + data["command_roots"]
        if any(p in r.lower() for p in [".trash", "/downloads/", "/tmp/", "node_modules"])
    ]

    actions = []
    if broken_aliases:
        actions.append({
            "level": "高",
            "title": f"删除 {len(broken_aliases)} 个损坏的 skill 别名",
            "detail": "这些 symlink 指向的目标已不存在，留着只会占用扫描结果。",
            "paths": [s["path"] for s in broken_aliases],
        })
    if suspicious_roots:
        actions.append({
            "level": "高",
            "title": f"清理 {len(suspicious_roots)} 个临时/下载/回收站里的 skill 根目录",
            "detail": "这些目录通常是历史副本或误拖进去的项目，不建议作为正式 skill 来源。",
            "paths": suspicious_roots,
        })
    if duplicate_names:
        actions.append({
            "level": "中",
            "title": f"检查 {len(duplicate_names)} 个重复名称的 skill",
            "detail": "同一个 skill 名称出现在多个根目录，确认哪份是主版本后删除其余。",
            "duplicate_map": duplicate_names,
        })
    if anomalies:
        actions.append({
            "level": "中",
            "title": f"处理 {len(anomalies)} 个异常项",
            "detail": "非目录文件或缺少 SKILL.md 的目录，无法被 Claude Code 识别为 skill。",
            "items": anomalies,
        })
    if not actions:
        actions.append({"level": "低", "title": "当前没有需要处理的问题", "detail": "", "paths": []})

    return {
        "real_count": real_count,
        "alias_count": alias_count,
        "broken_count": broken_count,
        "command_count": len(data["command_skills"]),
        "installed_count": len(data["installed_plugins"]),
        "anomaly_count": len(anomalies),
        "source_counts": source_counts,
        "categories": dict(sorted(categories.items(), key=lambda x: -x[1])),
        "duplicate_names": duplicate_names,
        "broken_aliases": broken_aliases,
        "suspicious_roots": suspicious_roots,
        "actions": actions,
    }


def render_markdown(data, analysis):
    lines = [
        "# Claude Code Skill 盘点",
        "",
        f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        f"本机共有 **{analysis['real_count']}** 个可用的用户 skill，**{analysis['command_count']}** 个命令式 skill，**{analysis['installed_count']}** 个已安装插件。",
        "",
        "## 建议处理",
        "",
    ]
    for a in analysis["actions"]:
        lines.append(f"- **{a['level']}**：{a['title']} — {a['detail']}")
        if a.get("paths"):
            for p in a["paths"]:
                lines.append(f"  - `{p}`")
        if a.get("duplicate_map"):
            for name, roots in a["duplicate_map"].items():
                lines.append(f"  - `{name}`（重复）— {', '.join(roots)}")
        if a.get("names"):
            for name in a["names"]:
                lines.append(f"  - `{name}`（重复）")
        if a.get("items"):
            for it in a["items"]:
                lines.append(f"  - `{it['name']}` @ `{it['root']}` — {it['reason']}")
    lines.append("")

    lines += ["## 来源分布", ""]
    lines.append("| 来源 | 数量 |")
    lines.append("|---|---:|")
    for src, count in analysis["source_counts"].items():
        lines.append(f"| {src} | {count} |")
    lines.append("")

    lines += ["## 来源详情", ""]
    roots = sorted(set(data["skill_roots"] + data["command_roots"]))
    for r in roots:
        label = source_label(r)
        lines.append(f"### {label} — `{r}`")
        us = [s for s in data["user_skills"] if s["root"] == r]
        cs = [s for s in data["command_skills"] if s["root"] == r]
        if not us and not cs:
            lines.append("- （无 skill）")
        for s in us:
            status = "别名" if s["type"] == "symlink" else "用户 Skill"
            if s.get("broken"):
                status += "（损坏）"
            extra = f" -> `{s['target']}`" if s["type"] == "symlink" else ""
            desc = (s["description"] or "")[:60]
            lines.append(f"- `{s['name']}` [{status}]{extra} — {desc}")
        for s in cs:
            lines.append(f"- `{s['name']}` [命令] — `{s['path']}`")
        lines.append("")

    lines += ["## 功能分类", ""]
    lines.append("| 分类 | 数量 |")
    lines.append("|---|---:|")
    for cat, count in analysis["categories"].items():
        lines.append(f"| {cat} | {count} |")
    lines.append("")

    if data["installed_plugins"]:
        lines += ["## 已安装插件", ""]
        lines.append("| 插件 | 来源 | 版本 |")
        lines.append("|---|---|---|")
        for p in data["installed_plugins"]:
            lines.append(f"| {p['id']} | {p['marketplace']} | {p['version']} |")
        lines.append("")

    if analysis["anomaly_count"]:
        lines += ["## 异常项", ""]
        lines.append("| 名称 | 位置 | 原因 |")
        lines.append("|---|---|---|")
        for a in data["anomalies"]:
            lines.append(f"| {a['name']} | `{a['root']}` | {a['reason']} |")
        lines.append("")

    lines += ["## 所有 Skill", ""]
    lines.append("| 名称 | 来源 | 分类 | 状态 | 描述 |")
    lines.append("|---|---|---|---|---|")
    for s in data["user_skills"]:
        desc = (s["description"] or "")[:40]
        status = "别名" if s["type"] == "symlink" else "可用"
        if s.get("broken"):
            status += "（损坏）"
        lines.append(f"| {s['name']} | {source_label(s['root'])} | {s.get('category','其他')} | {status} | {desc} |")
    for s in data["command_skills"]:
        lines.append(f"| {s['name']} | 命令 | {s.get('category','其他')} | 可用 | - |")

    return "\n".join(lines)


def render_html(data, analysis):
    def h(s):
        return html.escape(str(s))

    total_skills = analysis["real_count"] + analysis["command_count"]

    # Source bars
    max_src = max(analysis["source_counts"].values()) or 1
    source_bars = ""
    for src, count in analysis["source_counts"].items():
        pct = count / max_src * 100
        source_bars += f"""
        <div class="bar-row">
          <span class="bar-label">{h(src)}</span>
          <div class="bar-wrap"><div class="bar" style="width:{pct}%"></div></div>
          <span class="bar-count">{count}</span>
        </div>"""

    # Root-level details
    root_details = root_details_html(data, h)

    # Category chips
    cat_chips = ""
    for cat, count in analysis["categories"].items():
        cat_chips += f"""<span class="chip" onclick="filterCat('{h(cat)}')">{h(cat)} <span class="chip-count">{count}</span></span>"""

    # Action list
    action_html = ""
    for a in analysis["actions"]:
        level_class = "high" if a["level"] == "高" else ("medium" if a["level"] == "中" else "low")
        items = action_items_html(a, h)
        action_html += f"""
        <li class="action {level_class}">
          <details>
            <summary><span class="action-level">{a['level']}</span><strong>{a['title']}</strong></summary>
            <div class="action-detail">{h(a['detail'])}</div>
            {items}
          </details>
        </li>"""


    # Installed plugins
    if data["installed_plugins"]:
        plugin_rows = ""
        for p in data["installed_plugins"]:
            plugin_rows += f"<tr><td>{h(p['id'])}</td><td>{h(p['marketplace'])}</td><td>{h(p['version'])}</td></tr>"
        plugin_section = f"""
        <h2>已安装插件</h2>
        <table><thead><tr><th>插件</th><th>来源</th><th>版本</th></tr></thead>
        <tbody>{plugin_rows}</tbody></table>
        """
    else:
        plugin_section = ""

    # Anomalies
    if data["anomalies"]:
        anomaly_rows = ""
        for a in data["anomalies"]:
            anomaly_rows += f"<tr><td>{h(a['name'])}</td><td><code>{h(a['root'])}</code></td><td>{h(a['reason'])}</td></tr>"
        anomaly_section = f"""
        <h2>异常项</h2>
        <table><thead><tr><th>名称</th><th>位置</th><th>原因</th></tr></thead>
        <tbody>{anomaly_rows}</tbody></table>
        """
    else:
        anomaly_section = ""

    # All skills table
    skill_rows = ""
    for s in data["user_skills"]:
        desc = (s["description"] or "")[:60]
        status = "别名" if s["type"] == "symlink" else "可用"
        if s.get("broken"):
            status += " <span class='tag bad'>损坏</span>"
        skill_rows += f"""
        <tr data-name="{h(s['name'])}" data-source="{h(source_label(s['root']))}" data-category="{h(s.get('category','其他'))}">
          <td>{h(s['name'])}</td>
          <td>{h(source_label(s['root']))}</td>
          <td><span class="chip small">{h(s.get('category','其他'))}</span></td>
          <td>{status}</td>
          <td>{h(desc)}</td>
        </tr>"""
    for s in data["command_skills"]:
        skill_rows += f"""
        <tr data-name="{h(s['name'])}" data-source="命令" data-category="{h(s.get('category','其他'))}">
          <td>{h(s['name'])}</td>
          <td>命令</td>
          <td><span class="chip small">{h(s.get('category','其他'))}</span></td>
          <td>可用</td>
          <td>-</td>
        </tr>"""

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>Claude Code Skill 盘点</title>
<style>
  :root {{ --bg:#f7f7f8; --card:#fff; --border:#e5e5e5; --text:#111; --muted:#666; --accent:#2563eb; --bad:#dc2626; --warn:#d97706; }}
  body {{ font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; background:var(--bg); color:var(--text); max-width:900px; margin:0 auto; padding:2rem 1rem; line-height:1.5; }}
  h1 {{ font-size:1.5rem; margin-bottom:0.2rem; }}
  h2 {{ font-size:1.1rem; margin-top:1.8rem; margin-bottom:0.7rem; }}
  .meta {{ color:var(--muted); font-size:0.85rem; margin-bottom:1.2rem; }}
  .summary {{ font-size:1.1rem; background:var(--card); border:1px solid var(--border); border-radius:10px; padding:1rem 1.2rem; margin-bottom:1.2rem; }}
  .summary strong {{ color:var(--accent); }}
  .cards {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(120px,1fr)); gap:0.8rem; margin-bottom:1.2rem; }}
  .card {{ background:var(--card); border:1px solid var(--border); border-radius:10px; padding:0.9rem; text-align:center; }}
  .card-value {{ font-size:1.6rem; font-weight:700; color:var(--accent); }}
  .card-label {{ font-size:0.85rem; color:var(--muted); margin-top:0.2rem; }}
  .section {{ background:var(--card); border:1px solid var(--border); border-radius:10px; padding:1rem 1.2rem; margin-bottom:1rem; }}
  .bar-row {{ display:flex; align-items:center; gap:0.8rem; margin:0.4rem 0; }}
  .bar-label {{ width:6rem; font-size:0.9rem; }}
  .bar-wrap {{ flex:1; background:#eee; border-radius:4px; height:10px; overflow:hidden; }}
  .bar {{ background:var(--accent); height:100%; border-radius:4px; }}
  .bar-count {{ width:2.5rem; text-align:right; font-size:0.9rem; }}
  .chips {{ display:flex; flex-wrap:wrap; gap:0.5rem; }}
  .chip {{ background:#f0f0f1; border:1px solid var(--border); border-radius:999px; padding:0.3rem 0.7rem; font-size:0.85rem; cursor:pointer; }}
  .chip:hover {{ background:#e5e5e5; }}
  .chip-count {{ background:var(--accent); color:#fff; border-radius:999px; padding:0.05rem 0.4rem; font-size:0.75rem; margin-left:0.2rem; }}
  .chip.small {{ font-size:0.75rem; padding:0.15rem 0.4rem; cursor:default; }}
  .actions {{ list-style:none; padding:0; margin:0; }}
  .action {{ padding:0.7rem 0; border-bottom:1px solid var(--border); }}
  .action:last-child {{ border-bottom:none; }}
  .action-level {{ display:inline-block; width:1.8rem; text-align:center; border-radius:4px; font-size:0.75rem; padding:0.1rem 0; margin-right:0.5rem; color:#fff; }}
  .action.high .action-level {{ background:var(--bad); }}
  .action.medium .action-level {{ background:var(--warn); }}
  .action.low .action-level {{ background:#9ca3af; }}
  .action-detail {{ color:var(--muted); font-size:0.85rem; margin-top:0.2rem; margin-left:2.3rem; }}
  table {{ border-collapse:collapse; width:100%; font-size:0.9rem; }}
  th,td {{ border-bottom:1px solid var(--border); padding:0.5rem 0.6rem; text-align:left; vertical-align:top; }}
  th {{ background:#f0f0f1; }}
  code {{ background:#f4f4f4; padding:0.1rem 0.35rem; border-radius:4px; font-size:0.85rem; word-break:break-all; }}
  .tag {{ font-size:0.7rem; padding:0.1rem 0.35rem; border-radius:4px; margin-left:0.3rem; }}
  .tag.bad {{ background:#fee2e2; color:var(--bad); }}
  .search {{ width:100%; padding:0.6rem 0.8rem; border:1px solid var(--border); border-radius:8px; margin-bottom:0.8rem; font-size:0.95rem; box-sizing:border-box; }}
  .hidden {{ display:none; }}
  details {{ margin:0.4rem 0; }}
  summary {{ cursor:pointer; font-weight:500; }}
  .source-group {{ border:1px solid var(--border); border-radius:8px; padding:0.5rem 0.8rem; margin:0.6rem 0; }}
  .root-group {{ margin-left:1rem; border-left:2px solid var(--border); padding-left:0.6rem; }}
  .root-group summary code {{ font-size:0.85rem; }}
  .action details {{ margin:0; }}
  .action summary {{ list-style:none; }}
  .action summary::-webkit-details-marker {{ display:none; }}
  .action-items {{ margin:0.5rem 0 0 2.3rem; padding-left:1rem; font-size:0.85rem; color:var(--text); }}
  .action-items li {{ margin:0.25rem 0; }}
  .empty {{ color:var(--muted); font-size:0.85rem; margin:0.3rem 0; }}
</style>
</head>
<body>
<h1>Claude Code Skill 盘点</h1>
<p class="meta">生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>

<div class="summary">
  本机共有 <strong>{total_skills}</strong> 个可用 skill（<strong>{analysis['real_count']}</strong> 个用户 skill + <strong>{analysis['command_count']}</strong> 个命令式 skill），
  装了 <strong>{analysis['installed_count']}</strong> 个插件，
  当前有 <strong>{len(analysis['actions']) if analysis['actions'][0]['title'] != '当前没有需要处理的问题' else 0}</strong> 项建议处理。
</div>

<div class="cards">
  <div class="card"><div class="card-value">{analysis['real_count']}</div><div class="card-label">用户 Skill</div></div>
  <div class="card"><div class="card-value">{analysis['command_count']}</div><div class="card-label">命令式 Skill</div></div>
  <div class="card"><div class="card-value">{analysis['installed_count']}</div><div class="card-label">已安装插件</div></div>
  <div class="card"><div class="card-value">{analysis['alias_count']}</div><div class="card-label">别名</div></div>
  <div class="card"><div class="card-value">{analysis['broken_count']}</div><div class="card-label">损坏别名</div></div>
  <div class="card"><div class="card-value">{analysis['anomaly_count']}</div><div class="card-label">异常</div></div>
</div>

<div class="section">
  <h2>建议处理</h2>
  <ul class="actions">{action_html}</ul>
</div>

<div class="section">
  <h2>来源分布</h2>
  {source_bars}
  <h3 style="margin-top:1.2rem;margin-bottom:0.3rem;">来源详情</h3>
  <p class="meta" style="margin-top:0;">点击目录展开，查看里面具体有哪些 skill，以及每个 skill 的绝对路径。</p>
  {root_details}
</div>

<div class="section">
  <h2>功能分类</h2>
  <div class="chips">{cat_chips}</div>
</div>

{plugin_section}
{anomaly_section}

<div class="section">
  <h2>所有 Skill</h2>
  <input type="text" class="search" id="skillSearch" placeholder="搜索 skill 名称、来源或分类...">
  <table id="skillTable">
    <thead><tr><th>名称</th><th>来源</th><th>分类</th><th>状态</th><th>描述</th></tr></thead>
    <tbody>{skill_rows}</tbody>
  </table>
</div>

<script>
const search = document.getElementById('skillSearch');
const rows = document.querySelectorAll('#skillTable tbody tr');
search.addEventListener('input', function() {{
  const term = this.value.toLowerCase();
  rows.forEach(row => row.style.display = row.textContent.toLowerCase().includes(term) ? '' : 'none');
}});
function filterCat(cat) {{
  search.value = cat;
  search.dispatchEvent(new Event('input'));
}}
</script>

</body>
</html>
"""


def build_parser():
    parser = argparse.ArgumentParser(description="Concise Claude Code skill inventory.")
    parser.add_argument("--scan-root", "-r", action="append", default=[], help="Extra skill root.")
    parser.add_argument("--command-root", "-c", action="append", default=[], help="Extra command root.")
    parser.add_argument("--project", "-p", action="store_true", help="Scan current project's .claude/.")
    parser.add_argument("--discover", "-d", action="store_true", help="Discover .claude/ dirs under search root.")
    parser.add_argument("--search-root", default="~", help="Discovery root (default: ~).")
    parser.add_argument("--maxdepth", "-m", type=int, default=4, help="Discovery depth (default: 4).")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="Config JSON path.")
    parser.add_argument("--plugin-root", default="~/.claude/plugins", help="Plugin root.")
    parser.add_argument("--output-dir", "-o", default="~/.claude", help="Output directory.")
    parser.add_argument("--no-open", action="store_true", help="Do not open the HTML report automatically.")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    config = read_config(expand(args.config))
    skill_roots = [expand(p) for p in (config.get("skill_roots") or ["~/.claude/skills"])]
    command_roots = [expand(p) for p in (config.get("command_roots") or ["~/.claude/commands"])]
    skill_roots += [expand(p) for p in args.scan_root + env_roots("CLAUDE_SKILL_ROOTS")]
    command_roots += [expand(p) for p in args.command_root + env_roots("CLAUDE_COMMAND_ROOTS")]

    if args.project:
        cwd = Path.cwd()
        if (cwd / ".claude" / "skills").is_dir():
            skill_roots.append(cwd / ".claude" / "skills")
        if (cwd / ".claude" / "commands").is_dir():
            command_roots.append(cwd / ".claude" / "commands")

    if args.discover:
        ds, dc = discover_claude_roots(expand(args.search_root), args.maxdepth)
        skill_roots += ds
        command_roots += dc

    def dedupe(paths):
        seen, result = set(), []
        for r in paths:
            key = str(r.resolve()) if r.exists() else str(r)
            if key not in seen:
                seen.add(key)
                result.append(r)
        return result

    skill_roots = dedupe(skill_roots)
    command_roots = dedupe(command_roots)

    plugin_root = expand(args.plugin_root)
    user_skills, anomalies = scan_user_skills(skill_roots)
    command_skills = scan_command_skills(command_roots)
    installed_plugins = read_installed_plugins(plugin_root / "installed_plugins.json")
    plugin_cache = scan_plugin_cache(plugin_root / "cache")

    data = {
        "skill_roots": [str(r) for r in skill_roots],
        "command_roots": [str(r) for r in command_roots],
        "user_skills": user_skills,
        "command_skills": command_skills,
        "installed_plugins": installed_plugins,
        "plugin_cache": plugin_cache,
        "anomalies": anomalies,
    }
    analysis = analyze_data(data)

    output_dir = expand(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    md_path = output_dir / "skill-discover-report.md"
    html_path = output_dir / "skill-discover-report.html"
    md_path.write_text(render_markdown(data, analysis), encoding="utf-8")
    html_path.write_text(render_html(data, analysis), encoding="utf-8")
    print(f"Markdown 报告: {md_path}")
    print(f"HTML 报告:     {html_path}")

    if not args.no_open:
        try:
            webbrowser.open(f"file://{html_path.resolve()}")
        except Exception as e:
            print(f"无法自动打开浏览器: {e}")


if __name__ == "__main__":
    main()
