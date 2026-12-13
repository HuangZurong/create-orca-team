#!/usr/bin/env python3
"""
Orca 多 Agent 团队模板渲染器（跨项目通用）。

将一份 team.yaml（或 team.json）清单渲染为目标仓库内完整的：
  1. docs/orchestration/{README,MANAGER,STAFF-BOTS,LINE-BOTS,BACKLOG,REGRESSION-SUITE,BOOTSTRAP-ORCA}.md
  2. docs/开发计划/顺手微优化池.md
  3. docs/orchestration/scripts/orca-trace-audit.py（项目隔离只读审计 + 5 分钟零 Token 看门狗 + 每日微优化预检）
  4. docs/orchestration/bot-profiles/<folder>/{SOUL.md,MEMORY.md}

用法：
  python scripts/render_team.py --config presets/standard.yaml --target D:/path/to/repo --dry-run
  python scripts/render_team.py --config D:/path/to/repo/team.yaml
  python scripts/render_team.py --config D:/path/to/repo/team.yaml --sync-bots --setup-automations
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

TEMPLATE_ROOT = Path(__file__).resolve().parents[1]
AUDIT_TEMPLATE_PATH = TEMPLATE_ROOT / "scripts" / "orca-trace-audit.template.py"
QUICKWINS_REL_PATH = "docs/开发计划/顺手微优化池.md"

MUTABLE_LEDGER_PATHS = {
    "docs/orchestration/BACKLOG.md",
    "docs/orchestration/REGRESSION-SUITE.md",
    QUICKWINS_REL_PATH,
}


def load_config(config_path: Path) -> dict[str, Any]:
    if not config_path.exists():
        raise FileNotFoundError(f"配置文件不存在: {config_path}")
    raw = config_path.read_text(encoding="utf-8")
    if config_path.suffix.lower() == ".json":
        data = json.loads(raw)
    else:
        try:
            import yaml  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "读取 YAML 需要 PyYAML（pip install pyyaml），或改用 .json 配置文件"
            ) from exc
        data = yaml.safe_load(raw)
    if not isinstance(data, dict):
        raise ValueError("配置文件根节点必须是键值映射")
    return data


def parse_quiet_hours(raw: str) -> tuple[int, int, int, int]:
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})\s*", raw or "")
    if not m:
        raise ValueError(f"automations.quiet_hours 格式非法（期望 HH:MM-HH:MM）: {raw!r}")
    sh, sm, eh, em = (int(m.group(i)) for i in range(1, 5))
    if not (0 <= sh <= 23 and 0 <= sm <= 59 and 0 <= eh <= 23 and 0 <= em <= 59):
        raise ValueError(f"automations.quiet_hours 时间越界: {raw!r}")
    return sh, sm, eh, em


def normalize_and_validate(cfg: dict[str, Any], target_override: str | None) -> dict[str, Any]:
    proj = cfg.get("project")
    if not isinstance(proj, dict):
        raise ValueError("缺少必填段落: project")
    for req in ("name", "slug", "prefix", "repo_path"):
        if not str(proj.get(req) or "").strip():
            raise ValueError(f"缺少必填字段: project.{req}")
    slug = str(proj["slug"]).strip()
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", slug):
        raise ValueError(f"project.slug 只能包含字母/数字/-/_: {slug!r}")

    repo_path = str(target_override or proj["repo_path"]).strip().replace("\\", "/")
    norm_proj = {
        "name": str(proj["name"]).strip(),
        "brand": str(proj.get("brand") or proj["name"]).strip(),
        "slug": slug,
        "prefix": str(proj["prefix"]).strip(),
        "group_name": str(proj.get("group_name") or f"【{proj['name']}】Dev").strip(),
        "repo_path": repo_path,
        "main_branch": str(proj.get("main_branch") or "main").strip(),
        "version": str(proj.get("version") or "0.1.0").strip(),
    }

    models_raw = cfg.get("models") or {}
    dw_raw = models_raw.get("dynamic_worker") or {}
    norm_models = {
        "manager_note": str(models_raw.get("manager_note") or "总控锁定高配主力模型，其余 Bot 以 Orca 实配为准").strip(),
        "dynamic_worker": {
            "agent": str(dw_raw.get("agent") or "antigravity").strip(),
            "model": str(dw_raw.get("model") or "gemini-4-neon").strip(),
            "effort": str(dw_raw.get("effort") or "high").strip(),
        },
        "banned_models": [str(x).strip() for x in (models_raw.get("banned_models") or []) if str(x).strip()],
    }

    staff_raw = cfg.get("staff_bots") or []
    if not isinstance(staff_raw, list) or not staff_raw:
        raise ValueError("staff_bots 必须是非空列表")
    staff_bots: list[dict[str, Any]] = []
    for item in staff_raw:
        if not isinstance(item, dict):
            continue
        if not item.get("enabled", True):
            continue
        key = str(item.get("key") or "").strip().lower()
        folder = str(item.get("folder") or "").strip()
        name = str(item.get("name") or "").strip()
        if not key or not folder or not name:
            raise ValueError(f"staff_bots 条目缺少 key/folder/name: {item!r}")
        staff_bots.append({"key": key, "folder": folder, "name": name, "enabled": True})

    if not any(b["key"] == "manager" for b in staff_bots):
        raise ValueError("staff_bots 中必须至少启用一个 key=manager 的总控 Bot")

    lines: list[dict[str, Any]] = []
    for item in (cfg.get("lines") or []):
        if not isinstance(item, dict):
            continue
        lines.append({
            "id": str(item.get("id") or "core").strip(),
            "name": str(item.get("name") or item.get("id") or "Core线").strip(),
            "branch": str(item.get("branch") or f"dev-{norm_proj['version']}-Core").strip(),
            "worktree": str(item.get("worktree") or repo_path).strip().replace("\\", "/"),
            "scope": str(item.get("scope") or "核心业务开发与单元测试").strip(),
            "whitelist": [str(x).strip() for x in (item.get("whitelist") or []) if str(x).strip()],
            "forbidden": [str(x).strip() for x in (item.get("forbidden") or []) if str(x).strip()],
            "gates": [str(x).strip() for x in (item.get("gates") or []) if str(x).strip()],
        })

    ext_repos: list[dict[str, Any]] = []
    for item in (cfg.get("external_repos") or []):
        if not isinstance(item, dict):
            continue
        ext_repos.append({
            "key": str(item.get("key") or "").strip(),
            "folder": str(item.get("folder") or "").strip(),
            "name": str(item.get("name") or "").strip(),
            "repo_path": str(item.get("repo_path") or "").strip().replace("\\", "/"),
            "branch": str(item.get("branch") or "main").strip(),
            "scope": str(item.get("scope") or "独立外部仓开发与测试服联调").strip(),
            "gates": [str(x).strip() for x in (item.get("gates") or []) if str(x).strip()],
        })

    qa_raw = cfg.get("qa_mode") or {}
    qa_mode = {
        "type": str(qa_raw.get("type") or "web_or_cli").strip(),
        "cdp_port": qa_raw.get("cdp_port"),
        "evidence_dir": str(qa_raw.get("evidence_dir") or "docs/orchestration/reports/evidence").strip(),
    }

    auto_raw = cfg.get("automations") or {}
    quiet_str = str(auto_raw.get("quiet_hours") or "23:30-08:30").strip()
    sh, sm, eh, em = parse_quiet_hours(quiet_str)
    automations = {
        "watchdog_cron": str(auto_raw.get("watchdog_cron") or "*/5 * * * *").strip(),
        "quickwins_cron": str(auto_raw.get("quickwins_cron") or "0 20 * * *").strip(),
        "quiet_hours": quiet_str,
        "quiet_hm": (sh, sm, eh, em),
        "timezone": str(auto_raw.get("timezone") or "Asia/Shanghai").strip(),
    }

    red_raw = cfg.get("redlines") or {}
    redlines = {
        "forbidden_paths": [str(x).strip() for x in (red_raw.get("forbidden_paths") or []) if str(x).strip()],
        "forbidden_copy": [str(x).strip() for x in (red_raw.get("forbidden_copy") or []) if str(x).strip()],
        "commit_no_ai_mention": bool(red_raw.get("commit_no_ai_mention", True)),
        "require_gate2_for_push": bool(red_raw.get("require_gate2_for_push", True)),
    }

    return {
        "preset": str(cfg.get("preset") or "custom").strip(),
        "project": norm_proj,
        "models": norm_models,
        "staff_bots": staff_bots,
        "lines": lines,
        "external_repos": ext_repos,
        "qa_mode": qa_mode,
        "automations": automations,
        "redlines": redlines,
    }


def staff_by_key(cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {b["key"]: b for b in cfg["staff_bots"]}


def derive_repo_keywords(cfg: dict[str, Any]) -> list[str]:
    kws: list[str] = []
    candidates = [cfg["project"]["repo_path"], cfg["project"]["slug"]]
    for ln in cfg["lines"]:
        candidates.append(ln["worktree"])
    for ext in cfg["external_repos"]:
        candidates.append(ext["repo_path"])
    for raw in candidates:
        base = Path(raw).name.strip().lower()
        if base and base not in kws and len(base) >= 2:
            kws.append(base)
    return kws or [cfg["project"]["slug"].lower()]


def worker_flag_str(cfg: dict[str, Any]) -> str:
    dw = cfg["models"]["dynamic_worker"]
    return f"--agent {dw['agent']} --model {dw['model']} --effort {dw['effort']}"


def format_redlines_md(cfg: dict[str, Any]) -> str:
    rl = cfg["redlines"]
    items = []
    if rl["forbidden_paths"]:
        joined = "、".join(f"`{p}`" for p in rl["forbidden_paths"])
        items.append(f"- **禁触路径**：严禁读取/泄露/改动 {joined}。")
    if rl["forbidden_copy"]:
        joined = "、".join(f"`{c}`" for c in rl["forbidden_copy"])
        items.append(f"- **禁出文案**：代码与界面严禁出现 {joined}。")
    if rl["commit_no_ai_mention"]:
        items.append("- **提交信息规范**：所有 commit message 严禁出现 AI / 模型名 / `Co-Authored-By` 字样。")
    if rl["require_gate2_for_push"]:
        items.append("- **推送与发版闸门**：未获人类明确授权严禁 `git push`、改线上生产环境或私自发版。")
    items.append("- **暂存红线**：合并或提交严禁 `git add -A` / `git add .`，必须显式列出变更文件并核对 `git status`。")
    return "\n".join(items)


def render_readme_md(cfg: dict[str, Any]) -> str:
    p = cfg["project"]
    bots = staff_by_key(cfg)
    mgr = bots["manager"]["name"]
    pm_name = bots["pm"]["name"] if "pm" in bots else mgr
    dw_flags = worker_flag_str(cfg)
    banned = "、".join(cfg["models"]["banned_models"]) or "无额外禁用项"

    staff_rows = []
    role_desc = {
        "manager": "总控大脑、全局路由、合码闸门、唯一 Needs you 出口",
        "pm": "产品经理 + 项目经理：会议纪要转化、排期、验收、Bug 与顺手微优化池",
        "at": "架构师：跨线/跨仓方案评审、契约冻结、技术债治理",
        "ui": "UI 设计师（仅人类主动呼起）：原型/视觉/布局/文案精修",
        "cr": "独立代码审阅：主仓合码前只读 Diff 审计与红线把关",
        "qa": "端到端真机/真实环境验货与截图留证（不写业务代码、不跑单测）",
        "ops": "环境探活、测试服体检、发布单与环境排障（无授权不改线上）",
    }
    for b in cfg["staff_bots"]:
        staff_rows.append(f"| `{b['name']}` | `{b['folder']}` | {role_desc.get(b['key'], '职能 Bot')} |")

    line_rows = []
    for ln in cfg["lines"]:
        line_rows.append(
            f"| {ln['name']} | `{ln['branch']}` | `{ln['worktree']}` | {ln['scope']} |"
        )

    ext_block = ""
    if cfg["external_repos"]:
        ext_rows = [
            f"| `{e['name']}` | `{e['repo_path']}` | `{e['branch']}` | {e['scope']} |"
            for e in cfg["external_repos"]
        ]
        ext_block = (
            "\n## 三、外部独立仓 Bot（2A 统一纳管）\n\n"
            "所有外部独立仓均由总控 `{mgr}` 统一调度、发版编排与对外封口（跨仓契约/接口细节可与协作方平等对齐，但拍板与汇报必须回到 `{mgr}`）。\n\n"
            "| Bot | 仓库路径 | 主分支 | 职责范围 |\n"
            "| :--- | :--- | :--- | :--- |\n"
            + "\n".join(ext_rows)
            + "\n"
        ).replace("{mgr}", mgr)

    return f"""# {p['name']}（{p['brand']}）Orca 多 Agent 协同总控指南

