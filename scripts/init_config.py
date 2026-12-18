#!/usr/bin/env python3
"""
供 orca-team CLI 调用的配置辅助脚本：
  1. --list-prefixes：扫描本机 Orca 已有 Bot 前缀，防多项目撞车；
  2. --spec-json <json> --out <team.yaml>：基于指定 preset 与逐步向导选择生成适配目标项目的 team.yaml。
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

ALL_STAFF_DEFS: list[tuple[str, str]] = [
    ("manager", "Manager"),
    ("pm", "PM"),
    ("at", "AT"),
    ("ui", "UI"),
    ("cr", "CR"),
    ("qa", "QA"),
    ("ops", "Ops"),
    ("research", "Research"),
]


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
        for (payload,) in con.execute(
            "SELECT payload FROM profile_state_documents WHERE domain IN ('bots', 'botsNewerAgents')"
        ).fetchall():
            if not payload:
                continue
            for b in json.loads(payload):
                if not isinstance(b, dict):
                    continue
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

    # 职能 Bot：若向导显式指定 enabled_staff，按用户勾选重建（强制保留 manager）
    if isinstance(spec.get("enabled_staff"), list) and spec["enabled_staff"]:
        selected = {str(k).strip().lower() for k in spec["enabled_staff"]}
        selected.add("manager")
        rebuilt_staff = []
        for key, suffix in ALL_STAFF_DEFS:
            if key in selected:
                rebuilt_staff.append({
                    "key": key,
                    "folder": f"{fp}-{key}",
                    "name": f"{prefix}{suffix}",
                    "enabled": True,
                })
        data["staff_bots"] = rebuilt_staff
    else:
        for b in data.get("staff_bots") or []:
            key = str(b.get("key") or "").strip().lower()
            old_name = str(b.get("name") or "")
            role_suffix = (
                old_name.replace(old_prefix, "", 1).strip()
                if old_prefix and old_name.startswith(old_prefix)
                else key.upper()
            )
            b["folder"] = f"{fp}-{key}"
            b["name"] = f"{prefix}{role_suffix}"

    # 开发线：支持自定义 lines 或沿用预设自动适配路径与门禁
    wt_base = (Path.home() / "orca" / "workspaces" / slug).as_posix()
    detected_gates = [str(g).strip() for g in (spec.get("detected_gates") or []) if str(g).strip()]
    if isinstance(spec.get("lines"), list):
        custom_lines = []
        raw_lines = spec["lines"]
        for idx, ln in enumerate(raw_lines):
            lid = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(ln.get("id") or f"line{idx + 1}").strip().lower()).strip("-") or f"line{idx + 1}"
            lname = str(ln.get("name") or lid).strip()
            clean_suffix = re.sub(r"线$", "", lname)
            default_wt = repo_path if len(raw_lines) == 1 else f"{wt_base}/{lid}"
            custom_lines.append({
                "id": lid,
                "name": lname,
                "branch": str(ln.get("branch") or f"dev-{version}-{clean_suffix}").strip(),
                "worktree": str(ln.get("worktree") or default_wt).strip().replace("\\", "/"),
                "scope": str(ln.get("scope") or f"{lname}核心代码与单元测试").strip(),
                "whitelist": [str(x).strip() for x in (ln.get("whitelist") or []) if str(x).strip()],
                "forbidden": [str(x).strip() for x in (ln.get("forbidden") or []) if str(x).strip()],
                "gates": [str(x).strip() for x in (ln.get("gates") or detected_gates) if str(x).strip()],
            })
        data["lines"] = custom_lines
    else:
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

    # 外部独立仓：支持自定义 external_repos 或沿用预设自动适配
    parent_dir = Path(repo_path).parent.as_posix()
    if isinstance(spec.get("external_repos"), list):
        custom_exts = []
        for idx, ext in enumerate(spec["external_repos"]):
            key = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(ext.get("key") or f"ext{idx + 1}").strip().lower()).strip("-") or f"ext{idx + 1}"
            raw_name = str(ext.get("name") or key.title()).strip()
            bot_name = raw_name if prefix in raw_name else f"{prefix}{raw_name}"
            custom_exts.append({
                "key": key,
                "folder": f"{fp}-{key}",
                "name": bot_name,
                "repo_path": str(ext.get("repo_path") or f"{parent_dir}/{slug}-{key}").strip().replace("\\", "/"),
                "branch": str(ext.get("branch") or "main").strip(),
                "scope": str(ext.get("scope") or "独立外部仓开发、单测自审与测试服联调").strip(),
                "gates": [str(x).strip() for x in (ext.get("gates") or []) if str(x).strip()],
            })
        data["external_repos"] = custom_exts
    else:
        for ext in data.get("external_repos") or []:
            key = str(ext.get("key") or "ext").strip().lower()
            old_name = str(ext.get("name") or "")
            role_suffix = (
                old_name.replace(old_prefix, "", 1).strip()
                if old_prefix and old_name.startswith(old_prefix)
                else key.title()
            )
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

    # 适配免打扰时段与红线
    if spec.get("quiet_hours"):
        data.setdefault("automations", {})["quiet_hours"] = str(spec["quiet_hours"]).strip()
    if isinstance(spec.get("forbidden_paths"), list):
        data.setdefault("redlines", {})["forbidden_paths"] = [
            str(x).strip() for x in spec["forbidden_paths"] if str(x).strip()
        ]
    if isinstance(spec.get("forbidden_copy"), list):
        data.setdefault("redlines", {})["forbidden_copy"] = [
            str(x).strip() for x in spec["forbidden_copy"] if str(x).strip()
        ]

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
