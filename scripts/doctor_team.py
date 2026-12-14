#!/usr/bin/env python3
"""
Orca 多 Agent 团队 1 秒自助体检脚本（`orca-team doctor`）。

纯只读核查目标项目在 Orca 中的落位完成度，一眼红绿灯定位所有待补齐项：
  1. team.yaml 声明的所有 Bot 是否已在 Orca 创建（合并读取 bots + botsNewerAgents）；
  2. 每个已建 Bot 是否显式锁定模型（防吃高消耗默认模型）、是否上传头像；
  3. 每个 Bot 的 SOUL.md 是否已同步正式人设（拦截未替换的冷启动/默认模板）、MEMORY.md 是否为空或含重复项；
  4. 开发线 worktree 目录是否齐全；
  5. 本项目零 Token 定时任务（5 分钟看门狗 + 每日微优化盘点）是否已注册并启用。
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

from render_team import (
    build_automation_specs,
    find_orca_exe,
    load_config,
    normalize_and_validate,
)
from sync_bot_memory import find_duplicates, parse_memory_facts


def ro_connect(db_path: Path) -> sqlite3.Connection | None:
    if not db_path.exists():
        return None
    return sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)


def load_orca_bots() -> dict[str, dict[str, Any]]:
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return {}
    db_path = Path(appdata) / "orca" / "profiles" / "local-default" / "profile-state.db"
    con = ro_connect(db_path)
    if not con:
        return {}
    bots_by_name: dict[str, dict[str, Any]] = {}
    bots_root = Path.home() / ".orca" / "bots"
    try:
        fws: dict[str, str] = {}
        row_fw = con.execute(
            "SELECT payload FROM profile_state_documents WHERE domain='folderWorkspaces'"
        ).fetchone()
        if row_fw and row_fw[0]:
            for fw in json.loads(row_fw[0]):
                if isinstance(fw, dict) and fw.get("id"):
                    fws[str(fw["id"])] = str(fw.get("path") or fw.get("folderPath") or "")

        for (payload,) in con.execute(
            "SELECT payload FROM profile_state_documents WHERE domain IN ('bots', 'botsNewerAgents')"
        ).fetchall():
            if not payload:
                continue
            for b in json.loads(payload):
                if not isinstance(b, dict):
                    continue
                name = str(b.get("name") or "").strip()
                if not name:
                    continue
                bdir = fws.get(str(b.get("folderWorkspaceId") or ""), "")
                if not bdir and b.get("folder") and (bots_root / str(b["folder"])).exists():
                    bdir = str(bots_root / str(b["folder"]))
                launch = b.get("launch") if isinstance(b.get("launch"), dict) else {}
                opts = launch.get("options") if isinstance(launch.get("options"), dict) else {}
                bots_by_name[name] = {
                    "name": name,
                    "agent": b.get("agent") or b.get("chatAgent") or "",
                    "model": launch.get("model") or b.get("model") or None,
                    "effort": opts.get("effort") or b.get("effort") or None,
                    "has_avatar": bool(b.get("avatar")),
                    "folder": b.get("folder") or "",
                    "dir": bdir,
                }
    finally:
        con.close()
    return bots_by_name


def load_orca_automations() -> dict[str, dict[str, Any]]:
    orca_exe = find_orca_exe()
    if not orca_exe:
        return {}
    try:
        res = subprocess.run(
            [orca_exe, "automations", "list", "--json"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return {}
        payload = json.loads(res.stdout)
        items = (
            payload
            if isinstance(payload, list)
            else (payload.get("result") or {}).get("automations")
            or payload.get("automations")
            or []
        )
        return {str(a.get("name")): a for a in items if isinstance(a, dict) and a.get("name")}
    except Exception:
        return {}


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="Orca 团队落位 1 秒自助体检（orca-team doctor）")
    parser.add_argument("--config", required=True, help="team.yaml 或 team.json 路径")
    parser.add_argument("--target", help="覆盖 config 中 project.repo_path")
    parser.add_argument("--strict", action="store_true", help="存在告警或缺失项时返回退出码 1")
    args = parser.parse_args(argv)

    raw_cfg = load_config(Path(args.config).resolve())
    cfg = normalize_and_validate(raw_cfg, args.target)
    target_root = Path(cfg["project"]["repo_path"]).resolve()
    p = cfg["project"]

    orca_bots = load_orca_bots()
    orca_autos = load_orca_automations()
    expected_bots = [(b["name"], b["folder"]) for b in cfg["staff_bots"]] + [
        (e["name"], e["folder"]) for e in cfg["external_repos"]
    ]
    expected_autos = build_automation_specs(cfg, target_root)

    warnings: list[str] = []
    tips: list[str] = []
    ok_count = 0

    print(f"# {p['name']}（{p['prefix']}）Orca 团队落位体检（orca-team doctor）")
    print(f"- 目标仓库：`{target_root}` ｜ 主干：`{p['main_branch']}` ｜ 预设：`{cfg['preset']}`\n")

    # 1. Bots 落位、模型锁、头像、SOUL 与 MEMORY
    print(f"## 一、Bot 落位与人设记忆（共 {len(expected_bots)} 席）")
    need_sync_soul = False
    for name, folder in expected_bots:
        info = orca_bots.get(name)
        if not info:
            warnings.append(f"Bot `{name}` 尚未在 Orca 中创建（建议目录 `{folder}`）")
            print(f"  - ❌ **{name}**：未在 Orca 找到（请按 BOOTSTRAP-ORCA.md 在界面新建）")
            continue

        issues: list[str] = []
        notes: list[str] = []
        if not info["model"]:
            issues.append("未显式锁模型(model=null，易吃高消耗默认模型)")
            warnings.append(f"`{name}` 未显式锁定具体模型，请在 Orca 界面选定")
        if not info["has_avatar"]:
            notes.append(f"未上传头像（可用 bot-profiles/{folder}/avatar.png）")
            tips.append(f"`{name}` 可上传 `docs/orchestration/bot-profiles/{folder}/avatar.png`")

        bdir = Path(info["dir"]) if info["dir"] else (Path.home() / ".orca" / "bots" / folder)
        soul_p = bdir / "SOUL.md"
        mem_p = bdir / "MEMORY.md"
        if not soul_p.exists():
            issues.append("缺少 SOUL.md")
            need_sync_soul = True
            warnings.append(f"`{name}` 缺少 SOUL.md")
        else:
            soul_txt = soul_p.read_text(encoding="utf-8", errors="ignore")
            if "until my owner says I can" in soul_txt or "【冷启动初始化" in soul_txt:
                issues.append("SOUL.md 仍为默认模板或误贴了冷启动话术")
                need_sync_soul = True
                warnings.append(f"`{name}` 的 SOUL.md 尚未同步正式人设")

        facts = parse_memory_facts(mem_p) if mem_p.exists() else []
        dups = find_duplicates(facts)
        if dups:
            issues.append(f"MEMORY.md 含 {len(dups)} 条重复")
            warnings.append(f"`{name}` 的 MEMORY.md 存在 {len(dups)} 条重复，请用 `orca-team memory --bot \"{name}\" --dedupe` 清理")
        elif len(facts) == 0:
            notes.append("MEMORY.md 为空（请在聊天框发 1 句冷启动激活消息）")
            tips.append(f"`{name}` 的 MEMORY.md 为空，在聊天框发激活消息即可落记忆")

        model_desc = f"{info['agent']}/{info['model'] or '默认(未锁)'}" + (f"/{info['effort']}" if info["effort"] else "")
        if issues:
            print(f"  - ⚠️ **{name}**（`{model_desc}`, MEMORY={len(facts)}条）：" + "；".join(issues + notes))
        elif notes:
            ok_count += 1
            print(f"  - 🟡 **{name}**（`{model_desc}`, MEMORY={len(facts)}条）：" + "；".join(notes))
        else:
            ok_count += 1
            print(f"  - ✅ **{name}**（`{model_desc}`, SOUL+头像+MEMORY={len(facts)}条 全部就位）")

    # 2. 开发线 Worktree 检查
    print(f"\n## 二、开发线 Worktree 检查（共 {len(cfg['lines'])} 条）")
    missing_wt = False
    for ln in cfg["lines"]:
        wt_p = Path(ln["worktree"])
        if wt_p.exists():
            ok_count += 1
            print(f"  - ✅ **{ln['name']}**（`{ln['branch']}`）→ `{ln['worktree']}`")
        else:
            missing_wt = True
            warnings.append(f"开发线 `{ln['name']}` 的 worktree 目录不存在：`{ln['worktree']}`")
            print(f"  - ❌ **{ln['name']}**（`{ln['branch']}`）：目录缺失 `{ln['worktree']}`")

    # 3. 零 Token 定时任务检查
    print(f"\n## 三、零 Token 定时任务检查（共 {len(expected_autos)} 条）")
    missing_auto = False
    for sp in expected_autos:
        found = orca_autos.get(sp["name"])
        if not found:
            missing_auto = True
            warnings.append(f"定时任务 `{sp['name']}` 尚未创建")
            print(f"  - ❌ **{sp['name']}**：未注册（目标 `{sp['bot']}`）")
        elif not found.get("enabled"):
            warnings.append(f"定时任务 `{sp['name']}` 已存在但处于关闭状态")
            print(f"  - ⚠️ **{sp['name']}**：已注册但 `enabled=False`")
        else:
            ok_count += 1
            print(f"  - ✅ **{sp['name']}**（`{found.get('rrule')}`, `enabled=True`）")

    # 4. 一键修复建议
    print(f"\n## 四、体检结论：通过 {ok_count} 项 ｜ 待修复 {len(warnings)} 项 ｜ 优化提示 {len(tips)} 项")
    fix_flags: list[str] = []
    if missing_wt:
        fix_flags.append("--setup-worktrees")
    if need_sync_soul:
        fix_flags.append("--sync-bots")
    if missing_auto:
        fix_flags.append("--setup-automations")
    if fix_flags:
        print(f"- **一键自动修复命令**：`orca-team sync {' '.join(fix_flags)}`")
    if not warnings and not tips:
        print("- 🎉 全部绿灯，团队已处于最佳开工状态！")

    return 1 if (args.strict and warnings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