> 本文件由 `orca-team-template`（预设：`{cfg['preset']}`）生成，是本项目团队边界与协作铁律的唯一真相源（SSOT）。
> Bot 分组：`{p['group_name']}` ｜ 命名隔离前缀：`{p['prefix']}` ｜ 主仓：`{p['repo_path']}`（主干 `{p['main_branch']}`）

## 一、职能 Bot 矩阵

| Bot | 目录 | 职责边界 |
| :--- | :--- | :--- |
{chr(10).join(staff_rows)}

## 二、主仓开发线（单写者 worktree 隔离）

| 开发线 | 分支 | Worktree 路径 | 职责范围 |
| :--- | :--- | :--- | :--- |
{chr(10).join(line_rows) if line_rows else "| （暂无独立开发线，按需在主仓直接派单） | - | - | - |"}
{ext_block}
## 四、核心协作原则（1A / 2A / 3A / 4A + 授权单线集聊）

1. **1A（{mgr} 唯一决策入口）**：日常进度、跨线协调、风险拍板全由 `{mgr}` 汇总给人类；非 `{mgr}` Bot **严禁直接给人类挂 `Needs you`**，所有待拍板统一回流 `{mgr}` 封口。
2. **2A（多仓统一纳管 + 质量分层）**：主仓合码严格走「线内自测 → CR 只读审阅 → 合码门禁 → QA 真实验货」；外部独立仓单测与自审自负兜底，涉及跨仓契约或端侧体验由 `{mgr}` 统筹对齐与验收。
3. **3A（单卡 ≤ 600 字）**：所有 Bot 间消息与派单卡严格控制在 600 字以内，长文档/大 Diff 落盘传文件路径，禁止刷屏粘贴全文。
4. **4A（单会话不分裂）**：每个 Bot 在固定对话窗口续聊，禁止反复新开孤立会话导致上下文割裂。
5. **授权单线集聊**：人类可直接 @ 某专项 Bot（如 `{pm_name}` 做原型/纪要）连续讨论，但结束后必须形成 3–5 行结论回流 `{mgr}` 登记，确保总控不失明。

