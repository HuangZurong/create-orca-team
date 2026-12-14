#!/usr/bin/env python3
"""
供 orca-team CLI 调用的配置辅助脚本：
  1. --detect-prefix-collisions：扫描本机 Orca 已有 Bot 前缀，防多项目撞车；
  2. --generate <json_spec> --out <team.yaml>：基于指定 preset 生成适配目标项目的 team.yaml。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

import yaml

TEMPLATE_ROOT = Path(__file__).resolve().parents[1]


def list_existing_prefixes() -> list[str]:
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return []
    db_path = Path(appdata) / "orca" / "profiles" / "local-default" / "profile-state.db"
    if not db_path.exists():
        return []
    prefixes: set[str] = set()
    con = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    try:
        row = con.execute(
            "SELECT payload FROM profile_state_documents WHERE domain='bots'"
        ).fetchone()
        if row and row[0]:
            for b in json.loads(row[0]):
                name = str(b.get("name") or "")
                m = re.match(r"^(【[^】]+】|\[[^\]]+\])", name.strip())
                if m:
                    prefixes.add(m.group(1))
    except Exception:
        pass
    finally:
        con.close()
    return sorted(prefixes)


def folder_prefix_from_slug_or_prefix(slug: str, prefix: str) -> str:
    inner = re.sub(r"[^a-zA-Z0-9]", "", prefix).lower()
    if 2 <= len(inner) <= 6:
        return inner
    cleaned = re.sub(r"[^a-zA-Z0-9]", "", slug).lower()
    return cleaned[:6] or "proj"


def build_team_yaml(spec: dict[str, Any]) -> str:
    preset_name = str(spec.get("preset") or "standard").strip().lower()
    preset_path = TEMPLATE_ROOT / "presets" / f"{preset_name}.yaml"
    if not preset_path.exists():
        raise FileNotFoundError(f"未知预设: {preset_name}（可选 lite / standard / flagship）")

    data = yaml.safe_load(preset_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"预设文件格式异常: {preset_path}")

    proj_name = str(spec["name"]).strip()
    brand = str(spec.get("brand") or proj_name).strip()
    slug = str(spec["slug"]).strip().lower()
    prefix = str(spec["prefix"]).strip()
    repo_path = str(spec["repo_path"]).strip().replace("\\", "/")
    main_branch = str(spec.get("main_branch") or "main").strip()
    version = str(spec.get("version") or "0.1.0").strip()
    group_name = str(spec.get("group_name") or f"【{proj_name}】v{version}-Dev").strip()

    old_prefix = str((data.get("project") or {}).get("prefix") or "")
    fp = folder_prefix_from_slug_or_prefix(slug, prefix)

    data["preset"] = preset_name
    data["project"] = {
        "name": proj_name,
        "brand": brand,
        "slug": slug,
        "prefix": prefix,
        "group_name": group_name,
        "repo_path": repo_path,
        "main_branch": main_branch,
        "version": version,
    }

    # 更新动态 Worker 模型锁
    if spec.get("worker_agent") or spec.get("worker_model") or spec.get("worker_effort"):
        dw = (data.setdefault("models", {})).setdefault("dynamic_worker", {})
        if spec.get("worker_agent"):
            dw["agent"] = str(spec["worker_agent"]).strip()
        if spec.get("worker_model"):
            dw["model"] = str(spec["worker_model"]).strip()
        if spec.get("worker_effort"):
            dw["effort"] = str(spec["worker_effort"]).strip()

    # 重写 staff_bots 名称前缀与目录名
    for b in data.get("staff_bots") or []:
        key = str(b.get("key") or "").strip().lower()
        old_name = str(b.get("name") or "")
        role_suffix = old_name.replace(old_prefix, "", 1).strip() if old_prefix and old_name.startswith(old_prefix) else key.upper()
        b["folder"] = f"{fp}-{key}"
        b["name"] = f"{prefix}{role_suffix}"

    # 适配开发线分支、worktree 路径与探测到的门禁命令
    detected_gates = [str(g).strip() for g in (spec.get("detected_gates") or []) if str(g).strip()]
    wt_base = (Path.home() / "orca" / "workspaces" / slug).as_posix()
    lines = data.get("lines") or []
    for idx, ln in enumerate(lines):
        lid = str(ln.get("id") or f"line{idx + 1}").strip()
        lname = str(ln.get("name") or lid).strip()
        clean_suffix = re.sub(r"线$", "", lname)
        ln["branch"] = f"dev-{version}-{clean_suffix}"
        if len(lines) == 1:
            ln["worktree"] = repo_path
        else:
            ln["worktree"] = f"{wt_base}/{lid}"
        if detected_gates and (len(lines) == 1 or idx == 0):
            ln["gates"] = detected_gates

    # 适配外部仓（flagship 预设）
    parent_dir = Path(repo_path).parent.as_posix()
    for ext in data.get("external_repos") or []:
        key = str(ext.get("key") or "ext").strip().lower()
        old_name = str(ext.get("name") or "")
        role_suffix = old_name.replace(old_prefix, "", 1).strip() if old_prefix and old_name.startswith(old_prefix) else key.title()
        ext["folder"] = f"{fp}-{key}"
        ext["name"] = f"{prefix}{role_suffix}"
        ext["repo_path"] = f"{parent_dir}/{slug}-{key}"

    # 适配 QA 模式
    if spec.get("qa_type"):
        qa_type = str(spec["qa_type"]).strip()
        data["qa_mode"] = {
            "type": qa_type,
            "cdp_port": int(spec.get("cdp_port") or 9222) if qa_type == "desktop_cdp" else None,
            "evidence_dir": "docs/orchestration/reports/evidence",
        }

    header = (
        f"# {proj_name} Orca 多智能体团队配置（由 orca-team CLI 基于 `{preset_name}` 预设生成）\n"
        f"# 修改本文件后在项目目录运行 `orca-team sync` 即可更新全套文档与审计脚本（自动保留已有台账）。\n\n"
    )
    body = yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=120)
    return header + body


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="orca-team 配置生成与前缀冲突检测辅助脚本")
    parser.add_argument("--list-prefixes", action="store_true", help="输出本机已有 Orca Bot 前缀 JSON 列表")
    parser.add_argument("--spec-json", help="JSON 字符串规格")
    parser.add_argument("--out", help="输出 team.yaml 路径")
    args = parser.parse_args()

    if args.list_prefixes:
        print(json.dumps(list_existing_prefixes(), ensure_ascii=False))
        return 0

    if not args.spec_json or not args.out:
        parser.error("请使用 --list-prefixes，或同时提供 --spec-json 与 --out")

    spec = json.loads(args.spec_json)
    content = build_team_yaml(spec)
    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(content, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