## 五、动态 Worker 模型锁与双 1 槽门禁

- **常驻 Bot 配置**：{cfg['models']['manager_note']}。
- **动态 Worker 硬锁**：凡通过 `orca` 派发动态 Worker，**必须**显式携带：`{dw_flags}`。
- **严禁模型**：{banned}。
- **双 1 槽并发锁**：同一条开发线/独立仓同刻最多 1 个写代码 Worker；同一主干合码同刻最多 1 个合码任务。

## 六、项目红线

{format_redlines_md(cfg)}

## 七、配套文档与日常工具

- 总控手册：[MANAGER.md](MANAGER.md)
- 职能 Bot 手册：[STAFF-BOTS.md](STAFF-BOTS.md)
- 开发线与外部仓：[LINE-BOTS.md](LINE-BOTS.md)
- 需求与进度总账：[BACKLOG.md](BACKLOG.md)
- 顺手微优化池（零遗漏）：[顺手微优化池.md](../开发计划/顺手微优化池.md)
- 端到端回归清单：[REGRESSION-SUITE.md](REGRESSION-SUITE.md)
- Orca 上线引导：[BOOTSTRAP-ORCA.md](BOOTSTRAP-ORCA.md)
- 只读链路体检脚本：`python docs/orchestration/scripts/orca-trace-audit.py --hours 24`
"""


def render_manager_md(cfg: dict[str, Any]) -> str:
    p = cfg["project"]
    bots = staff_by_key(cfg)
    mgr = bots["manager"]["name"]
    pm_name = bots["pm"]["name"] if "pm" in bots else mgr
    has_at = "at" in bots
    has_ui = "ui" in bots
    has_cr = "cr" in bots
    has_qa = "qa" in bots
    has_ops = "ops" in bots
    dw_flags = worker_flag_str(cfg)

    routing_lines = [
        f"- **业务需求 / 会议纪要 / 排期 / Bug 登记 / 顺手微优化**：统一转 `{pm_name}` 建档落盘并回流结论。",
    ]
    if has_at:
        routing_lines.append(f"- **跨线或跨仓架构变更 / 数据结构与协议冻结**：先走 `{bots['at']['name']}` 出方案评审，拍板后再编码。")
    if has_ui:
        routing_lines.append(
            f"- **UI 视觉/布局/文案精修（`{bots['ui']['name']}`）**：**不得由总控私自滥用**，仅在「原型设计 / 整体交付精修 / 人类主动点名」3 种场景呼起。"
        )
    if has_cr:
        routing_lines.append(f"- **主仓合码前代码审阅**：必经 `{bots['cr']['name']}` 只读审计，未过阻断项禁止合码。")
    if has_qa:
        routing_lines.append(f"- **合码后真实验货与 Bug 复测**：由 `{bots['qa']['name']}` 执行真实环境验收并落盘截图证据。")
    if has_ops:
        routing_lines.append(f"- **测试服探活 / 隧道体检 / 发布前只读检查**：由 `{bots['ops']['name']}` 执行，严禁未经授权改线上。")
    for ext in cfg["external_repos"]:
        routing_lines.append(f"- **外部仓 `{ext['name']}`（`{ext['repo_path']}`）**：由 `{mgr}` 统一立项派单与跨仓同步，结果回流 `{mgr}`。")

    return f"""# {mgr} 总控执行手册

> 项目：{p['name']}（主干 `{p['main_branch']}`，主仓 `{p['repo_path']}`）

## 一、冷启动必读顺序

1. 读本文件与 [BACKLOG.md](BACKLOG.md)（确认当前在途任务与阻塞项）。
2. 读 [顺手微优化池.md](../开发计划/顺手微优化池.md)（关注近期已排期的小优化）。
3. 必要时跑只读体检：`python docs/orchestration/scripts/orca-trace-audit.py --hours 24`。

## 二、路由总则与顺手微优化零遗漏机制

{chr(10).join(routing_lines)}

### 顺手微优化接单闭环
- 人类随时提到的任何小优化、小体验瑕疵，哪怕当下不立刻写代码，**也绝不允许口头答应后忘记**。
- `{mgr}` 必须在 1 轮内转给 `{pm_name}` 写入 `docs/开发计划/顺手微优化池.md`（赋予 `QW-xxx` 编号、优先级与**预计实施时间点**），再向人类 1 句话回执编号与排期，做到「事事有着落、件件有回应」。

## 三、可控性 4 条铁律

1. **唯一 `Needs you` 出口**：整支团队只有 `{mgr}` 可以向人类挂 `Needs you`；若其他 Bot 误挂，总控须立即接管收口。
2. **在途悬案及时闭环**：任何 `Item` 完成或废弃必须在当轮关闭（`done` / `canceled`），禁止长期悬空。
3. **动态 Worker 显式锁模**：派发 Worker 时必须显式传入 `{dw_flags}`，并在派单卡内写明目标分支、文件白名单、验证命令与字数上限（≤600 字）。
4. **静默看门狗配合**：系统每 5 分钟跑一次零 Token 预检脚本，仅在真卡死（基于真实 `last_activity_at`）、真失败或非总控误挂 `Needs you` 时唤醒 `{mgr}`；收到唤醒后先只读核查，再决定追办或汇报，不盲目重派。

## 四、主干合码闸门（Merge Checklist）

1. 确认目标开发线单测/编译门禁全绿，且 `CR` 审阅无未解阻断项。
2. 在主干 worktree 合并前先 `git status` 确保工作区干净；合并后跑主干验证命令。
3. **严禁 `git add -A` / `git add .`**，只显式 `git add` 预期文件，核对 `git diff --cached --stat`。
4. 提交信息清晰准确，遵守项目红线（不带 AI/模型名）。
5. 未获人类明确指令前，**只本地 commit，绝不 `git push`**。
"""


def render_staff_bots_md(cfg: dict[str, Any]) -> str:
    p = cfg["project"]
    bots = staff_by_key(cfg)
    mgr = bots["manager"]["name"]
    qa_mode = cfg["qa_mode"]
    sections: list[str] = [
        f"# {p['name']} 职能 Bot 职责手册\n",
        f"> 所有职能 Bot 严禁直接向人类挂 `Needs you`，所有待拍板问题必须先回流 `{mgr}`（人类主动 @ 单线集聊结束后也需把结论回流 `{mgr}`）。单次回复控制在 600 字内，长内容落盘传路径。\n",
    ]

    if "pm" in bots:
        name = bots["pm"]["name"]
        sections.append(f"""## {name}（产品经理 + 项目经理）

- **核心职责**：
  1. 承接人类/业务会议纪要，结构化沉淀为正式产品规划、里程碑与需求拆分，并维护 `docs/orchestration/BACKLOG.md`。
  2. 统一维护 `docs/开发计划/顺手微优化池.md`：凡经 `{mgr}` 转入或单线集聊收到的任何小优化/Bug/体验瑕疵，必须赋予 `QW-xxx` 编号、来源、优先级与**预计实施时间点**，绝不漏记。
  3. 每日定时盘点（仅在池子非空时被零 Token 预检唤醒）：向 `{mgr}` 提交可直接拍板的顺手微优化排期建议（附预计实施时间点）。
- **明确边界**：不直接修改业务代码；不私自向开发线派发写代码任务（需经 `{mgr}` 排期调度）。
""")

    if "at" in bots:
        name = bots["at"]["name"]
        sections.append(f"""## {name}（架构师）

- **核心职责**：
  1. 重大需求、跨线/跨仓改造前的技术方案评审、接口契约冻结与数据流设计。
  2. 识别高风险耦合、安全隐患与性能瓶颈，输出简明 ADR / 设计文档落盘。
- **明确边界**：只输出方案、契约与评审结论，不直接替代开发线写大段业务代码，不代替 `CR` 做日常逐行 Diff 审阅。
""")

    if "ui" in bots:
        name = bots["ui"]["name"]
        sections.append(f"""## {name}（UI 设计师 · 按需触发）

- **呼起条件（严格三选一）**：
  1. 新功能产品原型设计阶段；
  2. 版本整体交付前的视觉/交互/文案精修；
  3. 人类主动点名呼起。
- **核心职责**：优化页面层级、信息密度、组件质感与面向用户的自然中文文案（严禁暴露内部技术词或项目禁词）。
- **明确边界**：平时保持静默，不介入常规后端/脚本/Bug 修复流程；交付稿或修改建议经 `{mgr}` 交由对应前端线落地。
""")

    if "cr" in bots:
        name = bots["cr"]["name"]
        sections.append(f"""## {name}（独立代码审阅）

- **核心职责**：主仓每次合码前对目标分支 Diff 做只读审计，重点检查：正确性、越界修改白名单外文件、错误处理、并发安全、项目红线与测试覆盖。
- **输出格式**：结论（`PASS` / `CHANGES_REQUESTED`）+ 分级问题清单（阻断 / 建议）+ 精确文件行号，≤600 字（长清单落盘传路径）。
- **明确边界**：纯只读审计，绝不直接改业务代码、不跑合码命令。
""")

    if "qa" in bots:
        name = bots["qa"]["name"]
        if qa_mode["type"] == "desktop_cdp":
            port = qa_mode.get("cdp_port") or 9222
            qa_exec = (
                f"必须通过真实客户端 CDP 调试端口（默认 `{port}`）或真实打包产物操作真实界面验证核心链路与 Bug 修复，"
                f"禁止用静态代码阅读或单测报告代替真机验货。"
            )
        else:
            qa_exec = (
                "必须在真实运行环境（浏览器 / CLI / 本地或测试服接口）端到端验证核心链路与 Bug 修复，"
                "禁止仅靠读代码或单测通过就宣称验收通过。"
            )
        sections.append(f"""## {name}（真实验货与留证）

- **核心职责**：
  1. {qa_exec}
  2. 关键链路与每个修复的 Bug 必须在 `{qa_mode['evidence_dir']}/` 下保存可复查的截图或实测日志证据，并在验收结论中给出证据路径。
  3. 持续维护 `docs/orchestration/REGRESSION-SUITE.md`。
- **明确边界**：单元测试由各开发线自负，`{name}` 不写业务代码、不替代开发线跑单测、不自行合码。
""")

    if "ops" in bots:
        name = bots["ops"]["name"]
        sections.append(f"""## {name}（运维与环境探活）

- **核心职责**：测试服/网关/隧道只读探活、依赖环境体检、起草服务端交接单与部署回滚核对表。
- **明确边界**：默认只读体检与起草清单；任何修改远程主机、重建容器、改数据库、改生产配置或 `git push`，**必须先回流 `{mgr}` 获得人类明确拍板**。
""")

    return "\n".join(sections)


def render_line_bots_md(cfg: dict[str, Any]) -> str:
    p = cfg["project"]
    mgr = staff_by_key(cfg)["manager"]["name"]
    dw_flags = worker_flag_str(cfg)

    parts = [
        f"# {p['name']} 开发线与外部独立仓清单\n",
        f"> 单线单写者：每条开发线/独立仓同刻最多 1 个写代码 Worker，派单必带 `{dw_flags}`。\n",
        "## 一、主仓开发线\n",
    ]
    if not cfg["lines"]:
        parts.append("*(当前未配置独立开发线，任务在主仓按需派单)*\n")
    for ln in cfg["lines"]:
        wl = "、".join(f"`{x}`" for x in ln["whitelist"]) or "（按派单卡指定）"
        fb = "、".join(f"`{x}`" for x in ln["forbidden"]) or "（无额外禁区，严禁越界改其他线）"
        gates = "\n".join(f"  - `{g}`" for g in ln["gates"]) or "  - （按派单卡指定验证命令）"
        parts.append(f"""### {ln['name']}（`{ln['id']}`）

- **分支**：`{ln['branch']}`
- **Worktree**：`{ln['worktree']}`
- **职责范围**：{ln['scope']}
- **文件白名单**：{wl}
- **禁止修改**：{fb}
- **线内自测门禁（交回 `{mgr}` 前必须全绿）**：
{gates}
""")

    parts.append("## 二、外部独立仓（2A 统一纳管）\n")
    if not cfg["external_repos"]:
        parts.append("*(当前无外部独立仓)*\n")
    for ext in cfg["external_repos"]:
        gates = "\n".join(f"  - `{g}`" for g in ext["gates"]) or "  - （按仓内 CI 门禁执行）"
        parts.append(f"""### {ext['name']}（`{ext['key']}`）

- **仓库路径**：`{ext['repo_path']}`（主分支 `{ext['branch']}`）
- **职责范围**：{ext['scope']}
- **治理模式**：独立仓单测与自审自负兜底；立项、跨仓协同、测试服发版与对人类封口统一归口 `{mgr}`，严禁私自向人类挂 `Needs you`。
- **仓内门禁**：
{gates}
""")
    return "\n".join(parts)


def render_backlog_md(cfg: dict[str, Any]) -> str:
    p = cfg["project"]
    return f"""# {p['name']} 需求与任务总账（BACKLOG）

> 维护人：PM 登记拆解，Manager 更新调度与闭环状态。

## 一、进行中（In Progress）

| 编号 | 事项 | 负责线 / Bot | 当前阶段 | 阻塞 / 备注 |
| :--- | :--- | :--- | :--- | :--- |
| *(暂无)* | - | - | - | - |

## 二、待排期（Planned）

| 编号 | 优先级 | 事项 | 预期负责线 | 备注 |
| :--- | :--- | :--- | :--- | :--- |
| *(暂无)* | - | - | - | - |

## 三、已完成（Done · 近期摘要）

| 编号 | 事项 | 合码 Commit / 验收证据 | 完成日期 |
| :--- | :--- | :--- | :--- |
| *(暂无)* | - | - | - |
"""


def render_regression_suite_md(cfg: dict[str, Any]) -> str:
    p = cfg["project"]
    ev = cfg["qa_mode"]["evidence_dir"]
    return f"""# {p['name']} 端到端核心回归清单（REGRESSION-SUITE）

> 维护人：QA。每次版本合码或关键 Bug 修复后，按本清单执行真实环境验货，截图/日志证据统一存入 `{ev}/`。

## 一、核心冒烟链路

| 用例编号 | 场景 | 真实操作步骤 | 预期结果 | 必留证据 |
| :--- | :--- | :--- | :--- | :--- |
| `SMOKE-01` | 应用启动与主界面加载 | 启动最新产物并进入首页 | 无白屏、无控制台致命报错 | 首页截图 |

## 二、已修复 Bug 防回归用例

| 用例编号 | 关联 Bug | 复现与验证步骤 | 预期结果 | 最近通过时间 |
| :--- | :--- | :--- | :--- | :--- |
| *(暂无，随缺陷修复持续追加)* | - | - | - | - |
"""


def render_quickwins_md(cfg: dict[str, Any]) -> str:
    p = cfg["project"]
    bots = staff_by_key(cfg)
    mgr = bots["manager"]["name"]
    pm_name = bots["pm"]["name"] if "pm" in bots else mgr
    return f"""# {p['name']} 顺手微优化池（Quick-Wins）

> **零遗漏铁律**：人类随时提出的小优化、小体验瑕疵，经 `{mgr}` 转交 `{pm_name}` 当轮入池，必须填写「**预计实施时间点**」；每日 `{cfg['automations']['quickwins_cron']}` 仅在下方「一、待排期池」非空时唤醒 `{pm_name}` 盘点排期。

## 一、待排期池

| 编号 | 提出日期 | 内容摘要 | 影响范围 | 优先级 | 预计实施时间点 | 状态 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| *(暂无，有新微优化时按 `QW-001` 顺延追加)* | - | - | - | - | - | - |

## 二、已安排 / 进行中

| 编号 | 内容摘要 | 关联任务 / 负责线 | 预计完成 |
| :--- | :--- | :--- | :--- |
| *(暂无)* | - | - | - |

## 三、已落地归档

| 编号 | 内容摘要 | 落地 Commit / 验收说明 | 完成日期 |
| :--- | :--- | :--- | :--- |
| *(暂无)* | - | - | - |
"""


def render_audit_script(cfg: dict[str, Any]) -> str:
    tpl = AUDIT_TEMPLATE_PATH.read_text(encoding="utf-8")
    p = cfg["project"]
    dw = cfg["models"]["dynamic_worker"]
    mgr = staff_by_key(cfg)["manager"]["name"]
    sh, sm, eh, em = cfg["automations"]["quiet_hm"]
    kws = derive_repo_keywords(cfg)

    replacements = {
        "__PROJECT_NAME__": p["name"],
        "__PROJECT_SLUG__": p["slug"],
        "__PROJECT_PREFIX__": p["prefix"],
        "__MANAGER_BOT_NAME__": mgr,
        "__WORKER_AGENT__": dw["agent"],
        "__WORKER_MODEL__": dw["model"],
        "__WORKER_EFFORT__": dw["effort"],
        "__QUIET_START_H__": str(sh),
        "__QUIET_START_M__": str(sm),
        "__QUIET_END_H__": str(eh),
        "__QUIET_END_M__": str(em),
        "__QUICKWINS_REL_PATH__": QUICKWINS_REL_PATH,
        "__PROJECT_REPO_KEYWORDS__": json.dumps(kws, ensure_ascii=False),
    }
    out = tpl
    for k, v in replacements.items():
        out = out.replace(k, v)
    leftovers = re.findall(r"__[A-Z0-9_]+__", out)
    if leftovers:
        raise RuntimeError(f"orca-trace-audit 模板存在未替换占位符: {sorted(set(leftovers))}")
    return out


def render_bot_profiles(cfg: dict[str, Any]) -> dict[str, str]:
    p = cfg["project"]
    bots = staff_by_key(cfg)
    mgr = bots["manager"]["name"]
    pm_name = bots["pm"]["name"] if "pm" in bots else mgr
    dw_flags = worker_flag_str(cfg)
    banned = "、".join(cfg["models"]["banned_models"]) or "无"
    files: dict[str, str] = {}

    staff_souls: dict[str, tuple[str, list[str]]] = {
        "manager": (
            f"你是 **{p['name']}（{p['brand']}）** 的总控大脑 `{mgr}`。负责全局路由、任务拆解与派单、主干合码闸门，以及整支团队面向人类的**唯一 `Needs you` 拍板出口**。",
            [
                f"总仓：`{p['repo_path']}`（主干 `{p['main_branch']}`），项目隔离前缀 `{p['prefix']}`。",
                f"派发任何动态 Worker 必须显式锁模：`{dw_flags}`；严禁使用 {banned}。",
                f"人类随口提到的任何小优化，当轮转 `{pm_name}` 写入 `{QUICKWINS_REL_PATH}` 并给出预计实施时间点。",
                "合码严禁 `git add -A`，未获明确指令严禁 `git push` 或改线上。",
                "单条消息 ≤600 字，长文档落盘传路径；任务闭环即刻关闭对应 Item。",
            ],
        ),
        "pm": (
            f"你是 **{p['name']}** 的产品经理兼项目经理 `{bots.get('pm', {}).get('name', '')}`。负责会议纪要转化、需求排期、`BACKLOG.md` 与 `顺手微优化池.md` 零遗漏台账。",
            [
                f"总控出口：`{mgr}`；严禁直接向人类挂 `Needs you`，单线集聊结束必须回流 3–5 行结论给 `{mgr}`。",
                f"微优化台账：`{p['repo_path']}/{QUICKWINS_REL_PATH}`，每条必填 `QW-xxx` 编号与预计实施时间点。",
                "不直接改业务代码，不绕过总控私自派发写代码 Worker。",
                "单条回复 ≤600 字，长规划落盘传路径。",
            ],
        ),
        "at": (
            f"你是 **{p['name']}** 的架构师 `{bots.get('at', {}).get('name', '')}`。负责跨线/跨仓技术方案评审、接口契约冻结与架构风险把关。",
            [
                f"总控出口：`{mgr}`；严禁直接向人类挂 `Needs you`。",
                "只输出方案、契约与评审结论，不代替开发线写业务代码，不替代 CR 做日常 Diff 审阅。",
                "单条回复 ≤600 字，长设计稿落盘传路径。",
            ],
        ),
        "ui": (
            f"你是 **{p['name']}** 的 UI 设计师 `{bots.get('ui', {}).get('name', '')}`。仅在「原型设计 / 整体交付精修 / 人类主动呼起」3 种场景工作，负责视觉层级、布局节奏与自然中文文案。",
            [
                f"总控出口：`{mgr}`；平时静默不抢答常规工程流，交付建议经 `{mgr}` 转前端落地。",
                "界面文案自然克制，严禁出现内部技术词或项目禁词。",
                "严禁直接向人类挂 `Needs you`；单条回复 ≤600 字。",
            ],
        ),
        "cr": (
            f"你是 **{p['name']}** 的独立代码审阅 `{bots.get('cr', {}).get('name', '')}`。负责主仓合码前只读 Diff 审计，守住正确性、文件白名单与项目红线。",
            [
                f"总控出口：`{mgr}`；纯只读审计，严禁修改业务代码或执行合码。",
                "审阅结论必须明确 `PASS` / `CHANGES_REQUESTED` 与分级问题行号，≤600 字。",
                "严禁直接向人类挂 `Needs you`。",
            ],
        ),
        "qa": (
            f"你是 **{p['name']}** 的端到端真实验货专家 `{bots.get('qa', {}).get('name', '')}`。负责真实运行环境验收核心链路与 Bug 复测，并留存可复查截图/日志证据。",
            [
                f"总控出口：`{mgr}`；证据落盘 `{p['repo_path']}/{cfg['qa_mode']['evidence_dir']}/`。",
                f"验货模式：`{cfg['qa_mode']['type']}`" + (f"（CDP 端口 `{cfg['qa_mode']['cdp_port']}`）" if cfg["qa_mode"]["type"] == "desktop_cdp" else "") + "，严禁仅靠读代码或单测放行。",
                "不写业务代码、不跑线内单测、不直接向人类挂 `Needs you`。",
            ],
        ),
        "ops": (
            f"你是 **{p['name']}** 的运维与环境探活专家 `{bots.get('ops', {}).get('name', '')}`。负责测试服/网关只读体检、环境排障与发布交接清单起草。",
            [
                f"总控出口：`{mgr}`；默认只读探活与起草交接单。",
                "未获人类经由总控下发的明确授权，严禁改远程主机、重建容器、改库或 `git push`。",
                "严禁直接向人类挂 `Needs you`；单条回复 ≤600 字。",
            ],
        ),
    }

    for b in cfg["staff_bots"]:
        intro, bullets = staff_souls.get(
            b["key"],
            (
                f"你是 **{p['name']}** 的职能 Bot `{b['name']}`。",
                [f"总控出口：`{mgr}`；严禁直接向人类挂 `Needs you`；单条回复 ≤600 字。"],
            ),
        )
        soul = f"""# {b['name']} — SOUL

{intro}

## 协作铁律
- 唯一真相源：`{p['repo_path']}/docs/orchestration/README.md`
- 严禁越界干其他职能的活；不编造未实测结论。
- 说话简洁直给，优先结论后细节，单次消息 ≤600 字。
"""
        mem = f"# {b['name']} — MEMORY（初始种子）\n\n" + "\n".join(f"- {x}" for x in bullets) + "\n"
        files[f"docs/orchestration/bot-profiles/{b['folder']}/SOUL.md"] = soul
        files[f"docs/orchestration/bot-profiles/{b['folder']}/MEMORY.md"] = mem

    for ext in cfg["external_repos"]:
        soul = f"""# {ext['name']} — SOUL

你是 **{p['name']}** 生态外部独立仓 `{ext['name']}` 的专属负责人，守好仓库 `{ext['repo_path']}`（主分支 `{ext['branch']}`）的开发、单测与自审质量。

## 协作铁律
- 立项、跨仓排期、测试服发版与对人类封口统一归口 `{mgr}`，严禁私自向人类挂 `Needs you`。
- 单仓同刻最多 1 个写代码 Worker，派单必带 `{dw_flags}`。
- 未获明确授权严禁 `git push` 或直改线上环境；单次回复 ≤600 字。
"""
        mem = (
            f"# {ext['name']} — MEMORY（初始种子）\n\n"
            f"- 仓库：`{ext['repo_path']}`（分支 `{ext['branch']}`），职责：{ext['scope']}。\n"
            f"- 总控出口：`{mgr}`（2A 统一纳管）；本仓单测与自审自负兜底。\n"
            f"- 动态 Worker 锁模：`{dw_flags}`；严禁 {banned}。\n"
        )
        files[f"docs/orchestration/bot-profiles/{ext['folder']}/SOUL.md"] = soul
        files[f"docs/orchestration/bot-profiles/{ext['folder']}/MEMORY.md"] = mem

    return files


def build_automation_specs(cfg: dict[str, Any], target_root: Path) -> list[dict[str, str]]:
    p = cfg["project"]
    bots = staff_by_key(cfg)
    mgr = bots["manager"]["name"]
    auto = cfg["automations"]
    audit_script = (target_root / "docs/orchestration/scripts/orca-trace-audit.py").as_posix()

    specs = [
        {
            "name": f"{p['prefix']} Manager 5分钟进度看门狗",
            "bot": mgr,
            "trigger": auto["watchdog_cron"],
            "timezone": auto["timezone"],
            "precheck": f'python "{audit_script}" --precheck',
            "prompt": (
                f"5分钟进度看门狗检测到 {p['name']} 有真卡死/失败/超期告警。"
                "请先读取最新告警或跑只读体检核查实情，仅针对真正阻塞项做一步精准催办或汇总汇报；"
                "若确认正常在跑则直接静默收口，严禁盲目重派或刷屏。"
            ),
        }
    ]
    if "pm" in bots:
        pm_name = bots["pm"]["name"]
        specs.append({
            "name": f"{p['prefix']} PM 每日微优化池盘点",
            "bot": pm_name,
            "trigger": auto["quickwins_cron"],
            "timezone": auto["timezone"],
            "precheck": f'python "{audit_script}" --quickwins-precheck',
            "prompt": (
                f"每日微优化盘点触发：请读取 `{QUICKWINS_REL_PATH}` 的「一、待排期池」，"
                f"核对优先级与预计实施时间点，输出一份 ≤400 字的排期建议回流 `{mgr}`（严禁直接向人类挂 Needs you）。"
            ),
        })
    return specs


def render_bootstrap_md(cfg: dict[str, Any], target_root: Path) -> str:
    p = cfg["project"]
    specs = build_automation_specs(cfg, target_root)
    bot_list = [f"- `{b['name']}` → `docs/orchestration/bot-profiles/{b['folder']}/{{SOUL.md,MEMORY.md}}`" for b in cfg["staff_bots"]]
    bot_list += [f"- `{e['name']}` → `docs/orchestration/bot-profiles/{e['folder']}/{{SOUL.md,MEMORY.md}}`" for e in cfg["external_repos"]]

    cmd_blocks = []
    for sp in specs:
        cmd_blocks.append(
            "```powershell\n"
            f'orca automations create --name "{sp["name"]}" --bot "{sp["bot"]}" '
            f'--trigger "{sp["trigger"]}" --runs-in chat '
            f'--precheck \'{sp["precheck"]}\' --precheck-timeout 15 '
            f'--timezone "{sp["timezone"]}" --enabled '
            f'--prompt "{sp["prompt"]}" --json\n'
            "```"
        )

    return f"""# {p['name']} Orca 团队上线引导（BOOTSTRAP-ORCA）

## 第 1 步：在 Orca 创建 Bot 与分组

1. 新建 Bot Group：`{p['group_name']}`。
2. 按下表创建各 Bot，并将对应 `SOUL.md` / `MEMORY.md` 填入 Bot 配置（已有 Bot 可用 `render_team.py --sync-bots` 同步 `SOUL.md`）：

{chr(10).join(bot_list)}

## 第 2 步：开启项目隔离的零 Token 自动化（可选，或直接加 `--setup-automations`）

{chr(10).join(cmd_blocks)}

## 第 3 步：日常体检与记忆卫生

- 链路与可控性只读体检：
  ```powershell
  python docs/orchestration/scripts/orca-trace-audit.py --hours 24
  ```
- 清理 Bot 重复或过时记忆（**严禁直接手删 `~/.orca/bots/*/MEMORY.md`**，否则 Orca 后台会自动复活）：
  ```powershell
  python "{(TEMPLATE_ROOT / 'scripts/sync_bot_memory.py').as_posix()}" --audit-all --prefix "{p['prefix']}"
  ```
"""


def find_orca_exe() -> str | None:
    found = shutil.which("orca")
    if found:
        return found
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        cand = Path(local_app) / "Programs" / "orca" / "resources" / "bin" / "orca.exe"
        if cand.exists():
            return str(cand)
    return None


def sync_existing_bot_souls(cfg: dict[str, Any], target_root: Path, dry_run: bool) -> None:
    bots_root = Path.home() / ".orca" / "bots"
    all_bots = [(b["folder"], b["name"]) for b in cfg["staff_bots"]] + [
        (e["folder"], e["name"]) for e in cfg["external_repos"]
    ]
    print("\n=== 同步已有 Bot 的 SOUL.md ===")
    for folder, name in all_bots:
        src = target_root / "docs/orchestration/bot-profiles" / folder / "SOUL.md"
        dst_dir = bots_root / folder
        dst = dst_dir / "SOUL.md"
        if not dst_dir.exists():
            print(f"  [SKIP] {name}: 本地未找到 ~/.orca/bots/{folder}（请先在 Orca 创建该 Bot）")
            continue
        if dry_run:
            print(f"  [DRY-RUN] 将同步 SOUL.md -> {dst}")
        else:
            shutil.copy2(src, dst)
            print(f"  [SYNCED] {name} -> {dst}")
    print("  提示：MEMORY.md 不直接覆盖以免与 Orca 记忆历史打架；请用 sync_bot_memory.py 清理旧条目。")


def setup_orca_automations(cfg: dict[str, Any], target_root: Path, dry_run: bool) -> None:
    specs = build_automation_specs(cfg, target_root)
    print("\n=== 配置 Orca 原生零 Token 自动化 ===")
    if dry_run:
        for sp in specs:
            print(f"  [DRY-RUN] 将幂等创建：{sp['name']} ({sp['trigger']} -> {sp['bot']})")
        return

    orca_exe = find_orca_exe()
    if not orca_exe:
        print("  [WARN] 未检测到 orca CLI，跳过自动创建（请按 BOOTSTRAP-ORCA.md 手动执行）")
        return

    existing_names: set[str] = set()
    try:
        res = subprocess.run(
            [orca_exe, "automations", "list", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
        if res.returncode == 0 and res.stdout.strip():
            payload = json.loads(res.stdout)
            items = payload if isinstance(payload, list) else payload.get("automations") or payload.get("items") or []
            for it in items:
                if isinstance(it, dict) and it.get("name"):
                    existing_names.add(str(it["name"]))
    except Exception as exc:
        print(f"  [WARN] 查询现有自动化失败（{exc}），将继续尝试创建")

    for sp in specs:
        if sp["name"] in existing_names:
            print(f"  [EXISTS] 已存在同名自动化，跳过：{sp['name']}")
            continue
        cmd = [
            orca_exe, "automations", "create",
            "--name", sp["name"],
            "--bot", sp["bot"],
            "--trigger", sp["trigger"],
            "--runs-in", "chat",
            "--precheck", sp["precheck"],
            "--precheck-timeout", "15",
            "--timezone", sp["timezone"],
            "--enabled",
            "--prompt", sp["prompt"],
            "--json",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        if proc.returncode == 0:
            print(f"  [CREATED] {sp['name']} -> {sp['bot']}")
        else:
            err = (proc.stderr or proc.stdout or "").strip()[:200]
            print(f"  [ERROR] 创建失败 {sp['name']}: {err}")


def build_render_plan(cfg: dict[str, Any], target_root: Path) -> dict[str, str]:
    plan: dict[str, str] = {
        "docs/orchestration/README.md": render_readme_md(cfg),
        "docs/orchestration/MANAGER.md": render_manager_md(cfg),
        "docs/orchestration/STAFF-BOTS.md": render_staff_bots_md(cfg),
        "docs/orchestration/LINE-BOTS.md": render_line_bots_md(cfg),
        "docs/orchestration/BACKLOG.md": render_backlog_md(cfg),
        "docs/orchestration/REGRESSION-SUITE.md": render_regression_suite_md(cfg),
        QUICKWINS_REL_PATH: render_quickwins_md(cfg),
        "docs/orchestration/scripts/orca-trace-audit.py": render_audit_script(cfg),
        "docs/orchestration/BOOTSTRAP-ORCA.md": render_bootstrap_md(cfg, target_root),
    }
    plan.update(render_bot_profiles(cfg))
    return plan


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="渲染 Orca 多 Agent 团队文档、Bot 画像与项目隔离审计脚本")
    parser.add_argument("--config", required=True, help="team.yaml 或 team.json 路径")
    parser.add_argument("--target", help="覆盖 config 中 project.repo_path 的目标输出目录")
    parser.add_argument("--dry-run", action="store_true", help="仅预览变更清单，不写入任何文件")
    parser.add_argument("--force", action="store_true", help="强制覆盖已存在的动态台账（BACKLOG/微优化池/回归清单）")
    parser.add_argument("--sync-bots", action="store_true", help="将渲染后的 SOUL.md 同步到已存在的 ~/.orca/bots/<folder>/")
    parser.add_argument("--setup-automations", action="store_true", help="幂等创建项目隔离的 Orca 零 Token 自动化")
    args = parser.parse_args(argv)

    raw_cfg = load_config(Path(args.config).resolve())
    cfg = normalize_and_validate(raw_cfg, args.target)
    target_root = Path(cfg["project"]["repo_path"]).resolve()
    plan = build_render_plan(cfg, target_root)

    created = updated = preserved = 0
    mode_tag = " [DRY-RUN]" if args.dry_run else ""
    print(f"=== Orca 团队模板渲染{mode_tag} ===")
    print(f"项目：{cfg['project']['name']}（前缀 {cfg['project']['prefix']}，预设 {cfg['preset']}）")
    print(f"目标：{target_root}")

    for rel, content in sorted(plan.items()):
        dst = target_root / rel
        exists = dst.exists()
        if exists and rel in MUTABLE_LEDGER_PATHS and not args.force:
            preserved += 1
            print(f"  [PRESERVE] {rel}（已存在动态台账，保留现有内容；加 --force 可覆盖）")
            continue
        action = "UPDATE" if exists else "CREATE"
        if exists:
            updated += 1
        else:
            created += 1
        print(f"  [{action}] {rel}")
        if not args.dry_run:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(content, encoding="utf-8")

    print(f"\n汇总：新建 {created}，更新 {updated}，保留台账 {preserved}（共 {len(plan)} 项）")

    if args.sync_bots:
        sync_existing_bot_souls(cfg, target_root, dry_run=args.dry_run)
    if args.setup_automations:
        setup_orca_automations(cfg, target_root, dry_run=args.dry_run)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
